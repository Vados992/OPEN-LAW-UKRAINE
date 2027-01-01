"""Opt-in local inbox and a citizen-controlled record. No external delivery implied."""

from fastapi import APIRouter, HTTPException, Header, Query, Request, Response
from pydantic import BaseModel, Field
from uuid import uuid4, UUID
from datetime import date
import secrets, hashlib, os, json
from .db import J, connect, event, audit

from .citizen import COOKIE, check, session

router = APIRouter()


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def token(row, auth):
    if (
        not row
        or not auth.startswith("Bearer ")
        or not secrets.compare_digest(digest(auth[7:]), row["secret"])
    ):
        raise HTTPException(404, "Запис недоступний")


class Track(BaseModel):
    release: str = Field(pattern=r"^[a-f0-9]{64}$")
    kind: str = Field(max_length=100)


class Step(BaseModel):
    revision: int = Field(ge=0)
    action: str
    reference: str = Field(default="", max_length=120)


NEXT = {
    "draft": ["reviewed", "cancelled"],
    "reviewed": ["authorised", "draft", "cancelled"],
    "authorised": ["submitted", "cancelled"],
    "submitted": ["acknowledged", "answered"],
    "acknowledged": ["answered"],
    "answered": ["closed"],
}


@router.get("/v1/cases")
def mine(request: Request):
    with connect() as db:
        return db.execute(
            """select id from dossiers where session_hash=%s and created>now()-interval '30 days' order by created desc""",
            (session(db, request),),
        ).fetchall()


@router.delete("/v1/cases")
def leave(request: Request, response: Response):
    with connect() as db:
        db.execute(
            "delete from citizen_sessions where digest=%s", (session(db, request),)
        )
    response.delete_cookie(
        COOKIE, secure=True, httponly=True, samesite="strict", path="/"
    )
    return {"ok": True}


class Recovery(BaseModel):
    key: str = Field(min_length=32, max_length=96)


@router.post("/v1/cases/{i}/recover")
def recover(i: UUID, p: Recovery, request: Request, response: Response):
    with connect() as db:
        sid = session(db, request, response)
        key = secrets.token_urlsafe(32)
        row = db.execute(
            """update dossiers set secret=%s,session_hash=%s where id=%s and secret=%s
                and created>now()-interval '30 days' returning id""",
            (digest(key), sid, i, digest(p.key)),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Запис недоступний")
        return {"id": i, "recovery": key}


@router.post("/v1/cases", status_code=201)
def start(p: Track, request: Request, response: Response):
    i = uuid4()
    key = secrets.token_urlsafe(32)
    with connect() as db:
        sid = session(db, request, response)
        data = db.execute(
            "select data from snapshots order by captured desc limit 1"
        ).fetchone()
        if (
            not data
            or data["data"]["release"] != p.release
            or p.kind not in data["data"]["M5"]
        ):
            raise HTTPException(409, "Оновіть чернетку")
        db.execute(
            """insert into dossiers(id,secret,release,kind,state,revision,session_hash,history)
          values(%s,%s,%s,%s,'draft',0,%s,jsonb_build_array(jsonb_build_object('state','draft','at',now())))""",
            (i, digest(key), p.release, p.kind, sid),
        )
    return dict(id=i, recovery=key, automatic_submission=False)


@router.get("/v1/cases/{i}")
def get_case(i: UUID, request: Request):
    with connect() as db:
        row = db.execute(
            """select d.*,s.data->'M5'->d.kind as text,
         d.release=(select key from snapshots order by captured desc limit 1) as current from dossiers d join snapshots s on d.release=s.key where d.id=%s and d.created>now()-interval '30 days'""",
            (i,),
        ).fetchone()
        check(row, session(db, request))
        row.pop("secret")
        row.pop("session_hash")
        return dict(
            **row, allowed=NEXT.get(row["state"], []), external_status="user_reported"
        )


@router.post("/v1/cases/{i}")
def step(i: UUID, p: Step, request: Request):
    with connect() as db:
        row = db.execute(
            "select * from dossiers where id=%s and created>now()-interval '30 days' for update",
            (i,),
        ).fetchone()
        check(row, session(db, request))
        if p.revision != row["revision"] or p.action not in NEXT.get(row["state"], []):
            raise HTTPException(409, "Неприпустимий перехід")
        if (
            p.action in ("authorised", "submitted")
            and row["release"]
            != db.execute(
                "select key from snapshots order by captured desc limit 1"
            ).fetchone()["key"]
        ):
            raise HTTPException(409, "Дані змінилися. Створіть нову чернетку.")
        if (
            p.action in ("submitted", "acknowledged", "answered")
            and not p.reference.strip()
        ):
            raise HTTPException(422, "Вкажіть власну позначку документа")
        db.execute(
            """update dossiers set revision=revision+1,state=%s,history=history||jsonb_build_array(jsonb_build_object('at',now(),'state',%s::text,'ref',%s::text)) where id=%s""",
            (p.action, p.action, p.reference, i),
        )
    return {"state": p.action, "sent_by_system": False}


@router.delete("/v1/cases/{i}")
def delete(i: UUID, request: Request):
    with connect() as db:
        check(
            db.execute(
                "select session_hash from dossiers where id=%s and created>now()-interval '30 days' for update",
                (i,),
            ).fetchone(),
            session(db, request),
        )
        db.execute("delete from dossiers where id=%s", (i,))
    return {"deleted": True}


@router.post("/v1/subscriptions", status_code=201)
@router.post("/v1/optins")
def subscribe(ref: str = Query(min_length=1, max_length=90)):
    key = secrets.token_urlsafe(32)
    i = uuid4()
    with connect() as db:
        db.execute(
            "insert into feed_optins(id,secret,ref,since) select %s,%s,%s,coalesce(max(id),0) from changes",
            (i, digest(key), ref),
        )
    return {"id": i, "key": key}


@router.get("/v1/optins/{i}")
def inbox(i: UUID, authorization: str = Header("")):
    with connect() as db:
        r = db.execute("select * from feed_optins where id=%s", (i,)).fetchone()
        token(r, authorization)
        return db.execute(
            """select c.* from changes c where c.id>%s and c.ref=%s and
          (kind<>'publish' or exists(select from approvals p join acts a on a.reg=p.reg and p.sha=a.current_sha
           where p.id::text=c.detail->>'id' and p.status='published' and not exists(select from holds h where h.reg=p.reg and h.sha=p.sha)))
          order by c.id limit 100""",
            (r["since"], r["ref"]),
        ).fetchall()


@router.post("/v1/optins/{i}/read")
def mark(i: UUID, last: int, authorization: str = Header("")):
    with connect() as db:
        r = db.execute(
            "select * from feed_optins where id=%s for update", (i,)
        ).fetchone()
        token(r, authorization)
        if not db.execute(
            "select 1 from changes where ref=%s and id=%s", (r["ref"], last)
        ).fetchone():
            raise HTTPException(422, "Невідома подія")
        db.execute(
            "update feed_optins set since=greatest(since,%s) where id=%s", (last, i)
        )
    return {"ok": True}


@router.delete("/v1/optins/{i}")
def forget(i: UUID, authorization: str = Header("")):
    with connect() as db:
        token(
            db.execute("select secret from feed_optins where id=%s", (i,)).fetchone(),
            authorization,
        )
        db.execute("delete from feed_optins where id=%s", (i,))
    return {"ok": True}


class Link(BaseModel):
    kind: str = Field(
        pattern="^(amends|commencement|exception|executive_order|judgment|allocation|payment|outcome|committee|signature_record|correction)$"
    )
    subject: str = Field(pattern=r"^(act|bill|vote|member|programme):[^<>]{1,100}$")
    target: str = Field(min_length=2, max_length=180)
    receipt: int = Field(gt=0)
    locator: str = Field(min_length=2, max_length=240)
    valid_from: date
    valid_to: date | None = None


@router.post("/v1/staff/links")
def propose(p: Link, authorization: str = Header("")):
    from .staff import auth

    i = uuid4()
    if p.valid_to and p.valid_to <= p.valid_from:
        raise HTTPException(422, "Інтервал")
    with connect() as db:
        who = auth(db, authorization, ["editor"])
        if not db.execute(
            "select 1 from receipts where id=%s", (p.receipt,)
        ).fetchone():
            raise HTTPException(404, "Джерело")
        db.execute(
            """insert into verified_edges(id,kind,subject,target,receipt,locator,valid_from,valid_to,proposer)
        values(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                i,
                p.kind,
                p.subject,
                p.target,
                p.receipt,
                p.locator,
                p.valid_from,
                p.valid_to,
                who,
            ),
        )
        audit(db, who, "propose", i)
    return dict(id=i)


@router.post("/v1/staff/links/{i}")
def decide(
    i: UUID,
    action: str,
    reason: str = Query(min_length=4, max_length=250),
    authorization: str = Header(""),
):
    from .staff import auth

    if action not in ["published", "withdrawn", "rejected"]:
        raise HTTPException(422, "Дія")
    with connect() as db:
        who = auth(db, authorization, ["reviewer"])
        row = db.execute(
            "update verified_edges set status=%s,decided=now() where id=%s and status=%s and ((proposer<>%s and exists(select from staff_accounts where login=proposer and duty='editor' and enabled)) or %s='withdrawn') returning subject",
            (action, i, "published" if action == "withdrawn" else "draft", who, action),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Стан змінився")
        event(db, "link_" + action, row["subject"], id=str(i))
        audit(db, who, "link_" + action, i, reason=reason)
    return dict(ok=True)


class Packet(BaseModel):
    external_key: str = Field(min_length=1, max_length=100)
    revision: int = Field(ge=1)
    predecessor: UUID | None = None
    source_id: int = Field(gt=0)
    digest: str = Field(pattern="^[0-9a-f]{64}$")
    event_date: date
    document_type: str = Field(pattern="^(law|order|decree|resolution)$")


@router.post("/v1/issuers/{office}/submissions", status_code=202)
def stage(
    office: str,
    p: Packet,
    authorization: str = Header(""),
    idempotency_key: str = Header(min_length=6, max_length=120),
):
    # Only a non-public acceptance sandbox. Receipt does not authenticate a signature.
    key = os.getenv("OLU_SANDBOX_TOKEN", "")
    if (
        office != "office_demo"
        or len(key) < 32
        or not secrets.compare_digest(authorization, "Bearer " + key)
    ):
        raise HTTPException(403, "Шлюз вимкнено")
    data = p.model_dump(mode="json")
    h = digest(json.dumps(data, sort_keys=True))
    with connect() as db:
        db.execute("select pg_advisory_xact_lock(44021)")
        old = db.execute(
            "select * from release_artifacts where office=%s and request_id=%s",
            (office, idempotency_key),
        ).fetchone()
        if old:
            if old["digest"] != h:
                raise HTTPException(409, "Конфлікт ключа")
            return {"receipt": old["id"], "status": "review_only"}
        if not db.execute(
            "select 1 from receipts where id=%s and digest=%s", (p.source_id, p.digest)
        ).fetchone():
            raise HTTPException(422, "Файл не збігається")
        last = db.execute(
            "select id,packet from release_artifacts where office=%s and packet->>'external_key'=%s order by received desc limit 1",
            (office, p.external_key),
        ).fetchone()
        if p.predecessor != (last and last["id"]) or p.revision != (
            1 + last["packet"]["revision"] if last else 1
        ):
            raise HTTPException(409, "Помилка версії")
        i = uuid4()
        db.execute(
            "insert into release_artifacts(id,office,request_id,digest,packet) values(%s,%s,%s,%s,%s)",
            (i, office, idempotency_key, h, J(data)),
        )
        return {"receipt": i, "status": "review_only"}
