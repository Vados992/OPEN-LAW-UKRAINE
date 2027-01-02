"""Print a redacted status suitable for a local alert agent, fail on stale ingestion."""

import json
import os
import sys
from urllib.request import ProxyHandler, build_opener


def main():
    opener = build_opener(ProxyHandler({}))
    base = "http://127.0.0.1:" + str(int(os.getenv("OLU_PORT", "8000")))

    def get(path):
        with opener.open(base + path, timeout=12) as r:
            return json.load(r)

    h = get("/health")
    failures = [k for k in ("database", "worker", "indexed", "ready") if not h.get(k)]
    status = get("/v1/freshness")
    mode = "offline" if os.getenv("OLU_OFFLINE") == "1" else "online"
    if status["mode"] != mode:
        failures.append("ingestion_mode")
    if mode == "online":
        failures.extend(
            feed["id"] for feed in status["feeds"] if feed["state"] != "recent"
        )
    print(json.dumps({"ok": not failures, "attention": failures}))
    return bool(failures)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"ok": False, "error": type(exc).__name__}))
        sys.exit(2)
