"""Synthetic roll-call transitions. No altered data leaves the test schema."""

import io, json, zipfile
from datetime import datetime, timezone, timedelta
from test_app import client  # noqa: F401
from legal.db import connect, record
from legal import revisions
from legal.register import capture
from legal.freshness import classify, TARGETS


def test_recency_is_not_process_liveness(client):
    now = datetime.now(timezone.utc)
    assert classify({}, now, 3)[0] == "pending"
    assert classify({"last_ok": now.isoformat()}, now, 3)[0] == "recent"
    assert (
        classify({"last_ok": (now - timedelta(hours=3)).isoformat()}, now, 3)[0]
        == "stale"
    )
    assert (
        classify({"last_ok": (now + timedelta(days=1)).isoformat()}, now, 3)[0]
        == "invalid"
    )
    assert classify({"last_ok": "not a date"}, now, 3)[0] == "invalid"
    with connect() as db:
        for name in TARGETS:
            record(db, "task_" + name, dict(last_ok=now.isoformat()))
        record(
            db,
            "task_refresh_floor",
            dict(last_ok=now.isoformat(), error="internal details", tries=2),
        )
    result = client.get("/v1/freshness")
    report = result.json()
    assert not report["synchronized"] and report["mode"] == "stopped"
    assert "internal details" not in result.text
    assert len(report["feeds"]) == 9
    f = next(x for x in report["feeds"] if x["id"] == "refresh_floor")
    assert f["state"] == "degraded" and f["failures"] == 2 and f["last_success"]


def test_roll_call_transition_and_export(client):
    with connect() as db:
        old = capture(db, "plenary_vote_results", b"fixture-v1", "snapshot")
        new = capture(db, "plenary_vote_results", b"fixture-v2", "snapshot")
        db.execute("insert into deputies values (81,'Example A'),(82,'Example B')")
        db.execute("insert into fractions values (5,'Sample')")
        db.execute(
            "insert into agenda_items(event,bill,title,time_at) values(90001,'90001','Test','12:00')"
        )
        db.execute(
            """insert into floor_votes values(90001,1,'2025-01-01',1,1,0,0,0,false,'81:5:1|82:5:2',%s)""",
            (old,),
        )
        db.execute("insert into batch_state(bundle,manifest) values('floor','{}')")
        revisions.remember(db)
        db.execute("update floor_votes set roster='82:5:2|81:5:1'")
        assert revisions.compare(db, old, old) == 0
    base = client.get("/v1/votes/90001").json()["release"]
    with connect() as db:
        with db.transaction(force_rollback=True):
            revisions.remember(db)
            db.execute("delete from floor_votes")
            assert revisions.compare(db, old, new) == 1
        assert revisions.history(db) == []
        revisions.remember(db)
        db.execute("update floor_votes set roster='81:5:2|82:5:1',receipt=%s", (new,))
        assert revisions.compare(db, old, new) == 1
        revisions.remember(db)
        assert revisions.compare(db, new, new) == 0
    url = "/v1/ballot-revisions?event=90001"
    assert client.get(url + "&release=" + base).status_code == 410
    item = client.get(url).json()["rows"][0]
    assert item["change"] == "amended" and item["prior_sha256"] != item["next_sha256"]
    assert item["detail"]["before"] == item["detail"]["after"]
    assert len(item["detail"]["positions"]) == 2
    assert item["detail"]["positions"][0]["before"]["choice"] == "for"
    result = client.get("/v1/export/votes/90001")
    with zipfile.ZipFile(io.BytesIO(result.content)) as z:
        assert json.loads(z.read("corrections.ndjson"))["id"] == item["id"]
        assert (
            json.loads(z.read("manifest.json"))["files"]["corrections.ndjson"]["rows"]
            == 1
        )
    with connect() as db:
        revisions.remember(db)
        db.execute("delete from floor_votes")
        db.execute(
            """insert into withheld_counts values(90001,'{"for":"1"}',%s)""", (old,)
        )
        assert revisions.compare(db, new, old) == 1
        assert revisions.history(db)[0]["detail"]["positions"] == []
        revisions.remember(db)
        db.execute("delete from withheld_counts")
        assert revisions.compare(db, old, new) == 1
        revisions.remember(db)
        db.execute(
            """insert into floor_votes values(90001,1,'2025-01-01',1,1,0,0,0,false,'81:5:1|82:5:2',%s)""",
            (old,),
        )
        assert revisions.compare(db, new, old) == 1
    first = client.get(url + "&limit=2").json()
    rest = client.get(url + "&limit=2&before=" + str(first["next_before"])).json()
    assert [r["change"] for r in first["rows"] + rest["rows"]] == [
        "restored",
        "removed",
        "withheld",
        "amended",
    ]
    assert rest["next_before"] is None
    assert (
        len(
            [
                r
                for r in client.get("/api/changes?ref=vote:90001").json()
                if r["kind"] == "ballot_revision"
            ]
        )
        == 4
    )
