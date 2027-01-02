"""Read-only startup check against the local web service. Uses only public records."""

import json
import os
from urllib.request import build_opener, ProxyHandler, Request


def probe(get):
    state = get("/health")
    if not all(state.get(key) for key in ("database", "indexed", "worker", "ready")):
        raise RuntimeError(f"Service is not ready yet: {state}")
    report = get("/v1/coverage")
    summary = report["summary"]
    if not all(summary.get(k) for k in ("acts", "bills", "votes", "choices")):
        raise RuntimeError("One of the requested datasets is empty")
    sync = get("/v1/freshness")
    if len(sync["feeds"]) != 9 or sync["mode"] not in ("online", "offline"):
        raise RuntimeError("No current worker mode or incomplete source status")
    revisions = get("/v1/ballot-revisions?limit=1")
    if revisions["release"] != report["release"]:
        raise RuntimeError("Publication changed during preflight. Retry.")
    proposal = get("/v1/bills/8313/timeline")
    if not proposal.get("initiators") or not any(
        r["event"] == 25565 for r in proposal["votes"]
    ):
        raise RuntimeError("Bill and voting records are disconnected")
    vote = get("/v1/votes/25565/ballots?choice=for&limit=1")
    if (
        not vote["rows"]
        or vote["matched"] != vote["yes"]
        or vote["rows"][0]["choice"] != "for"
    ):
        raise RuntimeError("Voting filter disagrees with source counts")
    data = get("/v1/bills/14000/timeline")["budget"]
    if not data["M4"] or not data["M5"] or data["related"] != "14208":
        raise RuntimeError("Finance or civic modules are not available")
    if not get("/v1/acts/3494-20").get("sections"):
        raise RuntimeError("Act text unavailable")
    answer = get("/v1/questions", {"q": "Хто голосував за проєкт № 8313?"})
    if answer.get("mode") != "parliament":
        raise RuntimeError("Assistant cannot resolve bill questions")
    return {
        "ok": True,
        "release": report["release"],
        "summary": summary,
        "synchronization_mode": sync["mode"],
        "all_jobs_current": sync["synchronized"],
        "model": "not tested",
        "external_sources": "not tested",
    }


def main():
    base = "http://127.0.0.1:" + str(int(os.getenv("OLU_PORT", "8000")))
    opener = build_opener(ProxyHandler({}))

    def get(path, body=None):
        request = Request(
            base + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(request, timeout=30) as reply:
            return json.load(reply)

    print(json.dumps(probe(get), indent=2))


if __name__ == "__main__":
    main()
