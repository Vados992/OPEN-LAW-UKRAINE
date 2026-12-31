"""Versioned parliamentary source importer. No ZIP member is extracted onto the filesystem."""

from pathlib import Path
from datetime import datetime
import hashlib, re, json, zipfile, html
from urllib.parse import quote
from functools import lru_cache
import Stemmer
from .db import connect, init, STATE, J, event, record

STEM = Stemmer.Stemmer("ukrainian")
STOP = set(
    "і чи як для без й зі з та за до ні я ви на у в до які що яка яке мої мені мене це при по коли можна є про або маю може законом так від скільки чи їх вони якого право якому якщо разі щоб стаття згідно україни як це и я ли о по сколько мне как на что в украине".split()
)


def words(s):
    return [
        t
        for t in re.findall(r"[а-яїієґa-z0-9]+", s.casefold())
        if len(t) > 1 and t not in STOP
    ][:800]


@lru_cache(maxsize=130000)
def stem(t):
    return STEM.stemWord(t)


def lex(s):
    return [stem(x) for x in words(s)]


def source(reg, edition="", anchor=""):
    return (
        "https://zakon.rada.gov.ua/laws/show/"
        + quote(reg, safe="/")
        + ("/ed" + edition if edition else "")
        + ("#" + anchor if anchor else "#Text")
    )


def reg_ok(reg):
    return (
        bool(re.fullmatch(r"[а-яіїєґa-z0-9_-]+(?:/[а-яіїєґa-z0-9_-]+)*", reg))
        and len(reg) < 50
    )


def decode(raw):
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1251", errors="replace")


def tidy(txt):
    return " ".join(
        html.unescape(re.sub(r"<[^>]+>", "", txt)).replace("\x00", "").split()
    )


def paragraphs(raw):
    s = decode(raw)
    if not re.search(r'id\s*=\s*["\']?article', s, re.I):
        raise ValueError("unknown source markup")
    s = re.split(r'id\s*=\s*["\']?article[^>]*>', s, maxsplit=1, flags=re.I)[1]
    s = re.sub(r"<(style|script)\b.*?</\1>", "", s, flags=re.S | re.I)
    parts = re.split(r'<a\s+name=["\']?([no]\d+)["\']?[^>]*>', s)
    if len(parts) == 1:
        parts = ["", "", s]
    for i in range(1, len(parts), 2):
        t = tidy(re.sub(r"</?(?:br|p|td|tr)\b[^>]*>", " ", parts[i + 1], flags=re.I))
        if t:
            yield parts[i], t


def segments(lines):
    article = None
    start = ""
    chunk = ""
    for anchor, p in lines:
        m = re.match(r"Стаття\s+(\d+(?:[-–.]\d+)*)\b", p, re.I)
        if m or len(chunk) + len(p) > 1550:
            if chunk:
                yield article, start, chunk
            chunk = ""
        if m:
            article = m[1].replace("–", "-")
        if re.match(r"^Розділ\s+[IVX]+\b", p, re.I):
            article = None
        while len(p) > 2200:
            n = p.rfind(" ", 0, 2100)
            n = n if n > 1400 else 2100
            yield article, anchor, p[:n]
            p = p[n:].strip()
        if not chunk:
            start = anchor
        chunk = (chunk + "\n" + p).strip()
    if chunk:
        yield article, start, chunk


def apply(db, card, day, raw, origin="bulk", known=None):
    reg = card["nreg"]
    title = card["nazva"]
    day = str(day)
    if not reg_ok(reg) or not title:
        raise ValueError("invalid identifier")
    datetime.strptime(day, "%Y%m%d")
    sha = hashlib.sha256(raw).hexdigest()
    old = (
        (known or {}).get(reg)
        if known is not None
        else db.execute("select * from acts where reg=%s", (reg,)).fetchone()
    )
    if origin == "api" and old and old["origin"] == "bulk" and old["active"]:
        return False
    if (
        old
        and old["origin"] == origin
        and old["current_sha"] == sha
        and old["status"] == card.get("status")
        and old["active"]
        and old["edition"] == day
        and old["title"] == title
        and old["meta"] == card
    ):
        return False
    # Retain previously observed date metadata if identical bytes are reissued.
    existing = db.execute(
        "select edition from versions where reg=%s and sha=%s", (reg, sha)
    ).fetchone()
    if existing and existing["edition"] != day:
        sha = hashlib.sha256(day.encode("ascii") + b"\x00" + raw).hexdigest()
        if (
            old
            and old["current_sha"] == sha
            and old["active"]
            and old["meta"] == card
            and old["origin"] == origin
        ):
            return False
    url = source(reg, day)
    db.execute(
        """insert into acts(reg,title,number,source_id,status,origin,edition,current_sha,meta,searchable)
       values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict(reg) do update set
       title=excluded.title,number=excluded.number,source_id=excluded.source_id,status=excluded.status,
       origin=excluded.origin,edition=excluded.edition,current_sha=excluded.current_sha,
       meta=excluded.meta,active=true,searchable=excluded.searchable,checked=now()""",
        (
            reg,
            title,
            card.get("orgnum"),
            card.get("dokid"),
            card.get("status"),
            origin,
            day,
            sha,
            J(card),
            card.get("status") == 5,
        ),
    )
    created = db.execute(
        """insert into versions(reg,sha,edition,source,metadata) values(%s,%s,%s,%s,%s)
          on conflict do nothing returning sha""",
        (reg, sha, day, url, J(card)),
    ).fetchone()
    if created:
        if origin in ("bulk", "seed"):
            lines = paragraphs(raw)
        else:
            text = decode(raw)
            if len(text) < 80 or re.search(
                r"<html|<!doctype|Сервіс тимчасово недоступний", text, re.I
            ):
                raise ValueError("not plain legal text")
            lines = (("", s.strip()) for s in text.splitlines() if s.strip())
        rows = [
            (reg, sha, i, a, anchor, body, " ".join(lex(body)))
            for i, (a, anchor, body) in enumerate(segments(lines))
        ]
        if not rows:
            raise ValueError("empty document")
        with db.cursor().copy(
            "COPY stage(reg,sha,seq,article,anchor,content,terms) FROM STDIN"
        ) as cp:
            for row in rows:
                cp.write_row(row)
    if not old and origin != "seed":
        event(db, "new", reg, title=title, day=day, digest=sha)
    if old and old["current_sha"] != sha:
        event(
            db,
            "edition",
            reg,
            title=title,
            day=day,
            previous=old["current_sha"],
            digest=sha,
        )
    elif old and old["status"] != card.get("status"):
        event(
            db,
            "status",
            reg,
            title=title,
            previous=old["status"],
            status=card.get("status"),
        )
    return True


def staging(db):
    db.execute(
        """create temp table if not exists stage(reg text,sha text,seq int,article text,anchor text,content text,terms text) on commit drop"""
    )


def flush(db):
    db.execute(
        "insert into sections select reg,sha,seq,article,anchor,content,to_tsvector('simple',terms) from stage"
    )
    db.execute("truncate stage")


def meta(path, member):
    with zipfile.ZipFile(path) as z:
        if z.getinfo(member).file_size > 64 * 1024**2:
            raise ValueError("large metadata")
        return json.loads(z.read(member))


def ingest(path, seed=False, packaged=False):
    path = Path(path)
    cards = meta(path / "cards.zip", "cards.json")
    index = meta(path / "info.zip", "texts.json")
    byid = {r["dokid"]: r for r in cards}
    if (
        not cards
        or len(cards) != len(index)
        or len(byid) != len(cards)
        or len({i["nreg"] for i in index}) != len(index)
    ):
        raise ValueError("source manifests disagree")
    with connect() as db, zipfile.ZipFile(path / "laws.zip") as archive:
        db.execute("select pg_advisory_xact_lock(30553)")
        staging(db)
        known = {
            r["reg"]: r
            for r in db.execute("select * from acts where current_sha is not null")
        }
        if packaged and any(r["origin"] == "bulk" for r in known.values()):
            return {}
        if seed and known:
            return {}
        files = set(archive.namelist())
        if (
            len(files) != len(archive.namelist())
            or sum(x.file_size for x in archive.infolist()) > 1_500_000_000
        ):
            raise ValueError("archive limit")
        prev = sum(x["active"] and x["origin"] == "bulk" for x in known.values())
        if prev and len(index) < prev * 0.95:
            raise ValueError("inventory loss above 5%, review")
        processed = 0
        regs = []
        for i, row in enumerate(index):
            n = row["file"]
            card = byid[row["dokid"]]
            if (
                not re.fullmatch(r"d\d+\.htm", n)
                or n != f"d{row['dokid']}.htm"
                or row["nreg"] != card["nreg"]
                or archive.getinfo(n).file_size != row["size"]
                or row["size"] > 64 * 1024**2
            ):
                raise ValueError("file and passport mismatch")
            regs.append(row["nreg"])
            if packaged and known.get(row["nreg"], {}).get("origin") in (
                "api",
                "snapshot",
            ):
                continue
            processed += int(
                apply(
                    db,
                    card,
                    row["datred"],
                    archive.read(n),
                    origin="seed" if seed or packaged else "bulk",
                    known=known,
                )
            )
            if i % 150 == 149:
                flush(db)
                print("Validated", i + 1, flush=True)
        flush(db)
        db.execute(
            "update acts set active=false where origin in ('bulk','seed') and active and not(reg=any(%s))",
            (regs,),
        )
        info = dict(
            expected=len(cards),
            matched=len(regs),
            changed=processed,
            unmapped=sorted(files - set(r["file"] for r in index)),
            sha256={
                k: hashlib.sha256((path / k).read_bytes()).hexdigest()
                for k in ["info.zip", "cards.zip", "laws.zip"]
            },
        )
        record(db, "seed" if seed or packaged else "bulk", info)
        print(
            {k: v if k != "unmapped" else len(v) for k, v in info.items()}, flush=True
        )
        return info


if __name__ == "__main__":
    import sys

    init()
    ingest(sys.argv[1] if len(sys.argv) > 1 else STATE / "bulk")

# These are printed attribution lines. The service never infers an individual
# from an office-holder directory or labels a printed name a verified e-signature.
PRINTED_NAME = re.compile(
    r"^(?:В\.\s*о\.\s*)?(?:Президент України|Голова Верховної Ради України|Прем['’ʼ]єр-міністр України|Голова Верховної Ради Української РСР)\s+(?:[А-ЯІЇЄҐ]\.\s*){1,2}[А-ЯІЇЄҐ][А-ЯІЇЄҐа-яіїєґ’'ʼ-]{2,}(?=\s|$)"
)


def signature_lines(db, reg, sha):
    tail = db.execute(
        """select content from sections where reg=%s and sha=%s order by seq desc limit 10""",
        (reg, sha),
    ).fetchall()
    result = []
    for row in reversed(tail):
        for line in row["content"].splitlines():
            if PRINTED_NAME.match(line) and len(line) < 320:
                result.append(line)
    return result
