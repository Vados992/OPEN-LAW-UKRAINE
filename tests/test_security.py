"""Synthetic fixtures only. No external traffic or real accounts."""

import secrets
import time
from uuid import uuid4

import pyotp
import pytest
from test_app import EDITOR, REVIEW, client  # noqa: F401

from legal import adviser, staff
from legal.db import connect
from legal.perimeter import Budget


def test_individual_mfa_logout_disable(client, monkeypatch):
    from types import SimpleNamespace

    now = int(time.time()) // 30 * 30 + 1
    monkeypatch.setattr(staff, "time", SimpleNamespace(time=lambda: now))
    name = "staff-" + uuid4().hex
    pwd = secrets.token_urlsafe(24)
    factor = pyotp.random_base32()
    staff.provision(name, "editor", pwd, factor)
    api = "/api/staff/session"
    data = dict(login=name, password=pwd, code=pyotp.TOTP(factor).at(now - 30))
    bad = client.post(api, json={**data, "code": "invalid"})
    assert bad.status_code == 422 and pwd not in bad.text
    result = client.post(api, json=data)
    assert result.status_code == 200
    assert client.post(api, json=data).status_code == 403
    h = {"Authorization": "Bearer " + result.json()["access_token"]}
    assert client.get("/api/staff", headers=h).is_success
    assert client.delete(api, headers=h).is_success
    assert client.get("/api/staff", headers=h).status_code == 403
    staff.revoke(name)
    assert client.post(api, json=data).status_code == 403
    assert client.get("/api/staff", headers=REVIEW).is_success


def test_staff_expiry_and_personal_record(client):
    with connect() as db:
        rows = db.execute("select actor from audit where action='login'").fetchall()
        assert {"individual-editor", "individual-reviewer"} <= {
            x["actor"] for x in rows
        }
        db.execute(
            "update staff_sessions set expires=now()-interval '1 minute' where login='individual-editor'"
        )
    assert client.get("/api/staff", headers=EDITOR).status_code == 403


def test_private_session_rotation(client):
    b = client.get("/api/report").json()
    h = {"X-OLU-Case": "1"}
    path = "/v1/cases"
    data = dict(release=b["release"], kind=next(iter(b["M5"])))
    assert client.post(path, json=data).status_code == 403
    r = client.post(path, json=data, headers=h)
    assert r.status_code == 201
    assert all(
        v in r.headers["set-cookie"].lower()
        for v in ("secure", "httponly", "samesite=strict", "max-age=1800")
    )
    item = r.json()
    key = item["recovery"]
    url = path + "/" + item["id"]
    assert client.get(url, headers=h).is_success
    assert client.delete(path, headers=h).is_success
    assert client.get(url, headers=h).status_code == 404
    restored = client.post(url + "/recover", json=dict(key=key), headers=h)
    assert restored.json()["recovery"] != key
    assert (
        client.post(url + "/recover", json=dict(key=key), headers=h).status_code == 404
    )
    assert (
        client.delete(url, headers={**h, "Origin": "https://other.invalid"}).status_code
        == 403
    )
    with connect() as db:
        db.execute("update citizen_sessions set expires=now()-interval '1 second'")
    assert client.get(url, headers=h).status_code == 404


def test_attached_model_only_sees_extract(monkeypatch):
    monkeypatch.delenv("OLU_DB_ROLE", raising=False)
    monkeypatch.setenv("OLLAMA_URL", "https://external.invalid")
    assert adviser.model_url() is None
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:11434")
    sent = []

    def record(url, **kw):
        sent.append((url, kw))
        raise TimeoutError

    monkeypatch.setattr(adviser.httpx, "post", record)
    with pytest.raises(TimeoutError):
        adviser.model(
            "PRIVATE-MARKER",
            [{"content": "Кожному гарантується право знати свої права і обов'язки."}],
        )
    assert len(sent) == 1 and "PRIVATE-MARKER" not in repr(sent)
    assert not sent[0][1]["follow_redirects"] and not sent[0][1]["trust_env"]


def test_request_budget(client):
    b = Budget()
    assert [b.allow("sample", 2, i) for i in [1, 2, 3, 61]] == [True, True, False, True]
    assert client.post("/api/ask", json={"q": "x" * 33000}).status_code == 413
    assert client.get("/health", headers={"Host": "other.invalid"}).status_code == 400
