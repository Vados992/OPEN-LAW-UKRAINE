import os
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb as J

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.getenv("OLU_STATE", str(ROOT / "state")))


def connect():
    return psycopg.connect(
        os.environ["DATABASE_URL"],
        row_factory=dict_row,
        connect_timeout=8,
        options="-c timezone=UTC -c idle_in_transaction_session_timeout=300000",
    )


def init():
    with connect() as db:
        db.execute("select pg_advisory_xact_lock(30452)")
        db.execute((ROOT / "legal/schema.sql").read_text(encoding="utf-8"))


def record(db, key, values):
    db.execute(
        "insert into operations(name,payload) values(%s,%s) on conflict(name) do update set payload=excluded.payload,updated=clock_timestamp()",
        (key, J(values)),
    )


def event(db, kind, key, **data):
    db.execute(
        "insert into changes(kind,ref,detail) values(%s,%s,%s)", (kind, key, J(data))
    )


def audit(db, who, action, object_id, **data):
    db.execute(
        "insert into audit(actor,action,object_id,data) values(%s,%s,%s,%s)",
        (who, action, str(object_id), J(data)),
    )


def read(db, key):
    r = db.execute("select payload from operations where name=%s", (key,)).fetchone()
    return r["payload"] if r else {}
