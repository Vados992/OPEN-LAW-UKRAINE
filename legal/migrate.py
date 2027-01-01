"""One-shot bootstrap for the dedicated Compose cluster. No web/worker DDL."""

from psycopg import sql

from .db import ROOT, connect, secret


def migrate():
    with connect() as db:
        db.execute("select pg_advisory_xact_lock(30452)")
        db.execute((ROOT / "legal/schema.sql").read_text())
        for role in ("olu_web", "olu_worker"):
            ident = sql.Identifier(role)
            if not db.execute(
                "select 1 from pg_roles where rolname=%s", (role,)
            ).fetchone():
                db.execute(sql.SQL("CREATE ROLE {}").format(ident))
            if db.execute(
                """select 1 from pg_auth_members m join pg_roles r on r.oid=m.member where r.rolname=%s""",
                (role,),
            ).fetchone():
                raise RuntimeError("Unexpected service role membership")
            # Psycopg/libpq creates the SCRAM verifier locally. No plaintext DDL password.
            pwd = secret(role)
            if len(pwd) < 32:
                raise RuntimeError("Service secret too short")
            verifier = db.pgconn.encrypt_password(
                pwd.encode(), role.encode(), b"scram-sha-256"
            ).decode()
            db.execute(
                sql.SQL(
                    "ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD {}"
                ).format(ident, sql.Literal(verifier))
            )
        db.execute((ROOT / "legal/grants.sql").read_text())
        for role in ("olu_web", "olu_worker"):
            if db.execute(
                """select has_schema_privilege(%s,'public','CREATE') or has_database_privilege(%s,current_database(),'CREATE') as owner""",
                (role, role),
            ).fetchone()["owner"]:
                raise RuntimeError("Excessive runtime privileges")


if __name__ == "__main__":
    migrate()
