"""Public source regression checks. Fixtures are immutable snapshots. No external traffic."""

import secrets
import pytest
from test_app import client, EDITOR, REVIEW  # noqa: F401
from legal.db import connect
from legal.register import install, validated_row, replace


@pytest.fixture(scope="module")
def full(client):  # noqa: F811
    install()
    install()
    return client


def test_inventory_and_etag(full):
    x = full.get("/v1/coverage")
    assert (
        full.get(
            "/v1/coverage", headers={"If-None-Match": x.headers["etag"]}
        ).status_code
        == 304
    )
    data = x.json()
    assert len(data["registers"]) == 35
    s = data["summary"]
    assert (s["bills"], s["votes"], s["choices"], s["amendments"]) == (
        16099,
        22841,
        9431950,
        185,
    )
    assert {i["ref"] for i in data["issues"] if i["reason"] == "tally mismatch"} == {
        "52",
        "1589",
        "1590",
        "1591",
    }
    assert full.get("/v1/votes/52/ballots").status_code == 404
    assert full.get("/v1/votes/25565/ballots?release=obsolete").status_code == 410


def test_f01_f05_f06(full):
    d = full.get("/v1/bills/8313/timeline").json()
    assert (
        len({a["mandate"]["code"] for a in d["initiators"]})
        == len(d["initiators"])
        == 7
    )
    assert d["act"]["reg"] == "3494-20"
    assert d["signature_events"] and not d["signature_verified"]
    assert len({(r["doc"], r["amendment"]) for r in d["amendments"]}) == 185
    assert d["committees"] and len(d["votes"]) == 9
    assert any(v["scope"] == "whole" and v["event"] == 25565 for v in d["votes"])
    assert (
        full.get("/v1/evidence/" + str(d["historical_card"])).json()["source"] == "S11"
    )
    assert full.get("/v1/bills/NOT-A-BILL/timeline").status_code == 404


def test_f02_f04(full):
    path = "/v1/votes/25565/ballots"
    d = full.get(path).json()
    assert [d[k] for k in ("yes", "against", "abstain", "novote", "absent")] == [
        273,
        0,
        2,
        47,
        81,
    ]
    assert d["checked_rows"] == d["matched"] == 403
    assert len(d["by_group"]) == 9 and d["faction_disagreements"] == 9
    assert sum(g["for"] for g in d["by_group"].values()) == 273
    assert full.get(path + "?choice=YES").json()["matched"] == 273
    x = full.get(path + "?member=mp-d217_1_skl9").json()["rows"][0]
    assert (
        x["group_basis"] == "html_protocol"
        and x["group"] == "1"
        and x["archive_group"] == "0"
    )
    assert full.get(path + "?choice=other").status_code == 422
    assert full.get("/v1/votes/33425/ballots").json()["reconciled"] == "partial"
    assert full.get(
        "/v1/members/mp-sn54_skl9/events?since=2023-11-22&until=2023-11-22"
    ).json()["events"]


def test_f03_bad_vote():
    with pytest.raises(ValueError):
        validated_row({"results": "2:1:9"}, {"2"}, {"1"})


def test_o01_rollback(full):
    with pytest.raises(ValueError), connect() as db:
        replace(db, "fractions", [])
    assert full.get("/v1/votes/25565/ballots").json()["matched"] == 403


def test_finance_chain(full):
    b = full.get("/v1/bills/14000/timeline").json()["budget"]
    assert b["direct"] and b["related"] == "14208" and b["beneficiary"] == "unknown"
    assert b["M1"]["counts"]["for"] == 257
    assert (
        b["M4"][1]["mp_reimbursement"] - b["M4"][0]["mp_reimbursement"]
        == b["M2"]["delta"]
        == 265668700
    )
    assert not full.get("/v1/bills/14208/timeline").json()["budget"]["direct"]
    assert full.get("/v1/votes/33428/ballots").json()["yes"] == 241
    assert all(not x["pre_vote_confirmed"] for x in full.get("/v1/alerts").json())


def test_history(full):
    p = "/v1/acts/3494-20"
    d = full.get(p).json()
    assert d["calendar"] and d["sections"]
    assert full.get(p + "?as_of=2018-01-01").status_code == 404
    assert full.get(p + "?known_at=2024-01-01T00:00:00").status_code == 422
    assert full.get(p + "?known_at=2020-01-01T00:00:00Z").status_code == 404
    assert full.get(p + "/diff", params={"from": d["sha"], "to": d["sha"]}).json() == []


def test_civic(full):
    b = full.get("/v1/bills/14000/timeline").json()["budget"]
    h = {"X-OLU-Case": "1"}
    x = full.post(
        "/v1/cases",
        headers=h,
        json=dict(release=b["release"], kind=next(iter(b["M5"]))),
    ).json()
    assert "key" not in x and x["recovery"]
    url = "/v1/cases/" + x["id"]
    assert not x["automatic_submission"] and full.get(url).status_code == 403
    assert "secret" not in full.get(url, headers=h).json()
    assert (
        full.post(url, json=dict(revision=0, action="submitted"), headers=h).status_code
        == 409
    )
    for i, step in enumerate(
        ["reviewed", "authorised", "submitted", "acknowledged", "answered", "closed"]
    ):
        if step == "submitted":
            assert (
                full.post(
                    url, json=dict(revision=i, action=step), headers=h
                ).status_code
                == 422
            )
        r = full.post(
            url,
            json=dict(revision=i, action=step, reference="private-marker"),
            headers=h,
        )
        assert not r.json()["sent_by_system"]
    assert "private-marker" not in full.get("/v1/changes").text
    assert (
        full.delete(url, headers=h).status_code == 200
        and full.get(url, headers=h).status_code == 404
    )


def test_optin_and_edge(full):
    data = full.get("/v1/bills/8313/timeline").json()
    ref = "bill:8313"
    x = full.post("/v1/optins", params=dict(ref=ref)).json()
    h = {"Authorization": "Bearer " + x["key"]}
    url = "/v1/optins/" + x["id"]
    assert full.get(url).status_code == 404
    arg = dict(
        kind="committee",
        subject=ref,
        target="test",
        receipt=data["historical_card"],
        locator="test",
        valid_from="2023-01-01",
    )
    api = "/v1/staff/links"
    assert full.post(api, json=arg, headers=REVIEW).status_code == 403
    key = full.post(api, json=arg, headers=EDITOR).json()["id"]
    decide = api + "/" + key + "?reason=testing&action="
    assert full.post(decide + "published", headers=EDITOR).status_code == 403
    assert full.post(decide + "published", headers=REVIEW).status_code == 200
    assert (
        full.get("/v1/bills/8313/timeline").json()["references"][0]["target"] == "test"
    )
    msg = full.get(url, headers=h).json()[0]
    assert full.post(url + "/read?last=" + str(msg["id"]), headers=h).status_code == 200
    assert full.get(url, headers=h).json() == []
    assert full.post(decide + "withdrawn", headers=REVIEW).status_code == 200
    assert not full.get("/v1/bills/8313/timeline").json()["references"]
    assert full.delete(url, headers=h).status_code == 200
    assert full.get(url, headers=h).status_code == 404


def test_sandbox(full, monkeypatch):
    x = full.get("/v1/coverage").json()["receipts"]["S11"]
    doc = dict(
        external_key="test",
        revision=1,
        source_id=x["receipt"],
        digest=x["digest"],
        event_date="2023-01-01",
        document_type="law",
    )
    path = "/v1/issuers/office_demo/submissions"
    h = {"Idempotency-Key": "testing-01"}
    assert full.post(path, headers=h, json=doc).status_code == 403
    token = secrets.token_hex(32)
    monkeypatch.setenv("OLU_SANDBOX_TOKEN", token)
    h["Authorization"] = "Bearer " + token
    result = full.post(path, headers=h, json=doc).json()
    assert (
        result["status"] == "review_only"
        and full.post(path, headers=h, json=doc).json() == result
    )
    doc["revision"] = 2
    assert full.post(path, headers=h, json=doc).status_code == 409
    h["Idempotency-Key"] = "testing-02"
    assert full.post(path, headers=h, json=doc).status_code == 409
    doc["predecessor"] = result["receipt"]
    assert full.post(path, headers=h, json=doc).status_code == 202


def test_f07_f08(full):
    from legal.adviser import explicit_exception_lost

    assert explicit_exception_lost("Можна за згодою сторін", "Можна")
    assert not explicit_exception_lost(
        "Можна за згодою сторін", "Можна за згодою сторін"
    )
    source = full.get("/v1/coverage").json()["receipts"]["S11"]["receipt"]
    data = dict(
        kind="commencement",
        subject="act:3494-20",
        target="article:9",
        receipt=source,
        locator="synthetic",
        valid_from="2026-01-01",
        valid_to="2026-10-01",
    )
    api = "/v1/staff/links"
    link = full.post(api, json=data, headers=EDITOR).json()["id"]
    decision = api + "/" + link + "?reason=testing&action="
    assert full.post(decision + "published", headers=REVIEW).is_success
    for stamp, status in [
        ("2025-12-31", "pending"),
        ("2026-01-01", "in_interval"),
        ("2026-10-01", "ended"),
    ]:
        d = full.get("/v1/acts/3494-20?as_of=" + stamp).json()
        assert d["links"][0]["interval_state"] == status
        assert d["applicability"] == "requires_review"
    assert full.post(decision + "withdrawn", headers=REVIEW).is_success


def test_f09(full):
    reg = "254к/96-вр"
    d = full.get("/v1/acts/" + reg + "?article=57").json()
    req = dict(
        reg=reg,
        sha=d["sha"],
        seq=d["sections"][0]["seq"],
        note=d["sections"][0]["content"][:2300],
    )
    x = full.post("/v1/optins", params=dict(ref=reg)).json()
    h = {"Authorization": "Bearer " + x["key"]}
    url = "/v1/optins/" + x["id"]
    uid = full.post("/api/staff/draft", json=req, headers=EDITOR).json()["id"]
    claim = "/v1/claims/" + uid
    for action in ["publish", "withdraw"]:
        assert full.post(
            "/api/staff/decision",
            headers=REVIEW,
            json=dict(action=action, id=uid, reason="test"),
        ).is_success
        assert bool(full.get(claim).json()["text"]) == (action == "publish")
        assert [x["kind"] for x in full.get(url, headers=h).json()] == [action]
    assert full.delete(url, headers=h).is_success
    for action, expected in [("hold", 409), ("release", 200)]:
        assert full.post(
            "/api/staff/decision",
            headers=REVIEW,
            json=dict(action=action, reg=reg, sha=d["sha"], reason="test"),
        ).is_success
        assert full.get("/v1/acts/" + reg).status_code == expected


def test_context_and_export(full):
    x = full.get("/v1/export/bills/8313")
    assert x.headers["content-disposition"].startswith("attachment;")
    data = x.json()
    assert {r["source"] for r in data["bill"]["context"]} == {"S15", "S16"}
    assert (
        data["bill"]["initiators"]
        == full.get("/v1/bills/8313/timeline").json()["initiators"]
    )
    assert all(len(r["digest"]) == 64 for r in data["evidence"])
    assert len(full.get("/v1/coverage").json()["withheld"]) == 4


def test_grounded_parliament_answer(full):
    x = full.post("/api/ask", json={"q": "Хто голосував за проєкт № 8313?"}).json()
    assert x["mode"] == "parliament" and x["number"] == "8313"
    assert (
        len(x["ballots"]) == 9
        and next(v["yes"] for v in x["ballots"] if v["event"] == 25565) == 273
    )
    assert "Третьякова" in x["text"]
    assert (
        full.post("/api/ask", json={"q": "Кто голосовал за проект № 99999?"}).json()[
            "mode"
        ]
        == "insufficient"
    )


def test_unknown_identity(full):
    # A name alone cannot authorize a mandate assignment.
    from legal.paths import dossier

    with connect() as db:
        with db.transaction(force_rollback=True):
            db.execute(
                """update bill_index set body=jsonb_set(body,'{initiators,0,mp,person,surname}',to_jsonb('Інша'::text)) where number='8313'"""
            )
            d = dossier(db, "8313")
            assert d["initiators"][0]["mandate"] is None
            assert sum(bool(a["mandate"]) for a in d["initiators"]) == 6


def test_invalid_context(full, monkeypatch):
    from legal import context_sources as ctx

    with pytest.raises(ValueError):
        ctx.parse("S16", b"<html>" + b"X" * 3000 + b"</html>")
    response = full.get("/v1/coverage").json()
    assert response["registers"]["S02"]["status"] == "snapshot"
    assert response["registers"]["S18"]["status"] == "discovery_only"


def test_packet_roundtrip(full):
    import csv, io, zipfile, hashlib, json

    url = "/v1/export/votes/25565"
    d = full.get(url)
    assert d.status_code == 200 and full.get(url).content == d.content
    assert (
        full.get(url, headers={"If-None-Match": d.headers["etag"]}).status_code == 304
    )
    with zipfile.ZipFile(io.BytesIO(d.content)) as z:
        m = json.loads(z.read("manifest.json"))
        assert all(
            hashlib.sha256(z.read(k)).hexdigest() == v["sha256"]
            for k, v in m["files"].items()
        )
        records = list(csv.DictReader(io.StringIO(z.read("ballots.csv").decode())))
        assert len(records) == 403 and sum(x["choice"] == "for" for x in records) == 273
        assert len({x["mandate_id"] for x in records}) == 403
    assert full.get("/v1/votes/25565").json()["population"] == {
        "listed": 403,
        "excluding_absent": 322,
    }
    assert full.get(url + "?release=stale").status_code == 410
    assert full.get(url + "?safe=true").is_success


def test_time_question_and_correction(full):
    r = full.post(
        "/v1/questions", json=dict(q="Поясніть", reg="254к/96-вр", article="57")
    ).json()
    assert r["mode"] == "review"
    entry = r["evidence"][0]
    pin = {k: entry[k] for k in ("reg", "seq", "sha")}
    res = full.post("/v1/corrections", json={**pin, "note": "Private content"})
    assert res.status_code == 202
    status = full.get("/v1/corrections/" + res.json()["id"]).json()
    assert status["state"] == "open" and set(status) == {"state", "opened", "closed"}


def test_replay_preserves_alerts(full):
    from legal.register import archived, publish, GROUPS

    with connect() as db:
        with db.transaction(force_rollback=True):
            count = db.execute("select count(*) n from changes").fetchone()["n"]
            db.execute(
                "update batch_state set manifest=manifest-'parser' where bundle='dates'"
            )
            publish(db, "dates", {k: archived(k) for k in GROUPS["dates"]}, "replay")
            assert db.execute("select count(*) n from changes").fetchone()["n"] == count
            assert db.execute(
                "select 1 from operations where name='replay_dates'"
            ).fetchone()
