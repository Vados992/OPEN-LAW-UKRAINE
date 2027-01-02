"""Bounded in-process smoke benchmark for an isolated, seeded PostgreSQL pilot."""

import asyncio
import json
import math
import os
from collections import Counter
from time import perf_counter

import httpx

from legal.main import app

CASES = (
    ("/v1/votes/25565/ballots?choice=for&limit=1", "rows"),
    ("/v1/freshness", "feeds"),
    ("/api/acts?q=Конституція", None),
)


async def sample(client, rate):
    start = perf_counter()
    pending = set()
    times = []
    codes = Counter()

    async def read(i):
        path, field = CASES[i % len(CASES)]
        t = perf_counter()
        try:
            r = await client.get(path)
            ok = r.status_code == 200 and (r.json().get(field) if field else r.json())
            codes["valid" if ok else str(r.status_code)] += 1
        except (ValueError, httpx.HTTPError):
            codes["error"] += 1
        times.append(1000 * (perf_counter() - t))

    for i in range(rate * 5):
        await asyncio.sleep(max(0, start + i / rate - perf_counter()))
        if len(pending) >= 12:
            codes["capacity_skip"] += 1
            continue
        task = asyncio.create_task(read(i))
        pending.add(task)
        task.add_done_callback(pending.discard)
    if pending:
        await asyncio.gather(*pending)
    elapsed = perf_counter() - start
    times.sort()
    return dict(
        target_rps=rate,
        seconds=round(elapsed, 3),
        outcomes=dict(codes),
        p95_ms=round(times[math.ceil(0.95 * len(times)) - 1], 1) if times else None,
    )


async def main():
    if os.getenv("OLU_OFFLINE") != "1" or os.getenv("OLU_DB_ROLE") != "olu_web":
        raise SystemExit("Require the offline test database and restricted web role")
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://127.0.0.1",
            trust_env=False,
        ) as client,
    ):
        samples = [await sample(client, rate) for rate in (30, 90)]
    print(
        json.dumps(
            {
                "scope": "ASGI and database, two five-second samples, no external server",
                "samples": samples,
            }
        )
    )
    if any(x["outcomes"].get("valid") != x["target_rps"] * 5 for x in samples):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
