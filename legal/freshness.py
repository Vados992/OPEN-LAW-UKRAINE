"""Report successful local synchronizations, not the legal currency of the source."""

from datetime import datetime
from fastapi import APIRouter
from .db import connect

router = APIRouter()

# Allow two daily cycles or a fixed grace period for higher-frequency feeds.
TARGETS = {
    "bulk": ("Тексти нормативних актів", 48),
    "refresh_dates": ("Публікації й календар редакцій", 48),
    "refresh_bills": ("Картки законопроєктів та ініціатори", 48),
    "refresh_floor": ("Поіменні голосування та порядок денний", 48),
    "vote_list": ("Перелік протоколів ВРУ", 3),
    "recent": ("Зміни документів", 12),
    "catalogue": ("Каталог документів", 3),
    "monitor": ("Бюджетні матеріали", 3),
    "refresh_context": ("Додаткові роз’яснення установ", 48),
}


def classify(job, now, hours):
    stamp = job.get("last_ok")
    age = None
    if stamp:
        try:
            age = (now - datetime.fromisoformat(stamp)).total_seconds()
        except (ValueError, TypeError):
            return "invalid", None
        if age < 0:
            return "invalid", None
    if job.get("error"):
        return "degraded", age
    if age is None:
        return "pending", None
    if age >= hours * 3600:
        return "stale", age
    return "recent", age


def describe(db):
    now = db.execute("select now() as ts").fetchone()["ts"]
    jobs = {
        r["name"]: r
        for r in db.execute(
            "select name,payload,updated from operations where name like 'task_%' or name='worker_mode'"
        )
    }
    worker = db.execute("""select exists(select from pg_locks where locktype='advisory'
        and classid=0 and objid=38000 and objsubid=1 and granted
        and database=(select oid from pg_database where datname=current_database())) as online""").fetchone()[
        "online"
    ]
    mode = (
        jobs.get("worker_mode", {}).get("payload", {}).get("mode", "unknown")
        if worker
        else "stopped"
    )
    feeds = []
    for name, (label, hours) in TARGETS.items():
        obs = jobs.get("task_" + name, {})
        job = obs.get("payload", {})
        state, age = classify(job, now, hours)
        if job.get("running") and (now - obs["updated"]).total_seconds() > 3600:
            state = "stalled"
        feeds.append(
            dict(
                id=name,
                label=label,
                state=state,
                last_success=job.get("last_ok") if state != "invalid" else None,
                age_seconds=int(age) if age is not None else None,
                threshold_hours=hours,
                updated=obs.get("updated"),
                running=bool(job.get("running")),
                failures=job.get("tries", 0),
                degraded_sources=job.get("degraded_sources", []),
            )
        )
    return dict(
        observed=now,
        mode=mode,
        feeds=feeds,
        synchronized=mode == "online" and all(f["state"] == "recent" for f in feeds),
        scope="local synchronization only; not a legal or production readiness certificate",
    )


@router.get("/v1/freshness")
def freshness():
    with connect() as db:
        db.execute("set transaction isolation level repeatable read, read only")
        return describe(db)
