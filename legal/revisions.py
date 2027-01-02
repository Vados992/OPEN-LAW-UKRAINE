"""Observed changes to validated roll calls, never an assertion about an MP's intent."""

from fastapi import APIRouter, HTTPException, Query
from .db import connect, J, event as notify

router = APIRouter()
CHOICES = ("absent", "for", "against", "abstain", "novote")

# A rejected roster must never be exposed, even through a correction.
SNAPSHOT = """
 select f.event, 'published' as state, f.roster,
 jsonb_build_object('question',question,'date',voted,'yes',yes,'against',against,
 'abstain',abstain,'novote',novote,'absent',absent,'accepted',accepted) as totals
 from floor_votes f
 union all select event,'withheld',null,summary from withheld_counts
"""


def remember(db):
    db.execute("create temp table previous_ballots on commit drop as " + SNAPSHOT)
    db.execute("create unique index on previous_ballots(event)")


def positions(raw):
    result = {}
    if raw:
        for record in raw.split("|"):
            member, group, choice = record.split(":")
            result[member] = {"archive_group": group, "choice": CHOICES[int(choice)]}
    return result


def changes(old, new):
    a, b = positions(old), positions(new)
    return [
        {"archive_id": k, "before": a.get(k), "after": b.get(k)}
        for k in sorted(a.keys() | b.keys())
        if a.get(k) != b.get(k)
    ]


def compare(db, previous, current):
    """Call after validation, inside the publication transaction."""
    rows = db.execute(
        """with latest as ("""
        + SNAPSHOT
        + """)
        select coalesce(p.event,n.event) as event,p.state as old,n.state as new,
        p.totals as before,n.totals as after,p.roster as first,n.roster as last
        from previous_ballots p full join latest n using(event)
        where (p.event is not null or exists(select from ballot_revisions r where r.event=n.event))
        and (p.state,p.totals,p.roster) is distinct from (n.state,n.totals,n.roster)
        order by 1"""
    )
    count = 0
    for r in rows:
        kind = "amended"
        if not r["new"]:
            kind = "removed"
        elif r["new"] == "withheld":
            kind = "withheld"
        elif r["old"] != "published":
            kind = "restored"
        delta = changes(r["first"], r["last"]) if r["first"] and r["last"] else []
        if not delta and r["before"] == r["after"] and r["old"] == r["new"]:
            continue
        detail = {
            "from_status": r["old"] or "missing",
            "to_status": r["new"] or "missing",
            "before": r["before"],
            "after": r["after"],
            "positions": delta,
        }
        i = db.execute(
            """insert into ballot_revisions(event,prior_receipt,next_receipt,change,detail)
            values(%s,%s,%s,%s,%s) returning id""",
            (r["event"], previous, current, kind, J(detail)),
        ).fetchone()["id"]
        notify(
            db, "ballot_revision", "vote:" + str(r["event"]), revision=i, change=kind
        )
        count += 1
    db.execute("drop table pg_temp.previous_ballots")
    return count


def history(db, number=None, before=None, limit=None):
    sql = """select b.id,b.event,b.observed,b.change,b.prior_receipt,b.next_receipt,
        p.digest as prior_sha256,n.digest as next_sha256,b.detail
        from ballot_revisions b join receipts p on p.id=b.prior_receipt
        join receipts n on n.id=b.next_receipt where true"""
    params = []
    if number is not None:
        sql += " and b.event=%s"
        params.append(number)
    if before is not None:
        sql += " and b.id<%s"
        params.append(before)
    sql += " order by b.id desc"
    if limit is not None:
        sql += " limit %s"
        params.append(limit)
    return db.execute(sql, params).fetchall()


@router.get("/v1/ballot-revisions")
def ledger(
    event: int | None = Query(None, gt=0, le=2147483647),
    before: int | None = Query(None, gt=0, le=9223372036854775807),
    limit: int = Query(20, ge=1, le=50),
    release: str = "",
):
    from .paths import version

    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        v = version(db)
        if release and release != v:
            raise HTTPException(410, "Випуск даних змінився")
        rows = history(db, event, before, limit + 1)
        return {
            "release": v,
            "scope": "observed IX roll-call archive changes since RC4 import baseline",
            "rows": rows[:limit],
            "next_before": rows[limit - 1]["id"] if len(rows) > limit else None,
        }
