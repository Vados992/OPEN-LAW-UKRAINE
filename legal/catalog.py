"""Only registered public IDs may be prioritized by anonymous readers."""

from fastapi import APIRouter, HTTPException, Query
from .db import connect
from .indexer import source, reg_ok
from .worker import enqueue

router = APIRouter()


@router.get("/api/catalogue")
def search(q: str = Query(min_length=2, max_length=140), offset: int = Query(0, ge=0)):
    needle = "%" + q.lower().strip() + "%"
    with connect() as db:
        rows = db.execute(
            """select c.reg,c.title,c.seen,q.priority,q.retry,q.problem
        from catalogue c left join queue q using(reg)
        where not exists(select 1 from acts a where a.reg=c.reg and a.active)
        and (folded(c.title) like %s or c.reg like %s)
        order by (c.reg=%s) desc,c.reg limit 20 offset %s""",
            (needle, needle, q.lower().strip(), offset),
        ).fetchall()
        for row in rows:
            row.update(link=source(row["reg"]), available=reg_ok(row["reg"]))
        return rows


@router.post("/api/prioritize")
def prioritize(reg: str = Query(max_length=50)):
    with connect() as db:
        if (
            not reg_ok(reg)
            or not db.execute("select 1 from catalogue where reg=%s", (reg,)).fetchone()
        ):
            raise HTTPException(404, "Ідентифікатор не підтверджено каталогом")
        if db.execute("select 1 from acts where reg=%s and active", (reg,)).fetchone():
            return dict(state="indexed")
        db.execute("select pg_advisory_xact_lock(39477)")
        if (
            db.execute("select count(*) n from queue where priority=3").fetchone()["n"]
            >= 100
        ):
            raise HTTPException(429, "Черга пріоритетного завантаження заповнена")
        enqueue(db, [reg], 3)
        return dict(state="queued")
