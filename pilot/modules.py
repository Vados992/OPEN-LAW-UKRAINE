"""Deterministic OLU 3 pilot. No account, external messaging or inference provider."""
from decimal import Decimal as D, ROUND_HALF_UP
import re, json, hashlib
from collections import Counter
if __package__:
    from . import sources
else:
    import sources

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def percentage(n,d):
    return str((D(n)*100/D(d)).quantize(D('.01'),rounding=ROUND_HALF_UP)) if d else None

def money(n):
    return f"{n:,}".replace(',',' ')+' грн'

def validate(r):
    if (r['period'],r['currency'],r['programme'],r['code'])!=('H1','UAH','0111010','2730'):
        raise ValueError('Different financial scope')
    if any(type(r[k]) is not int or r[k]<0 for k in ('plan','cash','mp_reimbursement')):
        raise ValueError('Invalid UAH amount')
    if r['mp_reimbursement']>r['cash']:raise ValueError('Mismatched component')

def interest(data):
    """M1: flag a relationship between a decision-making institution and a benefit class."""
    v=data['ballot']
    if v['scope']!='whole_budget_2026':raise ValueError('Incompatible vote')
    rows=v['rows']; overall=Counter(x['choice'] for x in rows)
    if len(set(r['member'] for r in rows))!=len(rows) or [overall[x] for x in sources.CHOICES]!=[257,37,24,27,50]:
        raise ValueError('Ballot requires review')
    match=any(r['year']==2026 and r['article55'] for r in data['reports'])
    return dict(state='REVIEW_INSTITUTIONAL_OVERLAP' if match else 'NO_VERIFIED_LINK',counts=dict(overall),
                groups={g:dict(Counter(r['choice'] for r in rows if r['group']==g)) for g in v['groups']},
                reference=sources.REPORTS[2026],vote=sources.VOTE,scope=v['scope'],
                personal_entitlement='unknown',individual_conflict='not_assessed',
                rule='beneficiary class = MPs, adopting institution = parliament, whole-budget vote only')

def impact(a,b):
    """M2: comparable cumulative six-month flows and an optional constant-rate scenario."""
    validate(a);validate(b)
    if b['year']!=a['year']+1:raise ValueError('Non-consecutive H1 reports')
    x,y=a['mp_reimbursement'],b['mp_reimbursement'];delta=y-x
    return dict(years=[a['year'],b['year']],values=[x,y],delta=delta,growth_pct=percentage(delta,x),
                annual_scenario_delta=delta*2,three_year_scenario_delta=delta*6,
                assumption='Illustration only. Identical six-month difference repeated with no indexation.')

TOPICS={'публічні кошти':r'бюджет|кошторис|фінансуван',
        'податки':r'податк|оподаткуван|акциз',
        'виплати':r'заробітн|компенсац|відшкодуван|пенсі|винагород|посадов\w* оклад|пільг',
        'права та обов’язки':r'мобілізаці|відстрочк|штраф|обмежен|відпуст|правовий захист|відповідальн'}
def warning(item):
    """M3: prospective candidate detection from titles. No vote date is inferred."""
    tags=[k for k,p in TOPICS.items() if re.search(p,item['title'].casefold())]
    state=('CHECK_BILL_STAGE' if item['kind']=='registration' else 'CHECK_COMMITTEE_RECORD') if tags else 'INDEX_ONLY'
    return {**item,'tags':tags,'state':state,'pre_vote_confirmed':False,'revision':digest(item)}

def execution(r):
    """M4: parent execution only. Never compute execution for a child without a plan."""
    validate(r)
    return dict(year=r['year'],plan=r['plan'],cash=r['cash'],gap=r['plan']-r['cash'],
                execution_pct=percentage(r['cash'],r['plan']),mp_reimbursement=r['mp_reimbursement'],
                component_plan=None,component_execution=None,outcome='not_documented_here',
                flag='CASH_ABOVE_PLAN' if r['cash']>r['plan'] else 'REVIEW_BASELINE',url=r['url'])

def response(data,m1,m2,m4):
    """M5: Ukrainian, local-only drafts for review."""
    a,b=m2['years']
    refs='\n'.join(r['url'] for r in data['reports'] if r['year'] in (a,b))
    scope=(f"За перші півріччя {a} та {b} років видатки на відшкодування витрат, пов’язаних "
           f"з виконанням депутатських повноважень, становили {money(m2['values'][0])} та "
           f"{money(m2['values'][1])} відповідно. Зміна становить {money(m2['delta'])}. "
           "Це сукупні видатки, а не дані про заробітну плату окремої особи.")
    body=(f"План за всім КЕКВ 2730 за перше півріччя {b} року становив {money(m4[-1]['plan'])}, "
          f"касові видатки становили {money(m4[-1]['cash'])}. Окремий план відшкодувань не встановлено з цих даних.")
    pref="ЧЕРНЕТКА • НЕ НАДІСЛАНО\nПеревірте адресата, факти, актуальні вимоги та власні реквізити перед поданням.\n\n"
    texts={
     'Запит на інформацію':"Належному розпоряднику інформації\n\n"+scope+"\n\nПрошу надати наявні документи з окремими плановими та касовими сумами за цією виплатою, методикою розрахунку, кількістю отримувачів за місяцями та змінами кошторису. Прошу надати відкриті частини документів без захищених персональних даних.",
     'Звернення':scope+"\n"+body+"\n\nПрошу розглянути причини зміни видатків, оприлюднити пояснення та повідомити, які перевірки обґрунтованості сум проведено.",
     'Пропозиція для петиції':"Оприлюднювати зіставні дані про депутатські відшкодування\n\n"+scope+"\n\nПропонуємо щоквартально публікувати окремі планові та фактичні суми, методику, підстави змін та агреговані результати контролю у відкритому машинозчитуваному форматі.",
     'Матеріали для юриста':scope+"\n"+body+"\n\nПеревірити правову підставу, часові межі, коло отримувачів і первинні документи. Особистий інтерес та порушення не встановлено."}
    if m1['state']=='REVIEW_INSTITUTIONAL_OVERLAP' and 2026 in (a,b):
        texts['Матеріали для юриста']+="\nСтаття 55 бюджету на 2026 рік. Поіменний протокол охоплює бюджет у цілому, а не окрему норму.\n"+m1['vote']
    return {k:pref+k+'\n\n'+v+'\n\nДжерела\n'+refs for k,v in texts.items()}

def analyze(data):
    reports=sorted(data['reports'],key=lambda x:x['year'])
    if len({x['year'] for x in reports})!=len(reports):raise ValueError('Duplicate period')
    m1=interest(data); m2=impact(*reports[-2:])
    m3=[warning(x) for x in data['items']]
    if len({x['key'] for x in m3})!=len(m3):raise ValueError('Duplicate observation')
    m4=[execution(r) for r in reports]; m5=response(data,m1,m2,m4)
    return dict(M1=m1,M2=m2,M3=m3,M4=m4,M5=m5)

