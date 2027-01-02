"""Atomic publication of official, bounded Rada datasets. Raw receipts stay private."""

import csv, gzip, hashlib, io, json, re, zipfile
from datetime import datetime
from .bundles import primary_corpus, snapshot_bytes
from .db import ROOT, connect, J, event, record, read
from .parliament import bill, ballot, save_vote
from .indexer import apply, staging, flush
from pilot.sources import report

BASE = ROOT / "seed/reference"
CONFIG = json.loads((BASE / "manifest.json").read_text())
SOURCES = json.loads((ROOT / "seed/sources.json").read_text())
GROUPS = {
    "floor": (
        "plenary_vote_results",
        "plenary_agenda",
        "plenary_event_question",
        "plenary_deputies",
        "plenary_fractions",
        "members",
    ),
    "bills": ("bills", "S09", "S17", "actmap"),
    "dates": ("S07", "S08"),
}
KEYS = ["absent", "for", "against", "abstain", "novote"]
CASES = {
    "8313": ("S11", "3494-20", "S14"),
    "14000": ("S31", "4695-20", "S35"),
    "14208": ("S32", "4696-20", "S34"),
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def archived(k):
    b = gzip.decompress(snapshot_bytes(BASE / (k + ".gz")))
    if sha(b) != CONFIG[k]["sha256"]:
        raise ValueError("snapshot checksum " + k)
    return b


def capture(db, k, b, origin):
    url = CONFIG[k]["url"]
    i = db.execute(
        """insert into receipts(source,url,digest,origin,data) values(%s,%s,%s,%s,%s)
          on conflict(source,digest) do update set digest=excluded.digest returning id""",
        (k, url, sha(b), origin, gzip.compress(b, compresslevel=2, mtime=0)),
    ).fetchone()["id"]
    db.execute(
        """insert into source_state(source,receipt,checked,status) values(%s,%s,now(),%s)
       on conflict(source) do update set receipt=excluded.receipt,checked=now(),status=excluded.status,problem=null""",
        (k, i, origin),
    )
    return i


def unpack(b, name, limit=210_000_000):
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        if z.namelist() != [name] or z.getinfo(name).file_size > limit:
            raise ValueError("archive mismatch " + name)
        return z.read(name)


def csvrows(b, name=None, sep=",", enc="utf-8-sig"):
    if name:
        b = unpack(b, name)
    return csv.DictReader(
        io.TextIOWrapper(io.BytesIO(b), encoding=enc, newline=""),
        delimiter=sep,
        quoting=csv.QUOTE_NONE if enc == "cp1251" else csv.QUOTE_MINIMAL,
    )


def replace(db, table, rows):
    # All callers use fixed internal table names. DELETE is MVCC-safe for old readers.
    old = db.execute("select count(*) n from " + table).fetchone()["n"]
    db.execute("delete from " + table)
    n = 0
    with db.cursor().copy("COPY " + table + " FROM STDIN") as cp:
        for row in rows:
            cp.write_row(row)
            n += 1
    if n == 0 or n < old * 0.95:
        raise ValueError("inventory drop " + table)
    return n


def validated_row(r, ids, factions):
    parts = r["results"].split("|")
    got = [0] * 5
    seen = set()
    for part in parts:
        m, g, c = part.split(":")
        if (
            m not in ids
            or g not in factions
            or m in seen
            or c not in ("0", "1", "2", "3", "4")
        ):
            raise ValueError("roster mismatch")
        got[int(c)] += 1
        seen.add(m)
    expected = [
        int(r[k]) for k in ("absent", "for", "against", "abstain", "not_voting")
    ]
    if (
        got != expected
        or sum(got) != int(r["total"])
        or sum(got[1:]) != int(r["presence"])
        or r["voting_result"] not in ("0", "1")
    ):
        raise ValueError("tally mismatch")
    return got


def floor(db, b, refs):
    ids = {r["id_mp"]: r["name"] for r in csvrows(b["plenary_deputies"])}
    groups = {r["id_fraction"]: r["name"] for r in csvrows(b["plenary_fractions"])}
    replace(db, "deputies", ids.items())
    replace(db, "fractions", groups.items())
    links = {}
    blocked = set()
    for m in csvrows(b["members"]):
        if m["convocation"] != "9":
            raise ValueError("wrong term")
        for mid in m["rada_id"].split("|"):
            if not mid or mid in blocked:
                continue
            val = (
                mid,
                m["nreg"],
                m["id"],
                m["full_name"],
                m["party_text"],
                m["date_begin"],
                m["date_end"],
            )
            if mid in links and links[mid][1:3] != val[1:3]:
                del links[mid]
                blocked.add(mid)
                continue
            links[mid] = val
    replace(db, "mandates", links.values())
    agenda = {}
    for r in csvrows(b["plenary_agenda"], "plenary_agenda-skl9.csv"):
        key = (r["date_agenda"], r["id_question"])
        num = r["number_question"]
        if key in agenda and num != agenda[key]:
            num = None
        agenda[key] = num

    def motions():
        for r in csvrows(
            b["plenary_event_question"], "plenary_event_question-skl9.csv"
        ):
            if not r["id_event"]:
                continue
            n = agenda.get((r["date_agenda"], r["id_question"]))
            yield (
                r["id_event"],
                n if n and n != "0" else None,
                r["name_event"],
                r["date_event"],
                refs["plenary_event_question"],
                r["id_question"],
                r["date_agenda"],
            )

    replace(db, "agenda_items", motions())
    db.execute("delete from withheld_counts")
    rejected = []
    issues = [("floor", "mp-" + i, "ambiguous mandate") for i in blocked]

    def votes():
        for r in csvrows(
            b["plenary_vote_results"], "plenary_vote_results-skl9.tsv", "\t"
        ):
            try:
                a, y, n, s, v = validated_row(r, ids, groups)
            except ValueError as exc:
                issues.append(("floor", r["id_event"], str(exc)))
                rejected.append(
                    (
                        int(r["id_event"]),
                        J(
                            {
                                k: r[k]
                                for k in (
                                    "date_agenda",
                                    "for",
                                    "against",
                                    "abstain",
                                    "not_voting",
                                    "absent",
                                    "total",
                                )
                            }
                        ),
                        refs["plenary_vote_results"],
                    )
                )
                continue
            if (r["date_agenda"], r["id_question"]) not in agenda:
                issues.append(("floor", r["id_event"], "no agenda match"))
            yield (
                r["id_event"],
                r["id_question"],
                r["date_agenda"],
                y,
                n,
                s,
                v,
                a,
                r["voting_result"] == "1",
                r["results"],
                refs["plenary_vote_results"],
            )

    count = replace(db, "floor_votes", votes())
    if db.execute(
        "select 1 from floor_votes f left join agenda_items a on a.event=f.event and a.question=f.question and a.sitting=f.voted where a.event is null limit 1"
    ).fetchone():
        raise ValueError("event identity")
    db.execute("delete from archive_issues where section='floor'")
    for row in rejected:
        db.execute("insert into withheld_counts values(%s,%s,%s)", row)
    for row in issues:
        db.execute("insert into archive_issues values(%s,%s,%s)", row)
    return {
        "events": count,
        "issues": len(issues),
        "elected_members": len(set(x[1] for x in links.values())),
    }


def bill_rows(raw, ref):
    # Source JSON contains literal line breaks in titles. Preserve them on re-encoding.
    src = json.loads(unpack(raw, "billinfo-skl9.json"), strict=False)
    for x in src:
        i = x["id"]
        if (
            not isinstance(i, int)
            or x["registrationConvocation"] != "IX скликання"
            or x["url"].lower() != f"https://itd.rada.gov.ua/billinfo/bills/card/{i}"
        ):
            raise ValueError("bill identity " + str(i))
        yield (
            i,
            x["registrationNumber"],
            x["registrationDate"][:10],
            x["name"],
            (x["currentPhase"] or {}).get("status"),
            J(x),
            ref,
        )


def bills(db, b, refs, silent=False):
    db.execute(
        "create temp table incoming(like bill_index including indexes) on commit drop"
    )
    n = replace(db, "incoming", bill_rows(b["bills"], refs["bills"]))
    old = db.execute("select count(*) n from bill_index").fetchone()["n"]
    if old and n < old * 0.95:
        raise ValueError("bill count drop")
    if old and not silent:
        db.execute("""insert into changes(kind,ref,detail)
          select case when o.id is null then 'registration' else 'bill_revision' end,'bill:'||i.number,
          jsonb_build_object('number',i.number,'title',i.title,'stage',i.stage,'receipt',i.receipt)
          from incoming i left join bill_index o using(id) where o.id is null or i.body<>o.body""")
    db.execute("delete from bill_index")
    db.execute("insert into bill_index select * from incoming")
    ns = replace(
        db,
        "sponsors",
        (
            (
                x["bill_id"],
                x["person_id"],
                x["person"],
                x["organization"],
                x["convocation"],
                refs["S09"],
            )
            for x in csvrows(b["S09"])
        ),
    )
    nf = replace(
        db,
        "mandategroups",
        (
            (
                x["full_name"],
                x["fra_name"],
                x["date_in"],
                x["date_out"] or None,
                refs["S17"],
            )
            for x in csvrows(b["S17"])
            if x["convocation"] == "9"
        ),
    )
    replace(
        db,
        "old_act_ids",
        (
            (
                r["bill_id"],
                r["act_number"].translate(str.maketrans("ІХ", "IX")),
                r["act_date"] or None,
                refs["actmap"],
            )
            for r in csvrows(b["actmap"])
        ),
    )
    db.execute("delete from member_initiatives")
    db.execute("""insert into member_initiatives
        select (p->'person'->>'id')::int,b.id,z.i from bill_index b
        cross join lateral jsonb_array_elements(case when jsonb_typeof(body->'initiators')='array' then body->'initiators' else '[]'::jsonb end) with ordinality z(x,i)
        cross join lateral (select coalesce(nullif(x->'mp','null'),nullif(x->'inner','null'),nullif(x->'outter','null')) p) v
        where (p->'person'->>'id') ~ '^[0-9]+$'""")
    return {"cards": n, "initiatives": ns, "group_intervals": nf}


def dates(db, b, refs):
    def items():
        for r in csvrows(b["S07"], "doc-update.txt", "\t", "cp1251"):
            yield r["nreg"].lower(), "edition", r["modified"], r["ed"], "", refs["S07"]
        for r in csvrows(b["S08"], "public.txt", "\t", "cp1251"):
            yield (
                r["nreg"].lower(),
                "publication",
                r["pubdat"],
                r["vydid"],
                r["n_pub"],
                refs["S08"],
            )

    return {"citations": replace(db, "citations", items())}


def publish(db, group, blobs, origin):
    db.execute("select pg_advisory_xact_lock(40981)")
    if set(blobs) != set(GROUPS[group]):
        raise ValueError("incomplete batch")
    if origin == "replay":
        refs = {
            k: db.execute(
                "select id from receipts where source=%s and digest=%s", (k, sha(b))
            ).fetchone()["id"]
            for k, b in blobs.items()
        }
    else:
        refs = {k: capture(db, k, raw, origin) for k, raw in blobs.items()}
    old = db.execute(
        "select manifest from batch_state where bundle=%s", (group,)
    ).fetchone()
    if (
        old
        and old["manifest"]["receipts"] == refs
        and old["manifest"].get("parser") == 3
    ):
        return old["manifest"]
    previous_vote = None
    if group == "floor" and old and origin != "replay":
        from . import revisions

        previous_vote = old["manifest"]["receipts"]["plenary_vote_results"]
        revisions.remember(db)
    stats = (
        bills(db, blobs, refs, silent=origin == "replay")
        if group == "bills"
        else {"floor": floor, "dates": dates}[group](db, blobs, refs)
    )
    if previous_vote is not None:
        revisions.compare(db, previous_vote, refs["plenary_vote_results"])
    manifest = {"parser": 3, "receipts": refs, "stats": stats}
    db.execute(
        """insert into batch_state values(%s,%s,now()) on conflict(bundle) do update
        set manifest=excluded.manifest,published=now()""",
        (group, J(manifest)),
    )
    if origin == "replay":
        record(
            db, "replay_" + group, {"previous": old["manifest"], "current": manifest}
        )
    else:
        event(db, "release", group, **manifest)
    return manifest


def kind(title):
    t = title.lower()
    m = re.search(r"поправк[уиа]\s*№\s*(\d+)", t)
    if m:
        return ("confirmation" if "підтвердж" in t else "amendment"), int(m[1])
    if "скороченою" in t or "до порядку денного" in t:
        return "procedure", None
    if "в цілому" in t or "у цілому" in t:
        return "whole", None
    if "читанні" in t:
        return "reading", None
    return "other", None


def cases(db):
    from .indexer import decode

    db.execute("select pg_advisory_xact_lock(40981)")
    if read(db, "case_archive").get("version") == 2:
        return
    refs = {}
    for k in CONFIG:
        if k not in ("S02", "S03", "S15", "S16") and not any(
            k in x for x in GROUPS.values()
        ):
            refs[k] = capture(db, k, archived(k), "snapshot")
    for k, year in [("S26", 2025), ("S27", 2026)]:
        facts = report(decode(archived(k)), year, CONFIG[k]["url"])
        old = db.execute(
            "select data->'M4' data from snapshots order by captured limit 1"
        ).fetchone()
        if old:
            line = next(x for x in old["data"] if x["year"] == year)
            if any(line[f] != facts[f] for f in ("plan", "cash", "mp_reimbursement")):
                raise ValueError("budget reconciliation")
    staging(db)
    for num, (card, reg, seq) in CASES.items():
        meta = json.loads(archived("C" + reg))
        proj = next(
            p for p in meta["projs"] if str(p["proj_num"]) == num and p["nreg"] == reg
        )
        item = dict(
            number=num,
            title=proj["proj_nam"],
            registered=datetime.strptime(proj["proj_dat"], "%d.%m.%Y")
            .date()
            .isoformat(),
            url=CONFIG[card]["url"],
        )
        parsed = bill(decode(archived(card)), item)
        if not db.execute("select 1 from acts where reg=%s", (reg,)).fetchone():
            apply(
                db,
                meta,
                meta["datred"],
                archived("T" + reg),
                origin="seed" if reg == "4695-20" else "snapshot",
            )
        db.execute(
            """insert into bill_cases values(%s,%s,%s,%s,%s,%s) on conflict(number) do update set card=excluded.card,receipt=excluded.receipt,act=excluded.act""",
            (num, reg, proj["proj_id"], J({**item, **parsed}), J(meta), refs[card]),
        )
        motions = list(
            dict.fromkeys(re.findall(r"vot-(\d+)_skl9", decode(archived(seq))))
        )
        if not motions:
            raise ValueError("missing voting sequence")
        for mid in motions:
            key = "vot-" + mid + "_skl9"
            if mid == "33425":
                raw = gzip.decompress((ROOT / "seed/33425.html.gz").read_bytes())
            else:
                raw = archived({"25565": "S12", "33428": "S33"}.get(mid, "V" + mid))
            v = ballot(decode(raw), key)
            if not re.search("№\\s*" + num + r"\b", v["question"]):
                raise ValueError("vote number")
            source = db.execute(
                "select * from floor_votes where event=%s", (int(mid),)
            ).fetchone()
            if source and any(
                source[f] != v["totals"].get(c, 0)
                for f, c in zip(["absent", "yes", "against", "abstain", "novote"], KEYS)
            ):
                raise ValueError("independent source totals differ")
            if not db.execute("select 1 from votes where key=%s", (key,)).fetchone():
                save_vote(db, v)
            scope, no = kind(v["question"])
            db.execute(
                "insert into motion_links values(%s,%s,%s,%s) on conflict do nothing",
                (num, key, scope, no),
            )
    flush(db)
    for file in BASE.glob("*.json"):
        if not file.stem.isdigit():
            continue
        parsed = json.loads(file.read_text())
        if parsed["sha256"] != CONFIG["F" + file.stem]["sha256"]:
            raise ValueError("table digest")
        for r in parsed["rows"]:
            db.execute(
                "insert into amendments values(%s,%s,%s,%s,%s,%s,%s) on conflict do nothing",
                (
                    parsed["number"],
                    file.stem,
                    r["amendment"],
                    r["page"],
                    r["proposal"],
                    r["recommendation"],
                    refs["F" + file.stem],
                ),
            )
    record(db, "case_archive", {"version": 2, "receipts": refs})


def install():
    for g, ids in GROUPS.items():
        with connect() as db:
            prev = db.execute(
                "select manifest from batch_state where bundle=%s", (g,)
            ).fetchone()
            if not prev:
                print("Importing parliamentary bundle", g, flush=True)
                publish(db, g, {k: archived(k) for k in ids}, "snapshot")
            elif prev["manifest"].get("parser") != 3:
                refs = prev["manifest"]["receipts"]
                blobs = {
                    k: gzip.decompress(
                        db.execute(
                            "select data from receipts where id=%s and source=%s",
                            (refs[k], k),
                        ).fetchone()["data"]
                    )
                    for k in ids
                }
                publish(db, g, blobs, "replay")
    with connect() as db:
        cases(db)
    from .context_sources import preload

    preload()


def refresh(group):
    from .worker import request

    blobs = {}
    for k in GROUPS[group]:
        url = CONFIG[k]["url"]
        prefix = "https://data.rada.gov.ua/"
        if not url.startswith(prefix):
            raise ValueError("unapproved host")
        try:
            blobs[k] = request(url[len(prefix) :])
        except Exception as e:
            with connect() as db:
                db.execute(
                    "update source_state set checked=now(),status='degraded',problem=%s where source=%s",
                    (type(e).__name__, k),
                )
            raise
    with connect() as db:
        publish(db, group, blobs, "online")


def refresh_floor():
    refresh("floor")


def refresh_bills():
    refresh("bills")


def refresh_dates():
    refresh("dates")


if __name__ == "__main__":
    from .worker import bootstrap

    bootstrap()
    install()


def install_corpus():
    from .indexer import ingest

    with connect() as db:
        if read(db, "shipped_corpus") or read(db, "bulk"):
            return
    with primary_corpus() as path:
        result = ingest(path, packaged=True)
    with connect() as db:
        record(db, "shipped_corpus", result)
