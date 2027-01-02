"""Single scheduler. Tasks have independent clocks, retry state and persistent checkpoints."""

import time, os, json, tempfile, traceback, re, shutil
from urllib.parse import unquote, quote
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import httpx
from .db import STATE, ROOT, connect, record, read, init
from .indexer import decode, reg_ok, apply, staging, flush, ingest, tidy
from .parliament import monitor, archive, enrich, ballot, save_vote

DATA = "https://data.rada.gov.ua/"
BULK = {
    "cards.zip": "cards-json.zip",
    "info.zip": "texts-json.zip",
    "laws.zip": "text/texts.zip",
}


class Cooldown(Exception):
    pass


def request(path, meeting=False):
    key = "meeting" if meeting else "data"
    now = datetime.now(ZoneInfo("Europe/Kyiv")).date().isoformat()
    with connect() as db:
        state = read(db, "quota_" + key)
        if state.get("day") != now:
            state = {"day": now, "used": 0, "next": state.get("next", 0)}
    delay = state["next"] - time.time()
    if delay > 12:
        raise Cooldown("waiting for source")
    time.sleep(max(delay, 0))
    remaining = 190_000_000 - state["used"]
    if remaining <= 0:
        raise Cooldown("daily cap")
    url = ("https://meeting.rada.gov.ua/" if meeting else DATA) + path
    body = bytearray()
    try:
        with httpx.stream(
            "GET",
            url,
            headers={"User-Agent": "OpenData", "Accept-Encoding": "identity"},
            # Keep a slow HTML catalogue from occupying a complete import window.
            timeout=httpx.Timeout(120 if path.endswith(".zip") else 35, connect=12),
        ) as r:
            if r.status_code in (403, 429, 503):
                header = r.headers.get("retry-after", "")
                state["next"] = time.time() + max(
                    3600, int(header) if header.isdigit() else 0
                )
            r.raise_for_status()
            cap = min(remaining, 85_000_000 if path.endswith(".zip") else 24_000_000)
            if int(r.headers.get("content-length", "0")) > cap:
                raise Cooldown("download cap")
            for chunk in r.iter_bytes(65536):
                body.extend(chunk)
                if len(body) > cap:
                    raise Cooldown("download cap")
        if not body:
            raise ValueError("empty response")
        return bytes(body)
    finally:
        state.update(
            used=state["used"] + len(body), next=max(time.time() + 9, state["next"])
        )
        with connect() as db:
            record(db, "quota_" + key, state)


def bulk():
    dest = STATE / "bulk"
    with tempfile.TemporaryDirectory(dir=STATE) as folder:
        from pathlib import Path

        temp = Path(folder)
        for k, v in BULK.items():
            raw = request("ogd/zak/perv/" + v)
            if not raw.startswith(b"PK"):
                raise ValueError("expected ZIP")
            (temp / k).write_bytes(raw)
        ingest(temp)
        dest.mkdir(exist_ok=True)
        for k in BULK:
            shutil.move(temp / k, dest / k)


def enqueue(db, regs, priority):
    with db.cursor() as c:
        c.executemany(
            """insert into queue(reg,priority) select %s,%s where not exists(
             select 1 from acts where reg=%s and active and (origin='bulk' or %s>=5 or (%s=2 and checked>now()-interval '24 hours')))
             on conflict(reg) do update set priority=least(queue.priority,excluded.priority)""",
            [(r, priority, r, priority, priority) for r in regs if reg_ok(r)],
        )


def catalog_page(db, doc, page):
    count = int(re.search(r"<h1>Всі документи.*?\[(\d+)\]", doc)[1])
    items = {
        unquote(k).lower(): tidy(v)
        for k, v in re.findall(r'<li><a href="/go/([^"]+)">(.*?)</a>', doc, re.S)
    }
    if not items or len(items) < min(1000, count - 1000 * (page - 1)):
        raise ValueError("incomplete catalogue page")
    with db.cursor() as c:
        c.executemany(
            """insert into catalogue(reg,title) values(%s,%s) on conflict(reg) do update set
        title=excluded.title,seen=now()""",
            items.items(),
        )
    enqueue(db, items, 8)
    record(
        db,
        "catalogue",
        dict(
            total=count,
            page=page,
            next=1 if page * 1000 >= count else page + 1,
            invalid=sum(not reg_ok(r) for r in items),
        ),
    )


def catalogue():
    with connect() as db:
        p = read(db, "catalogue").get("next", 1)
    raw = request("laws/main/a" + ("/page" + str(p) if p > 1 else ""))
    with connect() as db:
        catalog_page(db, decode(raw), p)


def recent():
    items = decode(request("laws/main/r.txt")).lower().strip().split()
    if not items or not all(map(reg_ok, items)):
        raise ValueError("register format")
    with connect() as db:
        enqueue(db, items, 2)
        record(db, "recent", dict(entries=len(items), unique=len(set(items))))


def fetch_one():
    with connect() as db:
        # Reserve one slot in four for older unprocessed catalogue entries.
        counter = read(db, "queue_turn").get("counter", 0)
        record(db, "queue_turn", {"counter": (counter + 1) % 4})
        job = None
        if counter == 3:
            job = db.execute(
                "select reg from queue where retry<=now() and priority>=5 order by retry limit 1"
            ).fetchone()
        if job is None:
            job = db.execute(
                "select reg from queue where retry<=now() order by priority,retry limit 1"
            ).fetchone()
        if not job:
            return
    r = job["reg"]
    key = quote(r, safe="/")
    try:
        card = json.loads(request(f"laws/card/{key}.json"))
        if card["nreg"].lower() != r:
            raise ValueError("identity")
        card["nreg"] = r
        raw = request(f"laws/show/{key}.txt")
        with connect() as db:
            db.execute("select pg_advisory_xact_lock(30553)")
            staging(db)
            apply(db, card, card["datred"], raw, origin="api")
            flush(db)
            db.execute(
                "update acts set checked=now() where reg=%s and origin='api'", (r,)
            )
            db.execute("delete from queue where reg=%s", (r,))
    except Cooldown:
        raise
    except Exception as exc:
        with connect() as db:
            db.execute(
                """update queue set attempts=attempts+1,retry=now()+interval '1 hour'*least(48,3*(attempts+1)),
        problem=%s where reg=%s""",
                (type(exc).__name__, r),
            )
        raise


def vote_list():
    doc = decode(request("work/main/voting", True))
    keys = list(dict.fromkeys(re.findall(r"/work/vote/(vot-\d+_skl\d+)", doc)))
    schedule_votes(keys)


def schedule_votes(keys):
    if not keys or not all(re.fullmatch(r"vot-\d+_skl\d+", k) for k in keys):
        raise ValueError("invalid vote list")
    with connect() as db, db.cursor() as c:
        c.executemany(
            """insert into vote_queue(key) select %s where not exists(select 1 from votes where key=%s
        and updated>now()-interval '2 days') on conflict do nothing""",
            [(k, k) for k in keys],
        )


def vote_one():
    with connect() as db:
        x = db.execute(
            "select key from vote_queue where retry<=now() order by retry,key desc limit 1"
        ).fetchone()
        if not x:
            return
        db.execute(
            "update vote_queue set retry=now()+interval '1 hour' where key=%s",
            (x["key"],),
        )
    v = ballot(decode(request("work/vote/" + x["key"], True)), x["key"])
    with connect() as db:
        save_vote(db, v)
        db.execute("update votes set updated=now() where key=%s", (x["key"],))
        db.execute("delete from vote_queue where key=%s", (x["key"],))


def bootstrap():
    init()
    STATE.mkdir(exist_ok=True, parents=True)
    ingest(ROOT / "seed", seed=True)
    with connect() as db:
        archive(db)
        if not read(db, "vote_seed"):
            initial = json.loads((ROOT / "seed/vote-list.json").read_text())
            schedule_votes(initial.pop("keys"))
            record(db, "vote_seed", initial)


from .register import (
    install,
    install_corpus,
    refresh_floor,
    refresh_bills,
    refresh_dates,
)

from .context_sources import refresh_context

JOBS = {
    refresh_floor: 86400,
    refresh_bills: 86400,
    refresh_dates: 86400,
    bulk: 86400,
    refresh_context: 86400,
    vote_list: 3600,
    vote_one: 45,
    monitor: 3600,
    enrich: 90,
    catalogue: 180,
    recent: 14400,
    fetch_one: 30,
}


def cycle():
    for job, interval in JOBS.items():
        name = "task_" + job.__name__
        with connect() as db:
            prev = read(db, name)
            if prev.get("due", 0) > time.time():
                continue
            record(db, name, {**prev, "running": True})
        try:
            extra = job()
            result = dict(
                last_ok=datetime.now(timezone.utc).isoformat(),
                due=time.time() + interval,
            )
            if job is refresh_context and extra and extra.get("degraded_sources"):
                result.update(
                    error="ContextUnavailable",
                    last_ok=prev.get("last_ok"),
                    tries=prev.get("tries", 0) + 1,
                    **extra,
                )
        except Exception as exc:
            tries = prev.get("tries", 0) + 1
            result = dict(
                last_ok=prev.get("last_ok"),
                error=type(exc).__name__,
                tries=tries,
                due=time.time() + min(interval, 1800, 30 * 2 ** min(tries, 6)),
            )
            if not isinstance(exc, Cooldown):
                traceback.print_exc()
        with connect() as db:
            record(db, name, result)


def main():
    init()
    with connect() as guard:
        guard.autocommit = True
        if not guard.execute("select pg_try_advisory_lock(38000) ok").fetchone()["ok"]:
            return
        record(
            guard,
            "worker_mode",
            {"mode": "offline" if os.getenv("OLU_OFFLINE") == "1" else "online"},
        )
        bootstrap()
        install()
        install_corpus()
        next_expiry = 0
        while True:
            guard.execute("select 1")
            if (
                os.getenv("OLU_DB_ROLE") == "olu_worker"
                and time.monotonic() >= next_expiry
            ):
                guard.execute("select public.olu_expire()")
                next_expiry = time.monotonic() + 600
            if os.getenv("OLU_OFFLINE") != "1":
                cycle()
            time.sleep(10)


if __name__ == "__main__":
    main()
