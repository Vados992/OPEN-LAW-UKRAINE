"""Short browser sessions and rotating, user-held recovery codes."""

import secrets

from fastapi import HTTPException, Request, Response

from .staff import digest

COOKIE = "__Host-olu"
TTL = 1800


def session(db, req: Request, response: Response = None):
    if req.headers.get("x-olu-case") != "1":
        raise HTTPException(403, "Потрібен захищений запит")
    value = req.cookies.get(COOKIE, "")
    if (
        value
        and db.execute(
            "select 1 from citizen_sessions where digest=%s and expires>now()",
            (digest(value),),
        ).fetchone()
    ):
        return digest(value)
    if response is None:
        return None
    key = secrets.token_urlsafe(32)
    db.execute(
        "insert into citizen_sessions values(%s,now()+interval '30 minutes')",
        (digest(key),),
    )
    response.set_cookie(
        COOKIE,
        key,
        secure=True,
        httponly=True,
        samesite="strict",
        path="/",
        max_age=TTL,
    )
    return digest(key)


def check(row, sid):
    if not sid or not row or row["session_hash"] != sid:
        raise HTTPException(404, "Запис недоступний")
