"""Run in the offline Compose pilot with a web or worker credential."""

import os

from legal.db import connect, web_connections


def main():
    role = os.environ["OLU_DB_ROLE"]
    assert role in ("olu_web", "olu_worker")
    with connect() as db:
        row = db.execute("""select current_user as login, rolsuper or rolcreatedb or rolcreaterole or rolbypassrls or rolreplication
          or has_schema_privilege('public','create') or has_database_privilege(current_database(),'create')
          or has_table_privilege('audit','update,delete,truncate')
          or has_table_privilege('staff_accounts','insert,delete')
          or exists(select from pg_class where relowner=pg_roles.oid and relnamespace='public'::regnamespace)
          as elevated from pg_roles where rolname=current_user""").fetchone()
        assert row["login"] == role and not row["elevated"]
        checks = {
            "olu_web": [
                ("ballot_revisions", "INSERT", False),
                ("ballot_revisions", "SELECT", True),
                ("sections", "UPDATE", False),
                ("audit", "INSERT", True),
                ("reviews", "INSERT", True),
            ],
            "olu_worker": [
                ("ballot_revisions", "INSERT", True),
                ("ballot_revisions", "DELETE", False),
                ("ballot_revisions", "UPDATE", False),
                ("sections", "INSERT", True),
                ("dossiers", "SELECT", False),
                ("staff_accounts", "SELECT", False),
                ("approvals", "UPDATE", False),
                ("audit", "SELECT", False),
            ],
        }
        for table, permission, expected in checks[role]:
            assert (
                db.execute(
                    "select has_table_privilege(%s,%s) allowed", (table, permission)
                ).fetchone()["allowed"]
                is expected
            )
    if role == "olu_web":
        # Verify that a session-level value cannot cross a checkout boundary.
        # With at most 12 backends, at least one must be reused.
        seen = set()
        with web_connections():
            for _ in range(24):
                with connect() as db:
                    row = db.execute("""select current_user as login, pg_backend_pid() as pid,
                       current_setting('olu.pool_probe', true) as probe""").fetchone()
                    assert row["login"] == role and not row["probe"]
                    if row["pid"] in seen:
                        break
                    seen.add(row["pid"])
                    db.execute("set olu.pool_probe = 'prior_checkout'")
            else:
                raise RuntimeError("No reused connection tested")
        print("Web session reset OK")
    print(role, "permissions OK")


if __name__ == "__main__":
    main()
