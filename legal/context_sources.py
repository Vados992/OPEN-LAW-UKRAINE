"""Fixed public context pages. Secondary material is never used as normative text."""

import time
from urllib.parse import urlparse
import httpx
from lxml import html
from .db import connect
from .register import SOURCES, capture, archived

MARKERS = {
    "S02": ("верховна рада україни", "101"),
    "S03": ("4015", "чинності"),
    "S15": ("відпусток", "правила"),
    "S16": ("відпуст", "504"),
}
DOMAIN = {
    "S02": "ccu.gov.ua",
    "S03": "www.rada.gov.ua",
    "S15": "dsp.gov.ua",
    "S16": "dp.dsp.gov.ua",
}


def parse(k, body):
    if not 2000 < len(body) < 4_000_000:
        raise ValueError("context size")
    root = html.fromstring(body.decode("utf-8-sig"))
    label = " ".join(" ".join(root.xpath("//h1//text()")).split())
    text = " ".join(root.text_content().casefold().split())
    if not label or not all(t in text for t in MARKERS[k]):
        raise ValueError("context page identity")
    return label[:350]


def index(db, k, body, origin):
    title = parse(k, body)
    ref = capture(db, k, body, origin)
    db.execute(
        "insert into context_index(receipt,title) values(%s,%s) on conflict do nothing",
        (ref, title),
    )


def preload():
    with connect() as db:
        for k in MARKERS:
            if not db.execute(
                "select 1 from source_state where source=%s", (k,)
            ).fetchone():
                index(db, k, archived(k), "snapshot")


def refresh_context():
    problems = []
    for k in MARKERS:
        url = SOURCES[k]["url"]
        if urlparse(url).scheme != "https" or urlparse(url).netloc != DOMAIN[k]:
            raise ValueError("source host")
        try:
            body = bytearray()
            with httpx.stream(
                "GET", url, timeout=25, headers={"User-Agent": "OpenData"}
            ) as r:
                r.raise_for_status()
                for chunk in r.iter_bytes(65536):
                    body.extend(chunk)
                    if len(body) >= 4_000_000:
                        raise ValueError("context too large")
            with connect() as db:
                index(db, k, bytes(body), "online")
        except Exception as exc:
            with connect() as db:
                db.execute(
                    "update source_state set checked=now(),status='degraded',problem=%s where source=%s",
                    (type(exc).__name__, k),
                )
            problems.append(k)
        time.sleep(3)
    if problems:
        # Keep each last valid receipt. Daily cadence prevents repeated requests after a block.
        return {"degraded_sources": problems}
    return {"degraded_sources": []}


def references(db, ids):
    return db.execute(
        """select s.source,s.receipt,s.status,c.title,r.url,r.digest
        from source_state s join context_index c using(receipt) join receipts r on r.id=s.receipt
        where s.source=any(%s) order by s.source""",
        (ids,),
    ).fetchall()
