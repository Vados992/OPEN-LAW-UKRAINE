"""Reproducible, one-event public export. No private records or free-form notes."""

import csv, io, json, zipfile, hashlib
from collections import Counter
from fastapi import APIRouter, Request
from fastapi.responses import Response
from .paths import ballots
from .register import KEYS

router = APIRouter()


def encode(obj):
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":")
    ).encode("utf-8")


def digest(b):
    return hashlib.sha256(b).hexdigest()


def packet(d, safe=False):
    files = {}
    counts = {}

    def table(name, columns, rows):
        buf = io.StringIO(newline="")
        out = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\n")
        out.writerow(columns.split())
        n = 0
        for row in rows:
            values = ["" if x is None else str(x) for x in row]
            if safe:
                values = [
                    "'" + x
                    if x.lstrip().startswith(("=", "+", "-", "@"))
                    or x.startswith(("\t", "\r", "\n"))
                    else x
                    for x in values
                ]
            out.writerow(values)
            n += 1
        counts[name] = n
        files[name] = buf.getvalue().encode("utf-8")

    vote = d["event"]
    items = sorted(d["rows"], key=lambda x: x["id"])
    assert len(items) == d["matched"]
    table(
        "events.csv",
        "vote_id term bill date time question source_ref evidence_id",
        [
            [
                vote,
                9,
                d["bill"],
                d["voted"],
                d["time_at"],
                d["title"],
                d["url"],
                d["receipt"],
            ]
        ],
    )
    table(
        "ballots.csv",
        "vote_id archive_id mandate_id name group_key archive_group group_basis choice evidence_id",
        (
            (
                vote,
                x["id"],
                x["code"],
                x["name"],
                x["group"],
                x["archive_group"],
                x["group_basis"],
                x["choice"],
                d["receipt"],
            )
            for x in items
        ),
    )
    table(
        "roles.csv",
        "subject_id role target_id at source_ref",
        (
            (x["id"], "voted_on", vote, d["voted"], d["receipt"])
            for x in items
            if x["choice"] in ("for", "against", "abstain")
        ),
    )
    total = [d[k] for k in ("absent", "yes", "against", "abstain", "novote")]
    if [Counter(x["choice"] for x in items)[k] for k in KEYS] != total:
        raise ValueError("export mismatch")
    rows = [[vote, "ALL", "published", *total]]
    for g, counts_map in sorted(d["by_group"].items()):
        rows.append([vote, g, "derived", *[counts_map[k] for k in KEYS]])
    table("source_totals.csv", "vote_id group_key basis " + " ".join(KEYS), rows)
    files["dictionary.json"] = encode(
        dict(
            encoding="UTF-8",
            delimiter=",",
            null="empty field",
            identifiers="strings",
            term=9,
            group_labels=d["groups"],
            choices=dict(
                zip(
                    KEYS,
                    ["absent", "yes", "no", "abstained", "present but did not vote"],
                )
            ),
            spreadsheet_safe=safe,
            transform="prefix apostrophe on formula-like fields"
            if safe
            else "none, import as text",
            roles="Recorded yes, no and abstention only. Subject is the archive ID.",
            evidence="Archive receipt via /v1/evidence/{id}. Group basis html_protocol uses the event URL when mandate and choice match. Derived groups may differ from the archive and are not certified.",
            corrections="Changes observed since the RC4 baseline, newest first. Archive IDs only. An empty stream cannot confirm absence of earlier corrections.",
        )
    )
    files["coverage.json"] = encode(
        dict(
            expected=sum(total),
            captured=len(items),
            excluded=0,
            member_matches=d["checked_rows"],
            html_rows=d["html_total"],
            group_discrepancies=d["faction_disagreements"],
            checks=d["reconciled"],
            scope="one event, all five positions",
        )
    )
    counts["corrections.ndjson"] = len(d["revisions"])
    files["corrections.ndjson"] = b"".join(encode(r) + b"\n" for r in d["revisions"])
    files["manifest.json"] = encode(
        dict(
            release=d["release"],
            event=vote,
            schema="olu.vote.v2",
            files={
                k: {"sha256": digest(v), "rows": counts.get(k)}
                for k, v in files.items()
            },
        )
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, value in sorted(files.items()):
            archive.writestr(
                zipfile.ZipInfo(name), value, compress_type=zipfile.ZIP_DEFLATED
            )
    return buf.getvalue()


@router.get("/v1/export/votes/{event}")
def export_vote(event: int, request: Request, safe: bool = False, release: str = ""):
    d = ballots(event, offset=0, limit=10000, release=release)
    body = packet(d, safe)
    tag = '"' + digest(body) + '"'
    headers = {
        "ETag": tag,
        "Content-Disposition": f'attachment; filename="vote-{event}.zip"',
    }
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=headers)
    return Response(body, headers=headers, media_type="application/zip")


@router.get("/v1/votes/{event}")
def vote(event: int, release: str = ""):
    d = ballots(event, offset=0, limit=1, release=release)
    d.pop("rows")
    d["population"] = {
        "listed": d["matched"],
        "excluding_absent": d["matched"] - d["absent"],
    }
    return d
