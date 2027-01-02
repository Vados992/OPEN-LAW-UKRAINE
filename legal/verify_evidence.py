"""Read-only local audit of receipts and recorded roll-call position deltas."""

import csv
import gzip
import hashlib
import io
import json
import zipfile
from .db import connect


def validate_receipt(row):
    digest = hashlib.sha256()
    with gzip.GzipFile(fileobj=io.BytesIO(row["data"])) as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    if digest.hexdigest() != row["digest"]:
        raise ValueError(f"Receipt mismatch {row['id']}")


def source_rows(blob, wanted):
    out = {}
    keys = ("absent", "for", "against", "abstain", "novote")
    with zipfile.ZipFile(io.BytesIO(gzip.decompress(blob))) as z:
        with z.open("plenary_vote_results-skl9.tsv") as data:
            for row in csv.DictReader(
                io.TextIOWrapper(data, encoding="utf-8-sig"), delimiter="\t"
            ):
                event = int(row["id_event"])
                if event not in wanted:
                    continue
                if event in out:
                    raise ValueError("Duplicate event in receipt")
                out[event] = {}
                for entry in row["results"].split("|"):
                    member, group, position = entry.split(":")
                    if member in out[event] or position not in (
                        "0",
                        "1",
                        "2",
                        "3",
                        "4",
                    ):
                        raise ValueError("Invalid source position")
                    out[event][member] = dict(
                        choice=keys[int(position)], archive_group=group
                    )
    return out


def verify(db):
    n = 0
    with db.cursor(name="olu_receipt_audit") as cursor:
        cursor.itersize = 1
        cursor.execute("select id,data,digest from receipts order by id")
        for r in cursor:
            validate_receipt(r)
            n += 1
    if not n:
        raise ValueError("No receipts to verify")
    pairs = db.execute("""select distinct prior_receipt,next_receipt from ballot_revisions
                     where change='amended' order by 1,2""").fetchall()
    result = dict(
        receipts=n,
        comparisons=0,
        positions=0,
        choice_changes=0,
        group_code_changes=0,
        added_or_removed=0,
    )
    for pair in pairs:
        ids = (pair["prior_receipt"], pair["next_receipt"])
        rows = db.execute(
            """select event,detail from ballot_revisions where
            prior_receipt=%s and next_receipt=%s and change='amended'""",
            ids,
        ).fetchall()
        wanted = {r["event"] for r in rows}
        parsed = []
        for receipt in ids:
            raw = db.execute(
                "select data from receipts where source='plenary_vote_results' and id=%s",
                (receipt,),
            ).fetchone()
            if not raw:
                raise ValueError("Wrong receipt type")
            parsed.append(source_rows(raw["data"], wanted))
        for r in rows:
            a, b = (p[r["event"]] for p in parsed)
            delta = {
                m: (a.get(m), b.get(m)) for m in set(a) | set(b) if a.get(m) != b.get(m)
            }
            stored = r["detail"]["positions"]
            if (
                len(stored) != len(delta)
                or {d["archive_id"]: (d["before"], d["after"]) for d in stored} != delta
            ):
                raise ValueError(f"Roll-call mismatch {r['event']}")
            result["comparisons"] += 1
            result["positions"] += len(delta)
            for before, after in delta.values():
                if not before or not after:
                    result["added_or_removed"] += 1
                else:
                    result["choice_changes"] += int(before["choice"] != after["choice"])
                    result["group_code_changes"] += int(
                        before["archive_group"] != after["archive_group"]
                    )
    return result


def main():
    with connect() as db:
        db.execute("set transaction isolation level repeatable read, read only")
        print(json.dumps(verify(db), sort_keys=True))


if __name__ == "__main__":
    main()
