from contextlib import asynccontextmanager
import os, difflib, threading
from uuid import uuid4, UUID
from datetime import date, datetime
from fastapi import FastAPI, HTTPException, Header, Query, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from .db import ROOT, connect, init, event, audit, web_connections
from psycopg_pool import PoolTimeout, TooManyRequests
from .indexer import source, reg_ok, signature_lines
from .adviser import answer, retrieve, explicit_exception_lost, model_url
from .parliament import MON
from .worker import enqueue
from .catalog import router
from .perimeter import precheck, deny
from fastapi.exceptions import RequestValidationError
from . import paths, civic, exports, staff, revisions, freshness


@asynccontextmanager
async def startup(app):
    with web_connections():
        init()
        yield


app = FastAPI(title="Open Law Ukraine", version="4.0.0-rc4", lifespan=startup)
app.include_router(router)
app.include_router(staff.router)
app.include_router(revisions.router)
app.include_router(freshness.router)
app.include_router(paths.router)
app.include_router(civic.router)
app.include_router(exports.router)
slots = threading.BoundedSemaphore(3)


@app.middleware("http")
async def guard(req: Request, call_next):
    resp = await precheck(req) or await call_next(req)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Frame-Options"] = "DENY"
    if (
        req.url.path.startswith(("/api/", "/v1/"))
        and "cache-control" not in resp.headers
    ):
        resp.headers["Cache-Control"] = "no-store"
    if req.url.path == "/monitor":
        resp.headers["Content-Security-Policy"] = (
            "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'"
        )
    if req.url.path == "/":
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
    return resp


@app.exception_handler(PoolTimeout)
@app.exception_handler(TooManyRequests)
async def busy(req, exc):
    return deny(503)


@app.exception_handler(RequestValidationError)
async def sanitized_validation(req, exc):
    # Avoid echoing rejected credentials, recovery codes and citizen questions.
    return deny(422)


def need(row):
    if not row:
        raise HTTPException(404, "Запис не знайдено")
    return row


@app.get("/health")
def health():
    with connect() as db:
        return {
            "ready": db.execute("""select (select count(*)=3 from batch_state where manifest->>'parser'='3')
                and exists(select from operations where name in ('bulk','shipped_corpus'))
                and exists(select from bill_cases where number='8313')
                and exists(select from floor_votes where event=25565)
                and exists(select from sections) as ready""").fetchone()["ready"],
            "worker": db.execute("""select exists(select 1 from pg_locks
                    where locktype='advisory' and classid=0 and objid=38000 and objsubid=1
                    and database=(select oid from pg_database where datname=current_database()) and granted) as online""").fetchone()[
                "online"
            ],
            "database": db.execute("select 1 ok").fetchone()["ok"],
            "indexed": db.execute("select exists(select from sections) yes").fetchone()[
                "yes"
            ],
        }


@app.get("/api/status")
def status():
    with connect() as db:
        counts = db.execute("""select count(*) indexed,count(*) filter(where active and searchable and edition<=to_char(now(),'YYYYMMDD')
        and not exists(select from holds where reg=acts.reg and sha=acts.current_sha)) eligible,
        (select count(*) from catalogue) discovered,(select count(*) from queue) pending,
        (select count(*) from queue where attempts>0) errors,(select count(*) from votes) votes,
        (select count(*) from proceedings) records,(select count(*) from vote_queue) pending_votes from acts""").fetchone()
        ops = {
            r["name"]: {**r["payload"], "updated": r["updated"]}
            for r in db.execute("select * from operations")
        }
        return dict(
            **counts,
            jobs=ops,
            model=os.getenv("OLU_MODEL", "qwen2.5:3b") if model_url() else None,
        )


@app.get("/api/acts")
def acts(
    q: str = Query("", max_length=140), offset: int = Query(0, ge=0), body: bool = False
):
    if body:
        return retrieve(q, limit=20)
    needle = "%" + q.lower().strip() + "%"
    with connect() as db:
        return db.execute(
            """select reg,title,number,edition,status,active,searchable,origin from acts
        where title_fold like %s or reg like %s or number_fold like %s
        order by (reg=%s or number_fold=%s) desc nulls last, active desc,searchable desc,length(title),reg limit 40 offset %s""",
            (needle, needle, needle, q.lower(), q.lower(), offset),
        ).fetchall()


@app.get("/api/document")
def document(reg: str, sha: str = "", offset: int = Query(0, ge=0), article: str = ""):
    with connect() as db:
        a = need(
            db.execute(
                "select reg,title,number,source_id,status,origin,edition,current_sha,searchable,active,meta,checked from acts where reg=%s",
                (reg,),
            ).fetchone()
        )
        versions = db.execute(
            "select sha,edition,observed,source from versions where reg=%s order by observed desc",
            (reg,),
        ).fetchall()
        sha = sha or a["current_sha"]
        chosen = need(next((x for x in versions if x["sha"] == sha), None))
        held = db.execute(
            "select 1 from holds where reg=%s and sha=%s", (reg, sha)
        ).fetchone()
        if held:
            raise HTTPException(409, "Редакція на перевірці")
        rows = db.execute(
            """select seq,anchor,article,content from sections where reg=%s and sha=%s and
            (%s='' or article=%s) order by seq limit 31 offset %s""",
            (reg, sha, article, article, offset),
        ).fetchall()
        for row in rows:
            row["link"] = source(reg, chosen["edition"], row["anchor"])
        return dict(
            act=a,
            signatures=signature_lines(db, reg, sha),
            edition=chosen,
            versions=versions,
            rows=rows[:30],
            more=len(rows) > 30,
        )


@app.get("/api/diff")
def diff(reg: str, before: str, after: str):
    with connect() as db:
        texts = []
        for sha in [before, after]:
            rows = need(
                db.execute(
                    """select content from sections where reg=%s and sha=%s
              and not exists(select 1 from holds where reg=%s and sha=%s) order by seq limit 2001""",
                    (reg, sha, reg, sha),
                ).fetchall()
            )
            if len(rows) > 2000:
                raise HTTPException(413, "Надто великий документ для порівняння")
            texts.append([r["content"] for r in rows])
        return {
            "diff": list(
                difflib.unified_diff(*texts, fromfile=before, tofile=after, lineterm="")
            )
        }


class Question(BaseModel):
    q: str = Field(min_length=3, max_length=550)
    reg: str = Field(default="", max_length=50)


@app.post("/api/ask")
def ask(x: Question):
    if not slots.acquire(False):
        raise HTTPException(429, "Спробуйте пізніше")
    try:
        if not x.reg and (r := paths.parliamentary_answer(x.q)):
            return r
        return answer(x.q, x.reg)
    finally:
        slots.release()


class TimedQuestion(Question):
    as_of: date | None = None
    known_at: datetime | None = None
    locale: str = "uk"
    article: str = Field(default="", max_length=24)


@app.post("/v1/questions")
def versioned_ask(x: TimedQuestion):
    if x.locale not in ("uk", "uk-UA"):
        raise HTTPException(422, "Пояснення доступні українською")
    if not (x.as_of or x.known_at or x.article):
        return ask(x)
    if not x.reg or not x.article:
        return dict(
            mode="clarify",
            text="Для редакції на дату вкажіть код акта та статтю.",
            evidence=[],
        )
    data = paths.at_date(x.reg, x.as_of, x.known_at, x.article, 0)
    return dict(
        mode="review",
        text="Перевірте редакцію, умови та винятки з юристом.",
        evidence=[
            dict(
                **r,
                title=data["title"],
                reg=x.reg,
                sha=data["sha"],
                edition=data["edition"],
            )
            for r in data["sections"]
        ],
        missing_later_edition=data["missing_later_edition"],
        notice="Витяги з доступної редакції. Індивідуальна застосовність не встановлена.",
    )


@app.get("/api/records")
def records(q: str = Query("", max_length=100), offset: int = Query(0, ge=0)):
    with connect() as db:
        arg = "%" + q.lower() + "%"
        return db.execute(
            """select data from proceedings where folded(data::text) like %s
          order by data->>'registered' desc nulls last,key limit 60 offset %s""",
            (arg, offset),
        ).fetchall()


@app.get("/api/votes")
def votes(q: str = Query("", max_length=110), offset: int = Query(0, ge=0)):
    with connect() as db:
        return db.execute(
            """select key,question,url,detail->'totals' totals,detail->>'when' as voted from votes
    where folded(question) like %s order by key desc limit 60 offset %s""",
            ("%" + q.lower() + "%", offset),
        ).fetchall()


@app.get("/api/vote")
def vote(key: str):
    with connect() as db:
        return need(
            db.execute("select detail from votes where key=%s", (key,)).fetchone()
        )["detail"]


@app.get("/api/report")
def report():
    with connect() as db:
        return need(
            db.execute(
                "select data from snapshots order by captured desc limit 1"
            ).fetchone()
        )["data"]


@app.get("/monitor")
def dashboard():
    html = MON / "live/index.html"
    return FileResponse(
        html
        if (MON / "live/report.json").exists() and html.exists()
        else ROOT / "pilot/START.html"
    )


@app.get("/api/changes")
def changes(since: int = Query(0, ge=0), ref: str = ""):
    with connect() as db:
        return db.execute(
            """select * from changes where id>%s and (%s='' or ref=%s) order by id """
            + ("asc" if since else "desc")
            + " limit 100",
            (since, ref, ref),
        ).fetchall()


class Pin(BaseModel):
    reg: str = Field(max_length=50)
    sha: str = Field(pattern="^[0-9a-f]{64}$")
    seq: int = Field(ge=0)
    note: str = Field(min_length=6, max_length=2500)


def pin(db, p):
    need(
        db.execute(
            "select 1 from sections where reg=%s and sha=%s and seq=%s",
            (p.reg, p.sha, p.seq),
        ).fetchone()
    )


@app.post("/v1/corrections", status_code=202)
@app.post("/api/correction")
def correction(p: Pin):
    k = uuid4()
    with connect() as db:
        pin(db, p)
        db.execute(
            "insert into reviews(id,reg,sha,seq,note) values(%s,%s,%s,%s,%s)",
            (k, p.reg, p.sha, p.seq, p.note),
        )
        audit(db, "reader", "report", k)
    return dict(id=k)


@app.get("/v1/corrections/{tracking}")
def correction_status(tracking: UUID):
    with connect() as db:
        return need(
            db.execute(
                "select state,opened,closed from reviews where id=%s", (tracking,)
            ).fetchone()
        )


@app.get("/api/staff")
def inbox(authorization: str = Header("")):
    with connect() as db:
        staff.auth(db, authorization)
        return dict(
            corrections=db.execute(
                "select * from reviews where state='open' order by opened limit 200"
            ).fetchall(),
            drafts=db.execute(
                "select * from approvals where status='draft' order by added limit 200"
            ).fetchall(),
            holds=db.execute("select * from holds").fetchall(),
            audit=db.execute(
                "select * from audit order by id desc limit 100"
            ).fetchall(),
        )


@app.post("/api/staff/draft")
def draft(p: Pin, authorization: str = Header("")):
    k = uuid4()
    with connect() as db:
        who = staff.auth(db, authorization, ["editor"])
        pin(db, p)
        excerpt = db.execute(
            "select content from sections where reg=%s and sha=%s and seq=%s",
            (p.reg, p.sha, p.seq),
        ).fetchone()["content"]
        if explicit_exception_lost(excerpt, p.note):
            raise HTTPException(
                422,
                "У поясненні пропущено застереження або виняток. Перевірте весь фрагмент.",
            )
        db.execute(
            "insert into approvals(id,reg,sha,seq,explanation,editor) values(%s,%s,%s,%s,%s,%s)",
            (k, p.reg, p.sha, p.seq, p.note, who),
        )
        audit(db, who, "draft", k, reg=p.reg, sha=p.sha, seq=p.seq)
    return dict(id=k)


class Decision(BaseModel):
    action: str = Field(
        pattern="^(publish|reject|withdraw|resolve|hold|release|fetch)$"
    )
    id: UUID | None = None
    reg: str = Field(default="", max_length=50)
    sha: str = ""
    reason: str = Field(min_length=4, max_length=1000)


@app.post("/v1/staff/reviews")
@app.post("/api/staff/decision")
def decide(p: Decision, authorization: str = Header("")):
    act = p.action
    with connect() as db:
        who = staff.auth(db, authorization, ["reviewer"])
        if act == "fetch":
            if not reg_ok(p.reg):
                raise HTTPException(422, "Невірний nreg")
            enqueue(db, [p.reg], 1)
        elif act in ("hold", "release"):
            need(
                db.execute(
                    "select 1 from versions where reg=%s and sha=%s", (p.reg, p.sha)
                ).fetchone()
            )
            if act == "hold":
                db.execute(
                    "insert into holds values(%s,%s,%s,now()) on conflict do nothing",
                    (p.reg, p.sha, p.reason),
                )
            else:
                db.execute("delete from holds where reg=%s and sha=%s", (p.reg, p.sha))
            event(db, act, p.reg, sha=p.sha)
        elif act == "resolve":
            need(
                db.execute(
                    "update reviews set state='resolved',closed=now(),decision=%s where id=%s and state='open' returning id",
                    (p.reason, p.id),
                ).fetchone()
            )
        else:
            status = {
                "publish": "published",
                "reject": "rejected",
                "withdraw": "withdrawn",
            }[act]
            row = need(
                db.execute(
                    """update approvals p set status=%s,reviewer=%s,changed=now() where p.id=%s and
              p.status=%s and editor<>%s and (%s!='publish' or (exists(select from staff_accounts where login=p.editor and duty='editor' and enabled) and exists(select from acts where reg=p.reg and current_sha=p.sha
              and active and searchable and not exists(select from holds where reg=p.reg and sha=p.sha)))) returning reg,sha,editor""",
                    (
                        status,
                        who,
                        p.id,
                        "published" if act == "withdraw" else "draft",
                        who,
                        act,
                    ),
                ).fetchone()
            )
            event(db, act, row["reg"], id=str(p.id))
        audit(
            db,
            who,
            act,
            p.id or p.reg,
            reason=p.reason,
            sha=row["sha"] if act in ("publish", "reject", "withdraw") else p.sha,
        )
    return dict(ok=True)


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="website")
