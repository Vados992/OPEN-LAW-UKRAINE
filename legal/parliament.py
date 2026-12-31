"""Public parliament records. Voting affiliations belong to that vote only."""

import gzip, re, json, hashlib, subprocess, sys
from collections import Counter
from lxml import html
from pilot.sources import CHOICES, stage, download
from .db import ROOT, STATE, J, connect, record, event

MEETING = "https://meeting.rada.gov.ua/work/vote/"
MON = STATE / "monitor"


def clean(node):
    return " ".join(node.text_content().split())


def bill(doc, item):
    result = {"stage": stage(doc, item), "fields": {}, "timeline": [], "files": []}
    page = html.fromstring(doc)
    for node in page.xpath('//div[contains(@class,"font-weight-bold")]'):
        k = clean(node).rstrip(":")
        sibling = node.getnext()
        if sibling is not None and k.startswith(
            ("Ініціатор", "Суб", "Головний", "Інші комітети", "Сесія", "Рубрика")
        ):
            result["fields"][k] = clean(sibling)
    for a in page.xpath("//a[@href]"):
        if re.fullmatch(r"/billinfo/Bills/pubFile/\d+", a.get("href"), re.I):
            result["files"].append(
                dict(title=clean(a), url="https://itd.rada.gov.ua" + a.get("href"))
            )
    for row in page.xpath("//tr[td]"):
        if re.match(r"\d\d\.\d\d\.\d{4}", clean(row)):
            result["timeline"].append(clean(row))
    result["signature_events"] = [
        s for s in result["timeline"] if "підпис" in s.casefold()
    ]
    return result


def ballot(doc, key):
    if not re.fullmatch(r"vot-\d+_skl\d+", key):
        raise ValueError("vote key")
    page = html.fromstring(doc)
    if MEETING + key not in page.xpath('//link[@rel="canonical"]/@href'):
        raise ValueError("vote identity")
    question = clean(page.xpath("//h1")[0]).lstrip("💻 ")
    when = clean(page.xpath('//a[contains(@href,"/work/vote/pz-")]')[0])
    groups = {}
    rows = []
    seen = set()
    for node in page.xpath('//li[starts-with(@class,"faction fr")]'):
        groups[re.search(r"fr(\d+)", node.get("class"))[1]] = clean(
            node.xpath(".//h3")[0]
        )
    for g, choice, body in re.findall(
        r'class="mp-card fr(\d+) (\w+)"[^>]*>(.*?)</li>', doc, re.S
    ):
        pid = re.search(r'people\.rada\.gov\.ua/body/view/([^"]+)"', body)[1]
        name = clean(
            html.fragment_fromstring(
                re.search(r"</span>(.*?)</span>", body, re.S)[1].replace("<br>", " "),
                create_parent="div",
            )
        )
        if pid in seen or choice not in CHOICES or g not in groups or not name:
            raise ValueError("vote row")
        seen.add(pid)
        rows.append(dict(member=pid, name=name, group=g, choice=choice))
    if not rows or len(set(groups.values())) != len(groups):
        raise ValueError("vote groups")
    for g in [*groups, None]:
        tally = Counter(r["choice"] for r in rows if g is None or g == r["group"])
        for status in CHOICES:
            pattern = (
                f'class="fr{g}-result" data-name="{status}">'
                if g
                else f'class="{status}-sum">'
            )
            if re.findall(pattern + r"(\d+)</b>", doc) != [str(tally[status])]:
                raise ValueError("vote mismatch")
    return dict(
        key=key,
        question=question,
        when=when,
        groups=groups,
        rows=rows,
        totals=dict(tally),
        url=MEETING + key,
        fingerprint=hashlib.sha256(doc.encode()).hexdigest(),
    )


def save_vote(db, v):
    if db.execute(
        """insert into votes values(%s,%s,%s,%s,now()) on conflict(key) do update set
       question=excluded.question,detail=excluded.detail,updated=now() where votes.detail-'fingerprint'<>excluded.detail-'fingerprint' returning key""",
        (v["key"], v["question"], v["url"], J(v)),
    ).fetchone():
        event(db, "vote", v["key"], title=v["question"], when=v["when"])


def commit_report(db, data, offline=False):
    for row in data["M3"]:
        old = db.execute(
            "select data from proceedings where key=%s", (row["key"],)
        ).fetchone()
        item = {**(old["data"] if old else {}), **row}
        if offline and row["key"] == "bill-71865":
            item.update(bill((ROOT / "seed/71865.html").read_text(), row))
        if old and item == old["data"]:
            continue
        db.execute(
            """insert into proceedings(key,title,number,data) values(%s,%s,%s,%s)
          on conflict(key) do update set title=excluded.title,number=excluded.number,data=excluded.data,updated=now()""",
            (row["key"], row["title"], row.get("number"), J(item)),
        )
        event(
            db,
            "record",
            row["key"],
            title=row["title"],
            number=row.get("number"),
            stage=row.get("stage"),
        )
    db.execute(
        "insert into snapshots(key,data) values(%s,%s) on conflict do nothing",
        (data["release"], J(data)),
    )
    record(
        db,
        "monitor",
        dict(
            release=data["release"],
            checked=data["checked"],
            archived=offline,
            vote=data["vote_source"],
            window=data["window"],
        ),
    )


def archive(db):
    if db.execute("select 1 from snapshots limit 1").fetchone():
        return
    commit_report(
        db, json.loads((ROOT / "pilot/verification/report.json").read_text()), True
    )
    save_vote(
        db,
        ballot(
            gzip.decompress((ROOT / "seed/33425.html.gz").read_bytes()).decode(),
            "vot-33425_skl9",
        ),
    )


def monitor():
    subprocess.run(
        [sys.executable, str(ROOT / "pilot/runner.py"), "live", "--root", str(MON)],
        timeout=580,
        check=True,
    )
    with connect() as db:
        commit_report(db, json.loads((MON / "live/report.json").read_text()))


def enrich():
    with connect() as db:
        item = db.execute("""select data from proceedings where key like 'bill-%%'
           and coalesce((data->>'last_attempt')::timestamptz,'epoch') < now()-interval '24 hours'
           order by data->>'last_attempt' nulls first, data->>'registered' desc limit 1""").fetchone()
        if not item:
            return
        item = item["data"]
        db.execute(
            """update proceedings set data=data || jsonb_build_object('last_attempt',now()) where key=%s""",
            (item["key"],),
        )
    doc = download(item["url"])
    extra = bill(doc.decode("utf-8-sig") if isinstance(doc, bytes) else doc, item)
    with connect() as db:
        db.execute(
            "update proceedings set data=data || %s,updated=now() where key=%s",
            (J(extra), item["key"]),
        )
        if (
            item.get("stage") != extra["stage"]
            or item.get("timeline") != extra["timeline"]
        ):
            event(db, "stage", item["key"], title=item["title"], stage=extra["stage"])
