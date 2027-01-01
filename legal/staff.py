"""Individual staff credentials. Provisioning is available only to the migration operator."""

import argparse
import getpass
import hashlib
import re
import secrets
import threading
import time

import pyotp
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, SecretStr

from .db import audit, connect

router = APIRouter()
LOGIN = r"^[a-z][a-z0-9._-]{2,63}$"
slots = threading.BoundedSemaphore(2)


def verifier(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=192 * 1024 * 1024
    )


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def provision(login, duty, password, factor, reset=False):
    if (
        not re.fullmatch(LOGIN, login)
        or login in ("editor", "reviewer", "reader", "operator")
        or not 15 <= len(password) <= 256
    ):
        raise ValueError("Invalid individual ID or password length (15–256)")
    salt = secrets.token_bytes(32)
    with connect() as db:
        fields = (salt, verifier(password, salt), factor, login, duty)
        if reset:
            if not db.execute(
                """update staff_accounts set salt=%s,verifier=%s,factor=%s,
             enabled=true,last_step=-1,failures=0,locked_until=null where login=%s and duty=%s returning login""",
                fields,
            ).fetchone():
                raise ValueError("Account and duty must match")
            db.execute("delete from staff_sessions where login=%s", (login,))
        else:
            db.execute(
                "insert into staff_accounts(salt,verifier,factor,login,duty) values(%s,%s,%s,%s,%s)",
                fields,
            )
        audit(db, "operator", "reset" if reset else "enrol", login, duty=duty)


def revoke(login):
    with connect() as db:
        if not db.execute(
            "update staff_accounts set enabled=false where login=%s returning login",
            (login,),
        ).fetchone():
            raise ValueError("Unknown ID")
        db.execute("delete from staff_sessions where login=%s", (login,))
        audit(db, "operator", "disable", login)


class Credentials(BaseModel):
    login: str = Field(pattern=LOGIN)
    password: SecretStr = Field(min_length=15, max_length=256)
    code: str = Field(pattern=r"^[0-9]{6}$")


@router.post("/api/staff/session")
def login(p: Credentials):
    if not slots.acquire(False):
        raise HTTPException(429, "Спробуйте пізніше")
    try:
        with connect() as db:
            row = db.execute(
                """select *, coalesce(locked_until>now(),false) as locked
              from staff_accounts where login=%s for update""",
                (p.login,),
            ).fetchone()
            password = verifier(
                p.password.get_secret_value(), row["salt"] if row else bytes(32)
            )
            # A request can arrive across a 30-second boundary. Consume only
            # the matched counter, under the account lock, never a future code.
            step = int(time.time()) // 30
            counter = -1
            if row and row["enabled"] and not row["locked"]:
                otp = pyotp.TOTP(row["factor"])
                for candidate in (step, step - 1):
                    if candidate > row["last_step"] and otp.verify(
                        p.code, for_time=candidate * 30
                    ):
                        counter = candidate
                        break
            if (
                row
                and row["enabled"]
                and not row["locked"]
                and counter >= 0
                and secrets.compare_digest(password, row["verifier"])
            ):
                db.execute(
                    "update staff_accounts set last_step=%s,failures=0,locked_until=null where login=%s",
                    (counter, p.login),
                )
                key = secrets.token_urlsafe(32)
                db.execute(
                    "insert into staff_sessions values(%s,%s,now()+interval '15 minutes')",
                    (digest(key), p.login),
                )
                audit(db, p.login, "login", p.login, duty=row["duty"])
                return {
                    "access_token": key,
                    "token_type": "Bearer",
                    "expires_in": 900,
                    "role": row["duty"],
                }
            if row and row["enabled"] and not row["locked"]:
                db.execute(
                    """update staff_accounts set failures=(failures+1)%%5,
                 locked_until=case when failures>=4 then now()+interval '15 minutes' end where login=%s""",
                    (p.login,),
                )
                audit(db, "anonymous", "failed_login", p.login)
        raise HTTPException(403, "Вхід відхилено")
    finally:
        slots.release()


def auth(db, token, roles=("editor", "reviewer")):
    if token.startswith("Bearer "):
        row = db.execute(
            """select login,duty from staff_sessions join staff_accounts using(login)
             where digest=%s and expires>now() and enabled for share of staff_accounts""",
            (digest(token[7:]),),
        ).fetchone()
        if row and row["duty"] in roles:
            return row["login"]
    raise HTTPException(403, "Недостатньо прав")


@router.delete("/api/staff/session")
def logout(authorization: str = Header("")):
    with connect() as db:
        row = db.execute(
            "delete from staff_sessions where digest=%s returning login",
            (digest(authorization.removeprefix("Bearer ")),),
        ).fetchone()
        if row:
            audit(db, row["login"], "logout", row["login"])
    return {"ok": True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("add", "reset", "disable"))
    parser.add_argument("login")
    parser.add_argument("role", nargs="?", choices=("editor", "reviewer"))
    p = parser.parse_args()
    if p.action == "disable":
        revoke(p.login)
        return
    if not p.role:
        parser.error("Provide the individual role")
    password = getpass.getpass("New password (15–256 characters): ")
    if password != getpass.getpass("Repeat: "):
        raise SystemExit("Passwords differ")
    factor = pyotp.random_base32()
    print(
        "Private TOTP setup key, enter in authenticator (30 seconds, 6 digits):", factor
    )
    if not pyotp.TOTP(factor).verify(getpass.getpass("Confirm with current code: ")):
        raise SystemExit("Enrollment incomplete")
    provision(p.login, p.role, password, factor, p.action == "reset")


if __name__ == "__main__":
    main()
