"""Read-only adapters for three public Rada collections, with strict source selection."""
from html import unescape
from urllib import request, parse
import re
from decimal import Decimal
from datetime import datetime, date
import time, hashlib, os, json
from urllib.error import URLError
from pathlib import Path

PERIOD="https://itd.rada.gov.ua/billinfo/Bills/Period"
COMMITTEE="https://reglament.rada.gov.ua/news/dijaln_komit/rishennya_Kom/"
REPORTS={2025:COMMITTEE+"76013.html", 2026:COMMITTEE+"76466.html"}
VOTE="https://meeting.rada.gov.ua/work/vote/vot-33425_skl9"
POLICY="3.0.0"
def clean(x):
    return ' '.join(unescape(re.sub(r'<[^>]*>','',x)).split())

def bills(html):
    text=clean(html)
    m=re.search(r'за період (\d\d\.\d\d\.\d{4})\s*[-–]\s*(\d\d\.\d\d\.\d{4})',text)
    if not m: raise ValueError('Missing source window')
    dates=[datetime.strptime(v,'%d.%m.%Y').date() for v in m.groups()]
    rows={}
    for tr in re.findall(r'<tr\b[^>]*>(.*?)</tr>',html,re.S|re.I):
        match=re.search(r'href="(?:https://itd\.rada\.gov\.ua)?(/billinfo/Bills/Card/(\d+))"',tr,re.I)
        if not match: continue
        key='bill-'+match[2]
        cells=[clean(c) for c in re.findall(r'<td\b[^>]*>(.*?)</td>',tr,re.S|re.I)]
        if len(cells)<4 or not cells[1] or not cells[3]: raise ValueError('Missing bill column')
        when=datetime.strptime(cells[2],'%d.%m.%Y').date()
        if not dates[0]<=when<=dates[1] or key in rows: raise ValueError('Bill window or identity mismatch')
        rows[key]=dict(key=key,number=cells[1],registered=when.isoformat(),title=cells[3],
                       url='https://itd.rada.gov.ua'+match[1],kind='registration')
    if not rows or len(rows)!=len(re.findall(r'/billinfo/Bills/Card/\d+',html,re.I)):
        raise ValueError('Unverified bill page or incomplete rows')
    return [v.isoformat() for v in dates],list(rows.values())

def decisions(html):
    out={}
    for k,raw in re.findall(r'<a\s+[^>]*href="(?:https://reglament\.rada\.gov\.ua)?/news/dijaln_komit/rishennya_Kom/(\d+)\.html"[^>]*>(.*?)</a>',html,re.S|re.I):
        title=clean(raw)
        if len(title)>15 and 'кошторис' in title.casefold():
            key='committee-'+k
            out[key]=dict(key=key,number=k,title=title,kind='committee',url=COMMITTEE+k+'.html')
    if 'rishennya_Kom/' not in html or 'Рішення' not in html:
        raise ValueError('Unknown committee index')
    return list(out.values())

def amount(s):
    v=Decimal(s.replace(' ','').replace(',','.'))*1000
    if v!=int(v) or v<0: raise ValueError('Invalid UAH unit')
    return int(v)

def report(html,year,url):
    s=clean(html)
    mark=f'на перше півріччя {year} року'
    if '0111010' not in s or 'КЕКВ 2730' not in s or mark not in s: raise ValueError('Scope mismatch')
    idx=s.index('яг видатків за КЕКВ 2730')
    zone=s[idx:idx+2100]
    value=r'(\d{1,3}(?: \d{3})*(?:,\d{1,3})?) тис\. грн'
    plan_cash=re.findall(mark+r'\s*[–-]\s*'+value+r', а касові обсяги (?:витрат|видатків) на зазначені цілі\s*[–-]\s*'+value,zone)
    item=re.findall(r'відшкодування народним депутатам України витрат, пов[’ʼ\']язаних з виконанням депутатських повноважень,\s*[–-]\s*'+value,zone)
    if len(plan_cash)!=1 or len(item)!=1: raise ValueError('Expected exactly one scope, plan, cash and reimbursement line')
    plan,cash=map(amount,plan_cash[0]);paid=amount(item[0])
    if paid>cash:raise ValueError('Component exceeds parent')
    return dict(year=year,period='H1',programme='0111010',code='2730',currency='UAH',plan=plan,
                cash=cash,mp_reimbursement=paid,url=url,
                article55=bool(year==2026 and re.search(r'статті 55 Закону України.{0,400}трьох місячних заробітних плат',s)))

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def stage(html,item):
    reg=datetime.fromisoformat(item['registered']).strftime('%d.%m.%Y')
    if not re.search(r'(?<![\w-])'+re.escape(item['number'])+' від '+re.escape(reg),clean(html)):
        raise ValueError('Bill identity mismatch')
    found=re.findall(r'<th[^>]*>Дати та стан проходження:</th>\s*<th[^>]*>(.*?)</th>',html,re.S)
    if len(found)!=1 or not clean(found[0]): raise ValueError('Missing stage')
    return clean(found[0])

def download(url):
    if url not in (PERIOD,COMMITTEE,VOTE) and not re.fullmatch(r'https://itd\.rada\.gov\.ua/billinfo/Bills/Card/\d+',url) and not re.fullmatch(re.escape(COMMITTEE)+r'\d+\.html',url):
        raise ValueError('Unexpected URL')
    req=request.Request(url,headers={'User-Agent':'OpenData','Accept':'text/html'})
    with request.build_opener(NoRedirect).open(req,timeout=50) as r:
        if r.status!=200 or r.headers.get_content_type()!='text/html': raise ValueError('Invalid HTTP response')
        raw=r.read(3_000_001)
    if not raw or len(raw)>3_000_000: raise ValueError('Size limit')
    return raw

def capture(root,fetch=download,delay=8,prior=None,select=None):
    root=Path(root); root.mkdir(parents=True,exist_ok=True)
    evidence={}; last={}
    def read(url):
        host=parse.urlparse(url).hostname
        if host in last:time.sleep(max(0,delay-time.monotonic()+last[host]))
        raw=fetch(url); last[host]=time.monotonic()
        sha=hashlib.sha256(raw).hexdigest()
        dest=root/(sha+'.html')
        if not dest.exists():
            temp=dest.with_suffix('.tmp');temp.write_bytes(raw);os.replace(temp,dest)
        if hashlib.sha256(dest.read_bytes()).hexdigest()!=sha:raise ValueError('Evidence mismatch')
        evidence[url]=sha
        return raw.decode('utf-8-sig')
    window,items=bills(read(PERIOD))
    entries=decisions(read(COMMITTEE))
    if select:
        for i in [x for x in items if select(x)][:6]:
            try:
                i['stage']=stage(read(i['url']),i)
            except (TimeoutError,URLError,ConnectionError,ValueError):
                i['stage']=None
    reports=dict(REPORTS)
    for r in prior or []:
        if r['year']>2026:reports[r['year']]=r['url']
    for entry in entries:
        found=re.search(r'виконання кошторису Верховної Ради України за перше півріччя (20\d\d) року',entry['title'],re.I)
        if found:
            year=int(found[1])
            if year in reports and reports[year]!=entry['url']:raise ValueError('Conflicting report identities')
            if year>2026:reports[year]=entry['url']
    facts=[report(read(url),year,url) for year,url in sorted(reports.items())]
    try:
        vote=ballot(read(VOTE))
        state='live'
    except (TimeoutError,URLError,ConnectionError):
        # A transport failure may fall back only to a labelled fixed historical roll call.
        # A changed structure or contradictory totals must still block the run.
        snapshot=json.loads((Path(__file__).parent/'fixtures/reference.json').read_text(encoding='utf-8'))
        vote=snapshot['ballot']
        state='archive_2026-12-31'
        evidence[VOTE]=snapshot['evidence'][VOTE]
    return dict(ballot=vote,vote_source=state,window=window,items=items+entries,reports=facts,evidence=evidence)


CHOICES=('for','against','abstain','novote','absent')
def ballot(html):
    from collections import Counter
    if not all(s in html for s in ('14000','03.12.2025','в цілому','2026 рік')):
        raise ValueError('Ballot identity mismatch')
    labels={k:clean(v) for k,v in re.findall(r'<li class="faction fr(\d+)"[^>]*><h3>(.*?)</h3>',html,re.S)}
    rows=[]; seen=set()
    for g,choice,body in re.findall(r'class="mp-card fr(\d+) (\w+)"[^>]*>(.*?)</li>',html,re.S):
        pid=re.search(r'people\.rada\.gov\.ua/body/view/([^"]+)"',body)[1]
        name=clean(re.search(r'</span>(.*?)</span>',body,re.S)[1].replace('<br>',' '))
        if pid in seen or choice not in CHOICES or g not in labels or not name:raise ValueError('Ambiguous vote row')
        seen.add(pid)
        rows.append(dict(member=pid,name=name,group=g,choice=choice))
    if not rows or len(set(labels.values()))!=len(labels):raise ValueError('Missing vote groups')
    for group in [*labels,None]:
        tally=Counter(r['choice'] for r in rows if group is None or group==r['group'])
        for status in CHOICES:
            pattern=(f'class="fr{group}-result" data-name="{status}">' if group is not None
                     else f'class="{status}-sum">')
            nums=re.findall(pattern+r'(\d+)</b>',html)
            if len(nums)!=1 or int(nums[0])!=tally[status]:raise ValueError(f'Vote mismatch {group}/{status}')
    if [tally[k] for k in CHOICES]!=[257,37,24,27,50]:raise ValueError('Changed official totals, review required')
    return dict(groups=labels,rows=rows,url=VOTE,scope='whole_budget_2026')

