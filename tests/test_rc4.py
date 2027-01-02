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
    for offset in range(3):
        page = client.get(f"/v1/votes/90001/ballots?offset={offset}&limit=1").json()
        assert page["matched"] == 2 and page["by_group"]["5"]["for"] == 1
        assert [x["id"] for x in page["rows"]] == [82, 81][offset : offset + 1]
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


def test_receipt_reconciliation(client):
    import gzip, hashlib
    from legal.verify_evidence import validate_receipt, verify
    import pytest

    bad = {
        "id": 1,
        "data": gzip.compress(b"case A"),
        "digest": hashlib.sha256(b"case B").hexdigest(),
    }
    with pytest.raises(ValueError, match="Receipt mismatch"):
        validate_receipt(bad)

    def archive(pos):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(
                "plenary_vote_results-skl9.tsv",
                "id_event\tresults\n90999\t" + pos + "\n",
            )
        return buf.getvalue()

    with connect() as db:
        with db.transaction(force_rollback=True):
            # Scope this test to actual archive bytes, isolated from synthetic non-ZIP receipts.
            db.execute("delete from ballot_revisions")
            before = capture(
                db, "plenary_vote_results", archive("1:2:1|2:5:0"), "snapshot"
            )
            after = capture(
                db, "plenary_vote_results", archive("1:5:1|2:5:0"), "snapshot"
            )
            db.execute(
                """insert into floor_votes values(90999,2,'2025-01-02',1,0,0,0,1,false,'1:2:1|2:5:0',%s)""",
                (before,),
            )
            revisions.remember(db)
            db.execute(
                "update floor_votes set roster='1:5:1|2:5:0',receipt=%s where event=90999",
                (after,),
            )
            assert revisions.compare(db, before, after) == 1
            r = verify(db)
            assert r["comparisons"] == r["positions"] == r["group_code_changes"] == 1
            assert not r["choice_changes"] and not r["added_or_removed"]
            db.execute(
                """update ballot_revisions set detail='{"positions":[]}'::jsonb"""
            )
            with pytest.raises(ValueError, match="Roll-call mismatch"):
                verify(db)


def test_one_stalled_source_does_not_skip_other_jobs(client, monkeypatch):
    from legal import worker
    from legal.db import read

    def catalogue():
        raise TimeoutError("synthetic feed delay")

    def recent():
        return None

    monkeypatch.setattr(worker, "JOBS", {catalogue: 180, recent: 14400})
    with connect() as db:
        record(db, "task_catalogue", {"last_ok": "2026-03-01T10:00:00+00:00"})
    worker.cycle()
    with connect() as db:
        first = read(db, "task_catalogue")
        assert first["error"] == "TimeoutError" and first["tries"] == 1
        assert first["last_ok"] == "2026-03-01T10:00:00+00:00"
        assert read(db, "task_recent")["last_ok"]
    worker.cycle()
    with connect() as db:
        assert read(db, "task_catalogue") == first


def test_search_tracks_updated_ukrainian_title_and_number(client):
    with connect() as db:
        with db.transaction(force_rollback=True):
            db.execute(
                "insert into acts(reg,title,number,origin) values('tmp-check','Єдина назва','Ї-Ґ','test')"
            )
            db.execute("update acts set title='Інша назва' where reg='tmp-check'")
            row = db.execute(
                "select title_fold,number_fold from acts where reg='tmp-check'"
            ).fetchone()
            assert row == {"title_fold": "інша назва", "number_fold": "ї-ґ"}
    matched = client.get("/api/acts", params={"q": "КОНСТИТУЦІЯ"}).json()
    assert any(item["reg"] == "254к/96-вр" for item in matched)


def test_model_requires_quantity_and_limits_without_disclosing_question(monkeypatch):
    from legal import adviser
    import httpx

    quote = "Стаття 6. Відпустка надається тривалістю не менш як 24 календарних дні за відпрацьований робочий рік."

    def post(url, **options):
        request = options["json"]["messages"]
        assert "PRIVATE-QUESTION" not in repr(request)
        assert "не менш як" in repr(request)
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "message": {
                    "content": '{"summary":"Відпустка надається тривалістю не менш як кілька днів за відпрацьований робочий рік."}'
                }
            },
        )

    monkeypatch.delenv("OLU_DB_ROLE", raising=False)
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(adviser.httpx, "post", post)
    diag = {}
    assert (
        adviser.model("PRIVATE-QUESTION", [{"content": quote}], diagnostics=diag)
        is None
    )
    assert diag == {"reason": "quantity"}
    assert adviser.body_numbers(quote) == {"24"}
