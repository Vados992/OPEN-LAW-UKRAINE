import gzip, os, secrets, json, zipfile, shutil
import pytest, psycopg, pyotp
from legal import staff
from fastapi.testclient import TestClient
from legal import adviser, worker, parliament
from legal.db import ROOT, connect, read
from legal.main import app
from legal.indexer import ingest, reg_ok, apply, staging, flush

EDITOR = {}
REVIEW = {}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    schema = "test_" + secrets.token_hex(6)
    dsn = os.environ["DATABASE_URL"]
    conn = psycopg.connect
    with conn(dsn) as db:
        db.execute("create schema " + schema)

    def isolated(*args, **kwargs):
        kwargs["options"] = kwargs.get("options", "") + " -c search_path=" + schema
        return conn(*args, **kwargs)

    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(psycopg, "connect", isolated)
            mp.setattr(worker, "STATE", tmp_path_factory.mktemp("state"))
            mp.delenv("OLLAMA_URL", raising=False)
            worker.bootstrap()
            worker.bootstrap()
            with TestClient(app, base_url="https://localhost") as c:
                for duty, headers in (("editor", EDITOR), ("reviewer", REVIEW)):
                    login = "individual-" + duty
                    password = secrets.token_urlsafe(24)
                    factor = pyotp.random_base32()
                    staff.provision(login, duty, password, factor)
                    session = c.post(
                        "/api/staff/session",
                        json=dict(
                            login=login,
                            password=password,
                            code=pyotp.TOTP(factor).now(),
                        ),
                    )
                    headers["Authorization"] = (
                        "Bearer " + session.json()["access_token"]
                    )
                yield c
    finally:
        with conn(dsn) as db:
            db.execute("drop schema " + schema + " cascade")


def ask(c, q):
    r = c.post("/api/ask", json={"q": q})
    assert r.status_code == 200
    return r.json()


def test_bootstrap(client):
    assert client.get("/health").json()["indexed"]
    assert client.get("/api/status").json()["indexed"] == 6
    assert client.get("/api/report").json()["version"] == "3.0.0"
    assert client.get("/monitor").status_code == 200
    assert client.get("/").status_code == 200


def test_constitution(client):
    a = ask(client, "Що гарантує стаття 57 Конституції України?")
    assert a["mode"] in ["review", "extract", "reviewed"]
    r = a["evidence"][0]
    assert r["reg"] == "254к/96-вр" and r["article"] == "57"
    assert "знати свої права" in r["content"] and "zakon.rada.gov.ua" in r["link"]


def test_leave(client):
    r = ask(client, "Яка тривалість щорічної основної відпустки?")["evidence"][0]
    assert (r["reg"], r["article"]) == ("504/96-вр", "6") and "24 календарних" in r[
        "content"
    ]


def test_empty(client):
    assert ask(client, "зззцанезнайдено")["mode"] == "insufficient"
    assert ask(client, "Стаття 99999 Конституції України")["mode"] == "insufficient"
    assert client.get("/api/document?reg=bad").status_code == 404


def test_archive(client):
    assert ask(client, "Стаття 57 Конституції")["mode"] == "review"
    ingest(ROOT / "seed")
    assert ask(client, "Стаття 57 Конституції")["mode"] == "extract"
    assert ask(client, "Суд і стаття 57 Конституції")["mode"] == "review"


def test_replay(client):
    assert ingest(ROOT / "seed")["changed"] == 0
    assert (
        client.get("/api/acts", params={"q": "відпустки"}).json()[0]["reg"]
        == "504/96-вр"
    )


def test_reject_broken_manifest(client, tmp_path):
    p = tmp_path / "wrong"
    shutil.copytree(ROOT / "seed", p)
    with zipfile.ZipFile(p / "info.zip", "w") as z:
        z.writestr("texts.json", "[]")
    with pytest.raises(ValueError):
        ingest(p)
    assert client.get("/api/status").json()["indexed"] == 6


def test_vote(client):
    v = client.get("/api/vote?key=vot-33425_skl9").json()
    assert len(v["rows"]) == 395 and v["totals"]["for"] == 257
    doc = gzip.decompress((ROOT / "seed/33425.html.gz").read_bytes()).decode()
    with pytest.raises(ValueError):
        parliament.ballot(
            doc.replace('class="for-sum">257', 'class="for-sum">258'), v["key"]
        )
    with pytest.raises(ValueError):
        parliament.ballot(doc, "vot-22_skl9")


def test_initiator(client):
    b = client.get("/api/records?q=16357").json()[0]["data"]
    assert "Мазурашу" in str(b["fields"]) and b["timeline"] and b["files"]
    assert not b["signature_events"]


def test_review_pipeline(client):
    ingest(ROOT / "seed")
    q = "стаття 57 Конституції"
    r = ask(client, q)["evidence"][0]
    body = {k: r[k] for k in ("reg", "seq", "sha")}
    body["note"] = "Текст тестового пояснення"
    issue = client.post("/api/correction", json=body).json()
    assert client.get("/api/staff").status_code == 403
    assert client.post("/api/staff/draft", json=body, headers=REVIEW).status_code == 403
    draft = client.post("/api/staff/draft", json=body, headers=EDITOR).json()

    def decide(action, k=draft, headers=REVIEW):
        return client.post(
            "/api/staff/decision",
            headers=headers,
            json={**body, **k, "action": action, "reason": "тестування"},
        )

    legacy = client.post("/api/staff/draft", json=body, headers=EDITOR).json()
    with connect() as db:
        db.execute("update approvals set editor='editor' where id=%s", (legacy["id"],))
    assert decide("publish", k=legacy).status_code == 404
    assert decide("publish", headers=EDITOR).status_code == 403
    assert decide("publish").status_code == 200
    assert ask(client, q)["mode"] == "reviewed"
    assert decide("hold").status_code == 200
    assert ask(client, q)["mode"] == "insufficient"
    assert client.get("/api/document", params={"reg": r["reg"]}).status_code == 409
    assert decide("release").status_code == 200
    assert decide("withdraw").status_code == 200
    assert decide("resolve", issue).status_code == 200
    assert client.get("/api/staff", headers=REVIEW).json()["corrections"] == []


def test_catalogue(client):
    with connect() as db:
        worker.catalog_page(
            db,
            '<h1>Всі документи <b>[1]</b></h1><li><a href="/go/123-20">Назва</a></li>',
            1,
        )
        assert read(db, "catalogue")["next"] == 1
        assert db.execute("select count(*) n from queue").fetchone()["n"] == 1
    assert not any(
        reg_ok(r) for r in ["../passwd", "https://invalid", "a?b", "a#b", "x%2f"]
    )


def test_api_versions(client, monkeypatch):
    reg = "123-20"

    def fake(url):
        if url.endswith(".json"):
            return json.dumps(dict(nreg=reg, nazva="Зразок", datred=20250101, status=5))
        return ("Стаття 1. " + ("умова " * 30)).encode()

    monkeypatch.setattr(worker, "request", fake)
    with connect() as db:
        worker.enqueue(db, [reg], 1)
    worker.fetch_one()
    before = client.get("/api/document", params={"reg": reg}).json()["edition"]["sha"]
    with connect() as db:
        staging(db)
        apply(
            db,
            json.loads(fake("card.json")),
            20260101,
            ("Стаття 1. " + ("зміна " * 30)).encode(),
            origin="api",
        )
        flush(db)
    after = client.get("/api/document", params={"reg": reg}).json()["edition"]["sha"]
    assert client.get(
        "/api/diff", params=dict(reg=reg, before=before, after=after)
    ).json()["diff"]
    assert (
        client.get("/api/changes", params={"ref": reg}).json()[0]["kind"] == "edition"
    )


@pytest.mark.parametrize("bad", [False, True])
def test_model_contract(client, monkeypatch, bad):
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:11434")
    quote = "Кожному гарантується право знати свої права і обов'язки."

    class Fake:
        def raise_for_status(self):
            return self

        def json(self):
            return {
                "message": {
                    "content": json.dumps(dict(summary=quote + (" 988" if bad else "")))
                }
            }

    monkeypatch.setattr(adviser.httpx, "post", lambda *a, **kw: Fake())
    assert bool(adviser.model("Що сказано?", [dict(content=quote)])) is (not bad)


def test_prioritize_only_listed_documents(client):
    with connect() as db:
        db.execute(
            "insert into catalogue(reg,title) values('9988-20','Тестовий запит')"
        )
    assert client.post("/api/prioritize?reg=bad").status_code == 404
    assert client.post("/api/prioritize?reg=9988-20").json()["state"] == "queued"
    assert (
        client.get("/api/catalogue", params={"q": "тестовий запит"}).json()[0][
            "priority"
        ]
        == 3
    )
    assert client.post("/api/prioritize?reg=9988-20").json()["state"] == "queued"
    with connect() as db:
        assert (
            db.execute("select count(*) n from queue where reg='9988-20'").fetchone()[
                "n"
            ]
            == 1
        )


def test_recent_uses_case_insensitive_official_ids(client, monkeypatch):
    monkeypatch.setattr(
        worker, "request", lambda path: "398/22-РГ\n448/96-ВР\n448/96-вр\n".encode()
    )
    worker.recent()
    with connect() as db:
        assert read(db, "recent") == dict(entries=3, unique=2)
        assert (
            db.execute("select priority from queue where reg='448/96-вр'").fetchone()[
                "priority"
            ]
            == 2
        )


def test_signature_source_line(client):
    d = client.get("/api/document", params={"reg": "504/96-вр"}).json()
    assert len(d["signatures"]) == 1 and "Л.КУЧМА" in d["signatures"][0]
    assert (
        client.get("/api/document", params={"reg": "254к/96-вр"}).json()["signatures"]
        == []
    )


def test_reissue_same_text_new_edition(client):
    reg = "555-91"
    card = dict(nreg=reg, nazva="Зразок дати", status=5)
    raw = ("Стаття 1. " + ("приклад " * 20)).encode()
    for day, changed in [(20200101, True), (20210101, True), (20210101, False)]:
        with connect() as db:
            staging(db)
            assert apply(db, card, day, raw, origin="api") == changed
            flush(db)
    d = client.get("/api/document", params={"reg": reg}).json()
    assert len(d["versions"]) == 2 and d["edition"]["edition"] == "20210101"


def test_archived_roll_call_discovery(client):
    assert client.get("/api/status").json()["pending_votes"] == 50
    with pytest.raises(ValueError):
        worker.schedule_votes(["https://invalid.invalid/"])


def test_model_input_boundary():
    one = "Перший завершений фрагмент містить пояснення, умови та обмеження."
    assert adviser.excerpt(one + " " + ("слово " * 300)) == one
    assert adviser.excerpt("незавершений " * 300) == ""


def test_no_overbroad_summary(client):
    q = "Стаття 57 Конституції"
    source = adviser.retrieve(q)[0]["content"]
    incomplete = (
        "Закони та нормативно-правові акти, що не доведені населенню, є нечинними."
    )
    assert not adviser.preserves_limits(source, incomplete)
    assert adviser.preserves_limits(source, source)
    assert not adviser.preserves_limits(
        "Виплата не менш як 24 одиниці", "Виплата 24 одиниці"
    )
    assert not adviser.preserves_limits(
        "Дозволено за винятком обмежених випадків", "Дозволено"
    )
