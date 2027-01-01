"""Print a redacted status suitable for a local alert agent, fail on stale ingestion."""

from datetime import datetime, timezone
from urllib.request import build_opener, ProxyHandler
import json, os, sys


def main():
    opener = build_opener(ProxyHandler({}))
    base = "http://127.0.0.1:" + str(int(os.getenv("OLU_PORT", "8000")))

    def get(path):
        with opener.open(base + path, timeout=12) as r:
            return json.load(r)

    h = get("/health")
    failures = [k for k in ("database", "worker", "indexed", "ready") if not h.get(k)]
    if os.getenv("OLU_OFFLINE") != "1":
        jobs = get("/api/status")["jobs"]
        now = datetime.now(timezone.utc)
        for key, seconds in [
            ("task_bulk", 172800),
            ("task_vote_list", 10800),
            ("task_refresh_bills", 172800),
        ]:
            job = jobs.get(key, {})
            stamp = job.get("last_ok")
            if (
                not stamp
                or job.get("error")
                or (now - datetime.fromisoformat(stamp)).total_seconds() > seconds
            ):
                failures.append(key)
    print(json.dumps({"ok": not failures, "attention": failures}))
    return bool(failures)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(json.dumps({"ok": False, "error": type(exc).__name__}))
        sys.exit(2)
