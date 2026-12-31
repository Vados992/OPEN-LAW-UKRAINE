from html import escape as h
from modules import money
from sources import CHOICES,PERIOD,COMMITTEE

labels={'for':'За','against':'Проти','abstain':'Утримались','novote':'Не голосували','absent':'Відсутні'}
def link(url,title):
    return '<a rel="noopener noreferrer" target="_blank" href="'+h(url)+'">'+h(title)+' ↗</a>'
def render(d,s):
    m1,m2,m3,m4,m5=[d['M'+str(i)] for i in range(1,6)]
    ui=[r'''<!doctype html><html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Open Law Ukraine • Моніторинг</title><style>
*{box-sizing:border-box}body{margin:0;color:#16304a;background:#f2f5f8;font:16px/1.53 system-ui,sans-serif}
main,header>div{max-width:1100px;margin:auto;padding:20px} header{background:#102941;color:white;border-top:5px solid #e8bc4e}
h1{font-size:clamp(23px,3vw,34px);line-height:1.2;margin:16px 0} header p{color:#c3d7ee;margin:8px 0}h2{font-size:22px;line-height:1.28;margin:0 0 15px}
span{color:#087871}article,section{background:white;border:1px solid #d6e0ea;border-radius:12px;padding:20px;margin-bottom:16px}
strong{font-size:clamp(18px,2.1vw,25px);display:block}small{color:#476078}em{font-style:normal;color:#a26316}
nav{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 20px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}
a{color:#0a5495}nav a{text-decoration:none;font-weight:650}summary{cursor:pointer;color:#11528d;font-weight:600}
details{padding:10px 0;border-top:1px solid #dee5ec}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;background:#f3f6fa;padding:14px}
table{width:100%;border-collapse:collapse;font-size:14px;text-align:left}td,th{padding:10px;border-bottom:1px solid #dee6ec}
td:first-child{min-width:145px}th{background:#e8f0f8}.scroll{overflow:auto;max-height:430px}aside{background:#fff1cf;padding:14px;border-radius:8px;margin-bottom:16px}
input{font:inherit;padding:9px;border:1px solid #9db4ca;border-radius:6px;max-width:100%}p{margin:9px 0 15px}a:focus,summary:focus{outline:2px solid #d68a1a}
</style></head><body>''']
    add=ui.append;v=d['ballot']
    mode='Збережений приклад' if d['mode']=='demo' else 'Перевірка джерел'
    add(f'<header><div>OPEN LAW UKRAINE 3.0　 /　 {mode}<h1>Депутатські виплати й законопроєкти</h1><p>Зріз даних • {h(d["checked"])}　 /　 {h(s["state"])}</p></div></header><main>')
    if s['state']!='OK':add('<aside>'+{'DEGRADED':'Остання перевірка не вдалася. Нижче попередній зріз. Не використовуйте його як поточний.','STALE_WINDOW':'Список реєстрацій застарів або має непевну дату.','SNAPSHOT':'Демонстрація за збереженими даними. Це не поточний моніторинг.'}[s['state']]+'</aside>')
    if d.get('vote_source')!='live' and d['mode']=='live':
        add('<aside>Поіменний протокол не вдалося оновити. Використано збережену копію від 31.12.2026.</aside>')
    add('<nav>'+''.join(f'<a href="#m{i}">{i:02} {label}</a>' for i,label in enumerate(['Інтерес','Вплив','Сигнали','Виконання','Реагування'],1))+'</nav>')
    add('<div class="grid">')
    for title,value,sub in [('Відшкодування',money(m2['values'][1]),f"І півріччя {m2['years'][1]}"),('Зміна за рік',money(m2['delta']),(m2['growth_pct']+'%' if m2['growth_pct'] else 'Без бази')),('Заголовки для перевірки',str(sum(bool(i['tags']) for i in m3)),f"Із {len(m3)} записів у вибірці")]:
        add(f'<article>{title}<strong>{value}</strong><small>{sub}</small></article>')
    add('</div><section id="m1"><h2><span>01</span>　Перетин повноважень та виплат</h2>')
    add('<p>'+('Рада ухвалила бюджет на 2026 рік, стаття 55 якого стосується відшкодувань народним депутатам. Це підстава перевірити документи.' if m1['state'].startswith('REVIEW') else 'Підставу для зв’язку зі статтею 55 не підтверджено.')+' Особистий конфлікт інтересів не встановлено.</p>')
    add('<p>'+link(v['url'],'Голосування за весь бюджет • 03.12.2025')+'　'+link(m1['reference'],'Звіт комітету')+'</p>')
    add('<div class="scroll"><table><tr><th>Фракція або група</th>'+''.join(f'<th>{labels[k]}</th>' for k in CHOICES)+'</tr>')
    for g,t in list(m1['groups'].items())+[('total',m1['counts'])]:
        add('<tr><td>'+h(v['groups'].get(g,'Усього'))+'</td>'+''.join(f'<td>{t.get(k,0)}</td>' for k in CHOICES)+'</tr>')
    add('</table></div><p>Це голосування за бюджет у цілому. Позиція щодо конкретної статті з нього невідома.</p>')
    add(f'''<details><summary>Поіменний перелік • {len(v['rows'])} записів</summary><p><input aria-label="Знайти депутата" placeholder="Прізвище або група" oninput="document.querySelectorAll('#mp tr').forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(this.value.toLowerCase()))"></p><div class="scroll"><table id="mp">''')
    for r in v['rows']:
        add(f"<tr><td>{h(r['name'])}</td><td>{h(v['groups'][r['group']])}</td><td>{labels[r['choice']]}</td></tr>")
    add('</table></div></details></section><section id="m2"><h2><span>02</span>　Вплив на бюджет</h2>')
    add(f"<p>За однакові півріччя {m2['years'][0]} і {m2['years'][1]} років відшкодування витрат на виконання депутатських повноважень становили {money(m2['values'][0])} і {money(m2['values'][1])}. Ці суми не є зарплатою.</p>")
    add(f"<details><summary>Умовний сценарій • не прогноз</summary><p>Якщо та сама різниця повторюється кожні шість місяців, вона становитиме {money(m2['annual_scenario_delta'])} за рік і {money(m2['three_year_scenario_delta'])} за три роки. Сезонність, інфляцію та нові норми не враховано.</p></details></section>")
    add('<section id="m3"><h2><span>03</span>　Ранні сигнали</h2><p>'+link(PERIOD,'Реєстрація')+' • '+h(' — '.join(d['window']))+'　'+link(COMMITTEE,'Рішення комітету')+'</p><p>Перевірка заголовків. Перевірте актуальну стадію й дату голосування у першоджерелі. Перша вибірка формує базу порівняння.</p>')
    for i in sorted(m3,key=lambda x:not x['tags']):
        label=(i.get('stage') or 'Стадія не підтверджена') if i['kind']=='registration' else 'Рішення комітету'
        add(f"<details><summary>{h(i['number'])}　{h(i['title'])}</summary><p>{h(label)} · {h(' · '.join(i['tags']) or 'Без тематичного збігу')}　{link(i['url'],'Джерело')}</p></details>")
    add('<details><summary>Історія спостережень • до 100 подій</summary>')
    for r in d['history']:add('<p>'+h(r['t']+' · '+r['kind']+' · '+r['key'])+'</p>')
    add('</details></section><section id="m4"><h2><span>04</span>　Виконання кошторису • КЕКВ 2730</h2><div class="scroll"><table><tr><th>І півріччя</th><th>План</th><th>Касові видатки</th><th>План мінус факт</th><th>Виконання</th></tr>')
    for r in m4:
        add('<tr><td>'+link(r['url'],str(r['year']))+'</td>'+''.join('<td>'+money(r[k])+'</td>' for k in ('plan','cash','gap'))+'<td>'+(r['execution_pct']+'%' if r['execution_pct'] else '—')+'</td></tr>')
    add('</table></div><p>Показники охоплюють увесь код 2730 програми 0111010. Відшкодування є його частиною. Окремий план для них та оцінку результативності не встановлено.</p></section>')
    add('<section id="m5"><h2><span>05</span>　Громадське реагування</h2><p>Кожен текст потребує перевірки. Автоматичного надсилання немає.</p>')
    for name,value in m5.items():add('<details><summary>'+h(name)+'</summary><pre>'+h(value)+'</pre></details>')
    add('</section><small>Джерела • Верховна Рада України, Комітет з питань Регламенту. OLU 3.0 • Vadym Tsinderhoz. Звіт оновлюється під час циклу обробки. Відкрийте файл знову для перегляду змін.</small></main></body></html>')
    return ''.join(ui)

