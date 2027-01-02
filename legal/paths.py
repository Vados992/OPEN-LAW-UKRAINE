"""Public IX-convocation read model. Source namespaces are never joined by name alone."""

from datetime import date, datetime
from uuid import UUID
import re, json, hashlib, difflib
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from fastapi.encoders import jsonable_encoder
from .db import connect, read
from .register import KEYS, SOURCES, GROUPS, kind
from .indexer import source
from .revisions import history as revision_history
from .parliament import MEETING
from .context_sources import references

router = APIRouter()


def required(x):
    if not x:
        raise HTTPException(404, "Не знайдено у завантажених джерелах")
    return x


def version(db):
    return hashlib.sha256(
        json.dumps(
            db.execute(
                "select bundle,manifest,(select max(id) from ballot_revisions) as revision from batch_state order by bundle"
            ).fetchall(),
            sort_keys=True,
        ).encode()
    ).hexdigest()[:20]


@router.get("/v1/coverage")
def coverage(request: Request):
    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        batches = db.execute("select * from batch_state order by bundle").fetchall()
        states = {
            x["source"]: x
            for x in db.execute(
                "select s.*,r.digest,r.url from source_state s left join receipts r on r.id=s.receipt"
            )
        }
        registers = {}
        for k, r in SOURCES.items():
            status = "reference"
            if k in ("S13", "S18"):
                status = "discovery_only"
            maps = {
                "S10": "plenary_vote_results",
                "S28": "V33425",
                "S01": "254к/96-вр",
                "S04": "catalogue",
                "S05": "recent",
                "S06": "bulk",
                "S19": "bulk",
                "S29": "monitor",
                "S30": "monitor",
            }
            link = maps.get(k, k)
            state = states.get(link, {})
            if (
                k == "S01"
                and db.execute("select 1 from acts where reg=%s", (link,)).fetchone()
            ):
                status = "indexed"
            if (
                k == "S28"
                and db.execute(
                    "select 1 from votes where key='vot-33425_skl9'"
                ).fetchone()
            ):
                status = "snapshot"
            if k in ("S04", "S05", "S06", "S19", "S29", "S30"):
                run = read(db, "task_" + link)
                status = (
                    "degraded"
                    if run.get("error")
                    else ("online" if run.get("last_ok") else "pending")
                )
                if status == "pending" and link == "monitor" and read(db, "monitor"):
                    status = "snapshot"
            registers[k] = {
                **r,
                "status": state.get("status", status),
                "receipt": state.get("receipt"),
            }
        summary = db.execute("""select (select count(*) from bill_index) bills,(select count(*) from amendments) amendments,
            (select count(*) from acts where active) acts,(select count(*) from votes) html_votes,
            count(*) votes, sum(yes+against+abstain+novote+absent) choices,min(voted) first_day,max(voted) last_day
            from floor_votes""").fetchone()
        data = dict(
            release=version(db),
            batches=batches,
            summary=summary,
            registers=registers,
            receipts=states,
            issues=db.execute("select * from archive_issues order by ref").fetchall(),
            withheld=db.execute(
                "select * from withheld_counts order by event"
            ).fetchall(),
            tasks={g: read(db, "task_refresh_" + g) for g in GROUPS},
            scope="IX / partial archive",
        )
    raw = json.dumps(
        jsonable_encoder(data), ensure_ascii=False, sort_keys=True
    ).encode()
    tag = '"' + hashlib.sha256(raw).hexdigest() + '"'
    headers = {"ETag": tag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=headers)
    return Response(raw, media_type="application/json", headers=headers)


@router.get("/v1/search")
def search(
    q: str = Query(min_length=1, max_length=140),
    term: int = 9,
    offset: int = Query(0, ge=0),
    release: str = "",
):
    if term != 9:
        raise HTTPException(422, "Доступне IX скликання")
    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        v = version(db)
        if release and release != v:
            raise HTTPException(410, "Випуск даних змінився")
        n = q.strip().lower()
        x = "%" + n + "%"
        return dict(
            release=v,
            offset=offset,
            bills=db.execute(
                "select id,number,title,registered,stage from bill_index where folded(number) like %s or folded(title) like %s order by (folded(number)=%s) desc,registered desc,id limit 25 offset %s",
                (x, x, n, offset),
            ).fetchall(),
            members=db.execute(
                "select distinct code,name from mandates where folded(name) like %s order by name,code limit 25 offset %s",
                (x, offset),
            ).fetchall(),
            acts=db.execute(
                "select reg,title,edition from acts where active and (reg like %s or title_fold like %s or number_fold like %s) order by reg limit 25 offset %s",
                (x, x, x, offset),
            ).fetchall(),
            votes=motions(db, n, offset),
        )


def motions(db, q, offset=0, exact=False):
    base = """select f.event,f.voted,a.time_at,a.title,a.bill,f.yes,f.against,f.abstain,f.novote,f.absent,
        f.accepted,f.receipt from floor_votes f join agenda_items a using(event) where """
    if exact:
        rows = db.execute(
            base
            + "a.bill=%s and a.sitting>=(select min(registered) from bill_index where number=%s) order by f.voted,f.event",
            (q, q),
        ).fetchall()
    else:
        rows = db.execute(
            base
            + "(folded(a.bill)=%s or f.event::text=%s or folded(a.title) like %s) order by f.voted desc,f.event desc limit 60 offset %s",
            (q, q, "%" + q + "%", offset),
        ).fetchall()
    for r in rows:
        r["scope"], r["amendment"] = kind(r["title"])
        r["url"] = MEETING + "vot-" + str(r["event"]) + "_skl9"
    return rows


def dossier(db, number):
    cards = required(
        db.execute("select * from bill_index where number=%s", (number,)).fetchall()
    )
    if len(cards) != 1:
        raise HTTPException(409, "Неоднозначний номер проєкту")
    a = cards[0]
    x = a.pop("body")
    detail = db.execute(
        "select * from bill_cases where number=%s", (number,)
    ).fetchone()
    act_number = (x.get("actNumber") or "").translate(str.maketrans("ІХ", "IX"))
    act = (
        db.execute(
            "select reg,number,edition,title,active from acts where number=%s and meta->>'orgdat'=%s limit 1",
            (act_number, (x.get("actDate") or "")[:10].replace("-", "")),
        ).fetchone()
        if act_number
        else None
    )
    ids = (
        db.execute(
            "select distinct bill_id from old_act_ids where act_number=%s and act_date=%s",
            (act_number, x["actDate"][:10]),
        ).fetchall()
        if x.get("actDate")
        else []
    )
    ref = detail["bill_id"] if detail else ids[0]["bill_id"] if len(ids) == 1 else None
    sponsors = (
        db.execute(
            """select s.full_name,m.code,m.elected from sponsors s join mandates m on s.person_id=m.person_id::text
      where s.bill_id=%s and s.term like 'IX%%' group by 1,2,3""",
            (ref,),
        ).fetchall()
        if ref
        else []
    )
    authors = []
    for person in x.get("initiators") or []:
        entry = person.get("mp") or person.get("inner") or person.get("outter") or {}
        p = entry.get("person") or {}
        full = " ".join(
            s for s in [p.get("surname"), p.get("firstname"), p.get("patronymic")] if s
        )
        match = [r for r in sponsors if r["full_name"] == full]
        authors.append(
            dict(
                name=full or entry.get("department") or x["subject"],
                itd=p.get("id"),
                role=entry.get("post"),
                mandate=match[0] if len(match) == 1 else None,
            )
        )
    files = []

    def visit(obj):
        if isinstance(obj, dict):
            if re.fullmatch(
                r"https://itd\.rada\.gov\.ua/billinfo/Bills/pubFile/\d+",
                str(obj.get("url")),
                re.I,
            ):
                files.append(
                    dict(
                        label=obj.get("type") or obj.get("name"),
                        url=obj["url"],
                        signatures=obj.get("archiveWithSignsUrl"),
                    )
                )
            for value in obj.values():
                visit(value)
        elif isinstance(obj, list):
            for value in obj:
                visit(value)

    visit(x.get("documents"))
    linked = db.execute(
        "select number,id,title from bill_index where id=any(%s) order by id",
        (
            [
                i
                for k in ("alternative", "bind")
                for i in x.get(k) or []
                if isinstance(i, int)
            ],
        ),
    ).fetchall()
    paths = x.get("passings") or []
    amendments = db.execute(
        """select a.*, r.url from amendments a join receipts r on r.id=a.receipt where number=%s order by doc,amendment""",
        (number,),
    ).fetchall()
    data = dict(
        **a,
        source_url=x["url"],
        subject=x["subject"],
        initiators=authors,
        committees=(x.get("mainExecutives") or []) + (x.get("executives") or []),
        timeline=paths,
        signature_events=[
            s for s in paths if "підпис" in (s.get("title") or "").lower()
        ],
        files=files,
        linked=linked,
        act_number=act_number,
        act=act,
        amendments=amendments,
        votes=motions(db, number, exact=True),
        agenda=x.get("agenda"),
        release=version(db),
        references=edges(db, "bill:" + number),
        coverage="partial",
        signature_verified=False,
    )
    if number == "8313":
        data["context"] = references(db, ["S15", "S16"])
    if detail:
        reg = detail["reg"]
        data.update(
            card=detail["card"],
            historical_card=detail["receipt"],
            reg=reg,
            publications=dates_for(db, reg),
        )
        # Keep document-level history relationships distinct from paragraph-specific evidence.
        data["affected"] = db.execute(
            """select reg,title,edition from acts where active and
          (meta->>'history' like %s or meta->>'history' like %s) order by reg""",
            ("%:" + reg + "|%", "%:" + reg),
        ).fetchall()
    if number in ("14000", "14208"):
        snapshot = required(
            db.execute(
                "select data from snapshots order by captured desc limit 1"
            ).fetchone()
        )["data"]
        data["budget"] = {
            k: snapshot[k]
            for k in ["release", "checked", "M1", "M2", "M4", "M5", "vote_source"]
        }
        data["budget"].update(
            related="14208" if number == "14000" else "14000",
            direct=number == "14000",
            beneficiary="unknown",
        )
    return data


@router.get("/v1/export/bills/{number:path}")
def export_bill(number: str):
    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        d = dossier(db, number)
        ids = [d["receipt"]] + [
            x["receipt"]
            for x in d["votes"]
            + d["amendments"]
            + d["references"]
            + d.get("context", [])
        ]
        if d.get("historical_card"):
            ids.append(d["historical_card"])
        proof = db.execute(
            "select id,source,url,digest,captured,origin from receipts where id=any(%s) order by id",
            (ids,),
        ).fetchall()
        packet = {
            "schema": "olu.public.bill.v1",
            "bill": d,
            "evidence": proof,
            "coverage": "partial",
            "signature_verified": False,
        }
        raw = json.dumps(
            jsonable_encoder(packet), ensure_ascii=False, sort_keys=True
        ).encode()
        return Response(
            raw,
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="bill-{d["id"]}.json"',
                "ETag": '"' + hashlib.sha256(raw).hexdigest() + '"',
            },
        )


@router.get("/v1/bills/{number:path}/timeline")
def timeline(number: str):
    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        return dossier(db, number)


@router.get("/v1/votes/{event}/ballots")
def ballots(
    event: int,
    choice: str = "",
    group: str = "",
    member: str = "",
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    release: str = "",
):
    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        v = version(db)
        if release and release != v:
            raise HTTPException(410, "Випуск змінився")
        f = required(
            db.execute(
                """select f.*,a.title,a.bill,a.time_at from floor_votes f join agenda_items a using(event) where event=%s""",
                (event,),
            ).fetchone()
        )
        members = {
            str(x["id"]): x
            for x in db.execute(
                "select d.id,d.name,m.code from deputies d left join mandates m using(id)"
            )
        }
        groups = {
            str(x["id"]): x["name"] for x in db.execute("select * from fractions")
        }
        items = []
        filtered_count = 0
        official = db.execute(
            "select detail from votes where key=%s", ("vot-" + str(event) + "_skl9",)
        ).fetchone()
        expected = (
            {r["member"]: (r["group"], r["choice"]) for r in official["detail"]["rows"]}
            if official
            else {}
        )
        matched = 0
        dissent = 0
        if official:
            groups.update(official["detail"]["groups"])
        by_group = {}
        seen = set()
        c = choice.lower().replace("yes", "for").replace("no_vote", "novote")
        c = {"no": "against", "abstained": "abstain"}.get(c, c)
        if c and c not in KEYS:
            raise HTTPException(422, "Невідома позиція")
        for r in f.pop("roster").split("|"):
            m, g, s = r.split(":")
            p = members[m]
            key = KEYS[int(s)]
            original = g
            pair = expected.get(p["code"])
            basis = "archive_unverified"
            if p["code"] not in seen and pair and pair[1] == key:
                matched += 1
                g = pair[0]
                dissent += int(g != original)
                basis = "html_protocol"
            if g not in by_group:
                by_group[g] = dict.fromkeys(KEYS, 0)
            by_group[g][key] += 1
            seen.add(p["code"])
            if (
                c
                and c != KEYS[int(s)]
                or group
                and group != g
                or member
                and member.casefold()
                not in (p["name"] + " " + str(p["code"])).casefold()
            ):
                continue
            filtered_count += 1
            if filtered_count <= offset or len(items) == limit:
                continue
            items.append(
                dict(
                    **p,
                    group=g,
                    faction=groups[g],
                    choice=key,
                    archive_group=original,
                    group_basis=basis,
                )
            )
        return dict(
            **f,
            scope=kind(f["title"])[0],
            rows=items,
            matched=filtered_count,
            release=v,
            groups=groups,
            by_group=by_group,
            revisions=revision_history(db, event),
            checked_rows=matched,
            faction_disagreements=dissent,
            html_total=len(expected),
            reconciled="members"
            if matched
            == len(expected)
            == sum(f[k] for k in ["yes", "against", "novote", "abstain", "absent"])
            else ("partial" if official else "counts"),
            url=MEETING + "vot-" + str(event) + "_skl9",
        )


@router.get("/v1/members/{code}/events")
def profile(
    code: str,
    offset: int = Query(0, ge=0),
    since: date = date(2019, 8, 29),
    until: date = date(2100, 1, 1),
):
    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        names = required(
            db.execute(
                "select m.*,d.name as ballot_name from mandates m join deputies d using(id) where code=%s order by id",
                (code,),
            ).fetchall()
        )
        ids = [str(x["id"]) for x in names]
        history = db.execute(
            """select distinct person,faction,since,until_date,receipt from mandategroups where person=any(%s) order by since""",
            ([r["ballot_name"] for r in names],),
        ).fetchall()
        votes = db.execute(
            """select f.event,f.voted,a.bill,a.title,f.roster from floor_votes f join agenda_items a using(event)
         where f.voted between %s and %s and f.roster ~ %s order by f.voted desc,f.event desc limit 50 offset %s""",
            (since, until, r"(^|\|)(" + "|".join(ids) + "):", offset),
        ).fetchall()
        groups = {
            str(x["id"]): x["name"] for x in db.execute("select * from fractions")
        }
        local = {
            r["key"]: r["detail"]
            for r in db.execute(
                "select key,detail from votes where key=any(%s)",
                (["vot-" + str(v["event"]) + "_skl9" for v in votes],),
            )
        }
        for v in votes:
            matches = [
                r.split(":")
                for r in v.pop("roster").split("|")
                if r.split(":")[0] in ids
            ]
            if len(matches) == 1:
                m, g, s = matches[0]
                doc = local.get("vot-" + str(v["event"]) + "_skl9")
                hit = (
                    next(
                        (
                            x
                            for x in doc["rows"]
                            if x["member"] == code and x["choice"] == KEYS[int(s)]
                        ),
                        None,
                    )
                    if doc
                    else None
                )
                v.update(
                    member=m,
                    group=doc["groups"][hit["group"]] if hit else groups[g],
                    choice=KEYS[int(s)],
                    group_basis="html_protocol" if hit else "archive_unverified",
                )
            else:
                v["choice"] = "unresolved"
        authored = db.execute(
            """select distinct b.number,b.title,b.registered from sponsors s join old_act_ids o using(bill_id) join bill_index b on
          translate(b.body->>'actNumber','ІХ','IX')=o.act_number and left(b.body->>'actDate',10)=o.act_date::text
          where s.person_id=%s and s.term like 'IX%%' order by b.registered desc limit 100""",
            (str(names[0]["person_id"]),),
        ).fetchall()
        return dict(
            mandates=names,
            events=votes,
            affiliation_candidates=history,
            initiatives=authored,
            release=version(db),
        )


def dates_for(db, reg):
    return db.execute(
        "select kind,stamp,code,info,receipt from citations where reg=%s order by stamp desc",
        (reg,),
    ).fetchall()


def edges(db, subject, at=None, known=None):
    return db.execute(
        """select e.*,r.url,
         case when valid_from>coalesce(%s::date,current_date) then 'pending'
              when valid_to<=coalesce(%s::date,current_date) then 'ended'
              else 'in_interval' end as interval_state
         from verified_edges e join receipts r on r.id=e.receipt where subject=%s and e.status='published'
         and e.decided<=coalesce(%s::timestamptz,now()) order by valid_from,e.id""",
        (at, at, subject, known),
    ).fetchall()


@router.get("/v1/evidence/{receipt}")
def evidence(receipt: int):
    with connect() as db:
        return required(
            db.execute(
                "select id,source,url,digest,origin,captured from receipts where id=%s",
                (receipt,),
            ).fetchone()
        )


@router.get("/v1/claims/{claim}")
def claim(claim: UUID):
    with connect() as db:
        return required(
            db.execute(
                """select p.id,p.reg,p.sha,p.seq,p.changed,p.status,
            case when p.status='published' and a.active and a.searchable and a.edition<=to_char(current_date,'YYYYMMDD') and p.sha=a.current_sha and h.reg is null then p.explanation end as text
            from approvals p join acts a using(reg) left join holds h on h.reg=p.reg and h.sha=p.sha
            where p.id=%s and p.status in ('published','withdrawn')""",
                (claim,),
            ).fetchone()
        )


@router.get("/v1/acts/{reg:path}/diff")
def diff(reg: str, before: str = Query(alias="from"), after: str = Query(alias="to")):
    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        seq = []
        for sha in [before, after]:
            seq.append(
                required(
                    db.execute(
                        """select seq,anchor,article,content from sections s where reg=%s and sha=%s
               and not exists(select from holds where reg=s.reg and sha=s.sha) order by seq limit 5001""",
                        (reg, sha),
                    ).fetchall()
                )
            )
        if max(map(len, seq)) > 5000:
            raise HTTPException(413, "Надто великий текст")
        matcher = difflib.SequenceMatcher(
            None, *[[r["content"] for r in v] for v in seq]
        )
        return [
            dict(kind=k, old=seq[0][i:j], new=seq[1][x:y], review="required")
            for k, i, j, x, y in matcher.get_opcodes()
            if k != "equal"
        ]


@router.get("/v1/acts/{reg:path}")
def at_date(
    reg: str,
    as_of: date | None = None,
    known_at: datetime | None = None,
    article: str = "",
    offset: int = Query(0, ge=0),
):
    if known_at and known_at.tzinfo is None:
        raise HTTPException(422, "Вкажіть часовий пояс")
    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        row = required(
            db.execute(
                """select reg,sha,edition,observed,source,metadata->>'nazva' title from versions
            where reg=%s and edition<=%s and observed<=coalesce(%s::timestamptz,now()) order by edition desc,observed desc limit 1""",
                (reg, (as_of or date.today()).strftime("%Y%m%d"), known_at),
            ).fetchone()
        )
        if db.execute(
            "select 1 from holds where reg=%s and sha=%s", (reg, row["sha"])
        ).fetchone():
            raise HTTPException(409, "Редакцію відкликано для перевірки")
        calendar = dates_for(db, reg)
        missing = any(
            r["kind"] == "edition"
            and row["edition"] < r["code"] <= (as_of or date.today()).strftime("%Y%m%d")
            for r in calendar
        )
        sections = db.execute(
            """select s.seq,article,anchor,content,
             (select id from approvals p where p.reg=s.reg and p.sha=s.sha and p.seq=s.seq and p.status='published' order by changed desc limit 1) claim_id
             from sections s where reg=%s and sha=%s and (%s='' or article=%s) order by seq limit 50 offset %s""",
            (reg, row["sha"], article, article, offset),
        ).fetchall()
        for s in sections:
            s["link"] = source(reg, row["edition"], s["anchor"])
        related = {
            "504/96-вр": ["S15", "S16"],
            "3494-20": ["S15", "S16"],
            "254к/96-вр": ["S02"],
            "4015-20": ["S03"],
        }
        return dict(
            **row,
            sections=sections,
            calendar=calendar,
            missing_later_edition=missing,
            context=references(db, related.get(reg, [])),
            applicability="requires_review",
            as_of=as_of,
            known_at=known_at,
            links=edges(db, "act:" + reg, as_of, known_at),
        )


@router.get("/v1/changes")
def changes(since: int = Query(0, ge=0), ref: str = ""):
    with connect() as db:
        return db.execute(
            "select * from changes where id>%s and (%s='' or ref=%s) order by id limit 100",
            (since, ref, ref),
        ).fetchall()


@router.get("/v1/parliament")
def browse(
    q: str = Query("", max_length=140),
    offset: int = Query(0, ge=0),
    section: str = "bills",
):
    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        if section == "votes":
            return motions(db, q.lower(), offset)
        needle = "%" + q.lower().strip() + "%"
        return db.execute(
            """select id,number,title,registered,stage from bill_index where folded(number) like %s or folded(title) like %s order by (folded(number)=%s) desc,registered desc,id desc limit 25 offset %s""",
            (needle, needle, q.lower().strip(), offset),
        ).fetchall()


@router.get("/v1/alerts")
def alerts(offset: int = Query(0, ge=0)):
    from pilot.modules import warning

    with connect() as db:
        rows = db.execute(
            """select id,number,registered,title,stage,body->'agenda' agenda
          from bill_index where registered>=(select max(registered)-30 from bill_index)
          order by registered desc,id desc limit 60 offset %s""",
            (offset,),
        ).fetchall()
        return [
            dict(**r, tags=tags, pre_vote_confirmed=False)
            for r in rows
            if (tags := warning(dict(kind="registration", title=r["title"]))["tags"])
        ]


def parliamentary_answer(question):
    """Resolve unambiguous numbered bill questions before any generative model call."""
    text = question.casefold()
    if not re.search(
        r"голос|ініціатор|инициатор|автор|фракц|парті|парти[яи]|підпис|подпис|вніс|внес|подав|подал|поправк",
        text,
    ):
        return
    numbers = re.findall(r"(?<![\d/])\b\d{3,5}(?:-\d{1,3})?(?![-/\w])", text)
    if len(set(numbers)) != 1 or not re.search(r"№|про[еє]кт|голосува|голосова", text):
        return
    number = numbers[0]
    with connect() as db:
        db.execute("set transaction isolation level repeatable read")
        if not db.execute(
            "select 1 from bill_index where number=%s", (number,)
        ).fetchone():
            return dict(
                mode="insufficient",
                text="Номер проєкту не знайдено в архіві IX скликання.",
                evidence=[],
                notice="Перевірте, чи це реєстраційний номер проєкту, а не номер акта.",
            )
        card = dossier(db, number)
        votes = card["votes"]
        totals = [
            dict(
                event=x["event"],
                voted=x["voted"],
                scope=x["scope"],
                title=x["title"],
                yes=x["yes"],
                url=x["url"],
            )
            for x in votes
        ]
        authors = ", ".join(p["name"] for p in card["initiators"] if p.get("name"))
        brief = "Проєкт № " + number + " · " + card["title"] + ". "
        if authors:
            brief += "Ініціатори — " + authors + ". "
        brief += f"Зіставлено голосувань за порядком денним — {len(votes)}. "
        if re.search("підпис|подпис", text):
            brief += (
                " ".join(
                    x["date"][:10] + " · " + x["title"] + "."
                    for x in card["signature_events"]
                    if x.get("date")
                )
                or "Немає даних про події підписання."
            )
        return dict(
            mode="parliament",
            text=brief,
            evidence=[],
            number=number,
            source=card["source_url"],
            ballots=totals,
            release=card["release"],
            notice="Звірте формулювання питання перед висновком про позицію депутата. Виборчі дані та фракція не тотожні авторству партії. Подія підписання не підтверджує справжність підпису.",
        )
