'use strict'
async function v1(path,method='GET',body){
 const headers={'Content-Type':'application/json'}
 if(path==='cases'||path.startsWith('cases/'))headers['X-OLU-Case']='1'
 const r=await fetch('/v1/'+path,{method,headers,body:JSON.stringify(body),cache:'no-store'})
 if(!r.ok){const d=await r.json().catch(()=>({})); throw Error(typeof d.detail=='string'?d.detail:'Не вдалося завантажити дані · '+r.status)}
 return r.json()
}
const count=n=>Number(n).toLocaleString('uk-UA')
const billA=(n,t)=>`<a href="#case?n=${enc(n)}">№ ${e(n)} ${e(t)}</a>`
const memberA=r=>r.code?`<a href="#member?code=${enc(r.code)}">${e(r.name)}</a>`:e(r.name)
const voteA=r=>`<a href="#roll?id=${enc(r.event)}">${e(r.title||('Протокол '+r.event))}</a>`
const histA=r=>`<a href="#history?reg=${enc(r.reg)}">Редакції · ${e(r.reg)}</a>`
const scopes={procedure:'Процедура',reading:'Читання',whole:'У цілому',amendment:'Поправка',confirmation:'Підтвердження',other:'Інше питання'}
const tally=r=>`За ${e(r.yes)} · Проти ${e(r.against)} · Утримались ${e(r.abstain)} · Не голосували ${e(r.novote)} · Відсутні ${e(r.absent)}`
const block=(title,rows,fn)=>rows?.length?`<details><summary>${e(title)} · ${count(rows.length)}</summary>${rows.map(r=>'<p>'+fn(r)+'</p>').join('')}</details>`:''
const voteRow=r=>`<article><div class="kicker">${e(r.voted)} · ${e(scopes[r.scope])} · ${e(r.event)}</div><h3>${voteA(r)}</h3>${tally(r)}</article>`
const billRow=r=>`<article><small>${e(r.registered)} · ${e(r.stage)}</small><h3>${billA(r.number,r.title)}</h3>${e(r.tags?.join(' · '))}</article>`
function finance(b){
 const m=b.M2
 return `<article><div class="kicker">Контроль видатків · ${e(date(b.checked))}</div><h2>Відшкодування витрат на депутатську діяльність</h2>
 <p>${b.direct?'Порівняйте зі спорідненим кошторисом':'Кошторис має окреме голосування. Зіставте його з бюджетом'} · ${billA(b.related)}</p>
 <p>${makeLink(b.M1.vote,'Голосування за весь бюджет')} · <a href="#roll?id=33425">За ${e(b.M1.counts.for)}</a> · <a href="#doc?reg=4695-20&article=55">Стаття 55</a></p>
 <div class="warn">Парламент ухвалює бюджет, з якого фінансується його діяльність. Перетин ролей потребує перевірки. Голосування за весь бюджет не встановлює позиції депутата щодо окремої статті, особистої виплати чи порушення.</div>
 <h3>Перші півріччя · програма 0111010 · КЕКВ 2730</h3>
 ${b.M4.map(x=>`<p>${makeLink(x.url,'Звіт за '+x.year)} · план ${count(x.plan)} грн · касові видатки ${count(x.cash)} грн<br><b>З них відшкодування ${count(x.mp_reimbursement)} грн</b></p>`).join('')}
 <p>Зміна відшкодувань за півріччя · ${count(m.delta)} грн (${e(m.growth_pct)} %). Це агреговані витрати. Даних про результат використання коштів у цих рядках немає.</p>
 <div class="line"><a href="#requests">Підготувати запит →</a><a href="/monitor">Розрахунки та методика →</a></div></article>`
}
function renderDossier(d){
 const act=d.act
 return `<article><small>Реєстрація ${e(d.registered)} · ${e(d.stage)}</small><h2>№ ${e(d.number)} · ${e(d.title)}</h2>
 <div class="line">${makeLink(d.source_url,'Картка ВРУ')} ${follow('bill:'+d.number)} <a href="/v1/export/bills/${enc(d.number)}">Докази · JSON</a> ${act?`<a href="${doclink(act)}">Акт ${e(act.number)}</a> ${histA(act)}`:e(d.act_number&&('Акт '+d.act_number+' · текст не зіставлено'))}</div>
 <h3>Суб’єкт ініціативи · ${e(d.subject)}</h3>
 ${d.initiators.map(p=>`<p>${memberA({name:p.name,code:p.mandate?.code})} ${e(p.role)}<br><small>${p.mandate?'Відомості про обрання · '+e(p.mandate.elected):'Виборчі дані не зіставлено'}</small></p>`).join('')}
 <small>Дані про обрання та фракція у протоколі — різні відомості. Склад фракцій дивіться у протоколі.</small></article>
 ${d.budget?finance(d.budget):''}
 ${block('Роз’яснення установ · довідкові матеріали',d.context,x=>makeLinkReference(x))}
 ${block('Хід розгляду',d.timeline,x=>e(x.date?.slice(0,10))+' · '+e(x.title))}
 ${block('Комітети та відповідальні органи',d.committees,x=>e(x.department))}
 ${block('Події підписання · справжність підписів не перевірена',d.signature_events,x=>e(x.date?.slice(0,10))+' · '+e(x.title))}
 ${block('Документи',d.files,x=>makeLink(x.url,x.label||'Файл')+(x.signatures?' · '+makeLink(x.signatures,'Архів підписів'):''))}
 ${block('Пов’язані проєкти',d.linked,x=>billA(x.number,x.title))}
 ${block('Акти зі згадкою в історії змін',d.affected,x=>histA(x)+' · '+e(x.title))}
 ${block('Перевірені редакцією зв’язки',d.references,x=>makeLink(x.url,x.locator)+' · '+e(x.kind)+' · '+e(x.target))}
 ${block('Поправки · початок тексту та рекомендація, звіряйте з PDF',d.amendments,x=>`<b>${makeLink(x.url+'#page='+x.page,'Таблиця '+x.doc+' · с. '+x.page+' · № '+x.amendment)}</b><br>${e(x.proposal)}…<br>${e(x.recommendation)}`)}
 <h2>Голосування · ${d.votes.length}</h2><p class="sub">Питання зі згадкою номера проєкту в порядку денному IX скликання. Перевіряйте повний текст питання. Відсутність запису може бути прогалиною архіву.</p>${d.votes.map(voteRow).join('')}`
}
async function parliamentaryPage(page,a,put){
 const q=a.get('q')||'',offset=Math.max(0,Number(a.get('offset'))||0)
 const more=(size,yes)=>{const u=new URLSearchParams(a);u.set('offset',offset+size);return yes?`<a href="#${page}?${e(u)}">Далі →</a>`:''}
 if(page==='bills'||page==='votes'){
  searchPage(page,q)
  const rows=await v1('parliament?section='+page+'&offset='+offset+'&q='+enc(q)),n=page==='votes'?60:25
  return put('<a href="#parliament">Рішення та видатки →</a>'+(rows.map(page==='votes'?voteRow:billRow).join('')||nothing)+more(n,rows.length===n))
 }
 if(page==='parliament'||page==='sources'){
  const c=await v1('coverage'),s=c.summary
  let top=`<section class="grid"><article><div class="kicker">IX скликання</div><h2><a href="#bills">${count(s.bills)} карток</a></h2>${count(s.amendments)} записів про поправки</article>
  <article><div class="kicker">${e(s.first_day)} — ${e(s.last_day)}</div><h2><a href="#votes">${count(s.votes)} голосувань</a></h2>${count(s.choices)} позицій у протоколах</article>
  <article><div class="kicker">Частковий архів</div><h2><a href="#acts">${count(s.acts)} актів</a></h2><a href="#sources">Джерела та розбіжності →</a></article></section>`
  if(page==='sources'){
   const qs=new URLSearchParams({release:a.get('release')||c.release})
   if(a.has('before'))qs.set('before',a.get('before'))
   const [syn,log]=await Promise.all([v1('freshness'),v1('ballot-revisions?'+qs)])
   const moreLog=log.next_before?'<p><a href="#sources?before='+enc(log.next_before)+'&amp;release='+enc(log.release)+'">Попередні записи журналу →</a></p>':''
   return put(top+renderSync(syn)+renderRevisions(log.rows)+moreLog+`<p>Контрольний код наборів · ${e(c.release)}. Дата запису про редакцію не гарантує наявності тексту. Довідкові ресурси не є автоматичним імпортом.</p>`+
   block('Лише підсумки джерела · поіменні дані не пройшли перевірку',c.withheld,x=>e(x.event)+' · '+e(JSON.stringify(x.summary)))+
   block('Розбіжності',c.issues,x=>e([x.section,x.ref,x.reason].join(' · ')))+
   block('Завантажені набори',c.batches,x=>e(x.bundle)+' · '+e(date(x.published))+' · '+e(JSON.stringify(x.manifest.stats)))+
   block('Походження файлів',Object.entries(c.receipts),([k,x])=>makeLink(x.url,k)+' · '+e(x.status)+' · '+e(x.digest))+
   Object.entries(c.registers).map(([k,x])=>`<article><small>${e(k)} · ${e(x.status)}</small><h3>${makeLinkReference(x)}</h3>${e(x.note)}</article>`).join(''))
  }
  const alerts=await v1('alerts?offset='+offset)
  return put(top+`<article><h2>Простежити рішення</h2><p>${billA('8313','Відпустки')} · автори, поправки й поіменні голосування</p><p>${billA('14000','Державний бюджет')} · ${billA('14208','Кошторис Верховної Ради')}</p><a href="#requests">Мої звернення →</a></article>
  <h2>Теми для перевірки</h2><p class="sub">Збіги за ключовими словами серед реєстрацій за 30 днів до останньої дати в архіві. Це не підтвердження майбутнього голосування.</p>`+alerts.map(billRow).join('')+more(60,alerts.length>0))
 }
 if(page==='case')return put(renderDossier(await v1('bills/'+enc(a.get('n'))+'/timeline')))

 if(page==='roll'){
  const id=Number(a.get('id')),params=new URLSearchParams(a)
  params.set('limit','100')
  const d=await v1('votes/'+id+'/ballots?'+params)
  a.set('release',d.release)
  function select(name,label,options){
   return `<select name="${name}" aria-label="${label}"><option value="">${label}</option>${Object.entries(options).map(([k,t])=>`<option value="${e(k)}" ${k===a.get(name)?'selected':''}>${e(t)}</option>`).join('')}</select>`
  }
  put(`<article>${e(d.voted)} · ${e(scopes[d.scope])}<h3>${e(d.title)}</h3><p>${tally(d)}</p>
  <div class="line">${makeLink(d.url,'Протокол ВРУ')} ${d.bill?billA(d.bill,'До проєкту'):''}</div></article>
  <p class="sub">${d.html_total?'Збіг ідентифікатора й позиції з HTML-протоколом · '+d.checked_rows+' з '+d.html_total+' записів. Розбіжності у фракціях · '+d.faction_disagreements+'. Для зіставлених позицій показано фракцію з HTML-протоколу.':'Звірено суми в архіві. Окремий HTML-протокол не завантажено. Архівна фракція може відрізнятися від фракції на дату події.'}</p>
  ${block('Позиції за фракціями',Object.entries(d.by_group),([g,v])=>e(d.groups[g])+'<br>'+e(Object.entries(v).map(([k,n])=>choices[k]+' '+n).join(' · ')))}
  ${renderRevisions(d.revisions)}
  <p class="line"><a href="/v1/export/votes/${id}?safe=true&amp;release=${enc(d.release)}">Таблиці для перегляду · ZIP</a><a href="/v1/export/votes/${id}?release=${enc(d.release)}">Повний протокол · CSV для обробки</a></p><form class="line" id="filter">${select('choice','Усі позиції',choices)}${select('group','Усі фракції',d.groups)}
  <input name="member" aria-label="Депутат" value="${e(a.get('member'))}" placeholder="Прізвище"><button>Застосувати</button></form>
  <h3>Знайдено · ${count(d.matched)}</h3><article>${d.rows.map(r=>`<div class="rollrow"><b>${memberA(r)}</b><span>${e(choices[r.choice])}</span><small>${e(r.faction)}${r.group_basis==='archive_unverified'?' · на дату голосування не підтверджено':r.group!==r.archive_group?' · архів вказує іншу фракцію':''}</small></div>`).join('')||nothing}</article>`+more(100,offset+100<d.matched))
  if($('#filter'))$('#filter').onsubmit=ev=>{ev.preventDefault();location.hash='roll?id='+id+'&'+new URLSearchParams(new FormData(ev.target))}
  return
 }
 if(page==='member'){
  const d=await v1('members/'+enc(a.get('code'))+'/events?offset='+offset)
  return put(`<article><h2>${e(d.mandates[0].name)}</h2>${e(d.mandates[0].elected)}<br><small>Обрання · ${e(d.mandates[0].since_date)}. Архівна фракція без протоколу може не відповідати даті голосування.</small></article>`+
   block('Зіставлені ініціативи · до 100',d.initiatives,r=>billA(r.number,r.title))+
   block('Можливі збіги ПІБ в історії фракцій · потребують перевірки',d.affiliation_candidates,r=>e([r.since,r.until_date,r.faction].join(' · ')))+
   d.events.map(r=>`<article><small>${e(r.voted)} · ${e(r.group)} · ${r.group_basis==="html_protocol"?"протокол":"архів"}</small><h3>${e(choices[r.choice]||'Потрібна перевірка')}</h3>${voteA(r)}</article>`).join('')+more(50,d.events.length===50))
 }
 if(page==='history'){
  const params=new URLSearchParams(a),reg=a.get('reg')
  params.delete('reg')
  hero.innerHTML+=`<form class="line" id="at"><label>Станом на <input type="date" name="as_of" value="${e(a.get('as_of'))}"></label><label>Відомо системі до <input name="known_at" value="${e(a.get('known_at'))}" placeholder="2026-12-31T23:59:59Z"></label><button>Показати</button></form>`
  $('#at').onsubmit=ev=>{ev.preventDefault();const p=new URLSearchParams({reg});for(const [k,v] of new FormData(ev.target))if(v)p.set(k,v);location.hash='history?'+p}
  const d=await v1('acts/'+enc(reg)+'?'+params)
  return put(`<article><h2>${e(d.title||d.reg)}</h2>Редакція ${e(day(d.edition))} · завантажено ${e(date(d.observed))}<p class="warn">${d.missing_later_edition?'Відомо про пізнішу редакцію, текст відсутній. ':''}Дати публікації й редакції не визначають автоматично чинність кожної норми.</p><a href="${doclink(d)}">Відкрити текст</a></article>`+
  block('Роз’яснення установ · довідкові матеріали',d.context,x=>makeLinkReference(x))+
  block('Календар джерела',d.calendar,r=>r.kind==='edition'?e(day(r.code))+' · редакція':e([r.stamp?.slice(0,10),'публікація',r.code,r.info].join(' · ')))+
  block('Перевірені зв’язки',d.links,r=>makeLink(r.url,r.locator)+' · '+e(r.target)+' · '+e(r.interval_state)+' · '+e(r.valid_from))+
  d.sections.map(r=>`<article>${makeLink(r.link,r.anchor||'ВРУ')}<p class="text">${e(r.content)}</p></article>`).join('')+more(50,d.sections.length===50))
 }
 if(page==='requests')return requestsPage(put)
}
async function requestsPage(put){
 const b=(await v1('bills/14000/timeline')).budget
 const saved=await v1('cases')
 const legacy=JSON.parse(localStorage.getItem('oluDrafts')||'[]')
 const remember=x=>prompt('Збережіть код відновлення поза браузером. Він одноразовий. Без коду після виходу доступ втрачено.',x.id+':'+x.recovery)

 const states={draft:'Чернетка',reviewed:'Перевірено',authorised:'Готово до подання',submitted:'Я подав запит',cancelled:'Скасовано',acknowledged:'Отримано підтвердження',answered:'Отримано відповідь',closed:'Закрито'}
 const drafts=await Promise.all(saved.map(x=>v1('cases/'+x.id).catch(()=>null)))
 put(`<p class="warn">Особистий журнал. Система нічого не надсилає. Подання та відповіді позначаєте самостійно. Сеанс діє 30 хв. Записи доступні до 30 днів. Зберігайте код відновлення окремо. Не додавайте особисті дані.</p>
 <div class="line"><button id="recover">Відновити за кодом</button><button id="leave">Вийти з журналу</button>
 ${legacy.length?'<button id="upgrade">Перенести старі записи</button><button id="forgetOld">Забути старі ключі</button>':''}</div>
 <article><h3>Створити з перевірених сум</h3><div class="line">${Object.keys(b.M5).map(k=>`<button data-create="${e(k)}">${e(k)}</button>`).join('')}</div></article>`+
 drafts.map((d,i)=>`<article data-i="${i}">${d?`<h2>${e(d.kind)} · ${states[d.state]}</h2>${d.current?'':'<p class="warn">Дані змінилися. Створіть нову чернетку.</p>'}
 <p class="text">${e(d.text)}</p>${block('Журнал',d.history,x=>e(date(x.at))+' · '+e(states[x.state])+' '+e(x.ref))}
 <div class="line"><input maxlength="120" placeholder="Позначка документа" aria-label="Позначка документа">${d.allowed.map(k=>`<button data-action="${e(k)}">${e(states[k])}</button>`).join('')}</div>`:'Запис недоступний'}
 <p><button class="alt" data-action="remove">${d?'Видалити запис':'Оновити список'}</button></p></article>`).join(''))
 const restore=async(id,key)=>{
  try{
   const x=await v1('cases/'+enc(id)+'/recover','POST',{key})
   remember(x)
   return true
  }catch(err){alert(err.message);return false}
 }
 content.querySelector('#recover').onclick=async()=>{
  const code=prompt('Одноразовий код відновлення')
  if(code&&await restore(...code.trim().split(':')))await route()
 }
 content.querySelector('#leave').onclick=async()=>{
  if(confirm('Після виходу знадобиться код відновлення. Вийти?')){
   await v1('cases','DELETE')
   await route()
  }
 }
 if(legacy.length){
  content.querySelector('#upgrade').onclick=async()=>{
   for(const old of legacy){
    if(!await restore(old.id,old.key))return
   }
   localStorage.removeItem('oluDrafts')
   await route()
  }
  content.querySelector('#forgetOld').onclick=()=>{if(confirm('Забути старі ключі без перенесення?')){localStorage.removeItem('oluDrafts');route()}}
 }
 for(const el of content.querySelectorAll('button[data-action],button[data-create]'))el.onclick=async()=>{
  el.disabled=true
  try{
   if(el.dataset.create)remember(await v1('cases','POST',{release:b.release,kind:el.dataset.create}))
   else{
    const box=el.closest('article'),i=Number(box.dataset.i),x=saved[i],d=drafts[i],action=el.dataset.action
    if(action==='remove'){
     if(!confirm('Видалення незворотне. Продовжити?'))return
     if(d)await v1('cases/'+x.id,'DELETE')
     saved.splice(i,1)
    }else await v1('cases/'+x.id,'POST',{action,revision:d.revision,reference:box.querySelector('input').value})
   }

   await route()
  }catch(x){alert(x.message)}finally{el.disabled=false}
 }
}

function makeLinkReference(x){
 return /^https:\/\/([a-z0-9-]+\.)*(gov\.ua|w3\.org|nist\.gov)\//i.test(x.url)?'<a rel="noopener" target="_blank" href="'+e(x.url)+'">'+e(x.title)+' ↗</a>':e(x.title)
}

// Synchronization timestamps reflect local checks. They do not prove legal validity.
function renderSync(s){
 const modes={online:'Оновлення ввімкнено',offline:'Локальний архів',stopped:'Завантажувач зупинено',unknown:'Режим не встановлено'}
 const states={pending:'Немає успішної перевірки',recent:'У межах інтервалу',stale:'Перевірка прострочена',degraded:'Помилка оновлення',invalid:'Некоректна дата',stalled:'Завдання затримується'}
 return '<section aria-label="Стан синхронізації"><article><div class="kicker">Стан синхронізації</div><h2>'+e(modes[s.mode])+'</h2>'+
 '<p>Час останньої успішної перевірки показує, коли система отримала дані. Чинність конкретної норми перевіряйте в першоджерелі.</p>'+
 s.feeds.map(x=>'<div class="syncrow"><div><b>'+e(x.label)+'</b><br><small>'+e(x.running?'Перевірка триває · ':'')+e(states[x.state])+(x.degraded_sources.length?' · '+e(x.degraded_sources.join(', ')):'')+'</small></div><div>'+e(date(x.last_success))+'<br><small>Поріг · '+e(x.threshold_hours)+' год</small></div></div>').join('')+'</article></section>'
}
function revisionCard(r){
 const names={amended:'Зміна протоколу',withheld:'Поіменні дані на перевірці',restored:'Протокол знову доступний',removed:'Зник з нового набору'}
 const pos=x=>x?e(choices[x.choice]||x.choice)+' · група '+e(x.archive_group):'—'
 const totals=x=>x?e(x.yes??x.for??'—'):'—'
 const d=r.detail
 const comparable=d.positions.filter(x=>x.before&&x.after)
 const different=comparable.filter(x=>x.before.choice!==x.after.choice).length
 const groups=comparable.filter(x=>x.before.archive_group!==x.after.archive_group).length
 const roster=d.positions.length-comparable.length
 const explanation=r.change!=='amended'?'':(groups>0&&!different&&!roster&&JSON.stringify(d.before)===JSON.stringify(d.after)
  ?'<p class="warn">Змінилися лише коди груп у джерелі. Позиції депутатів і підсумки голосування не змінилися.</p>'
  :'<p>Змінені позиції · '+count(different)+' · зміни коду групи · '+count(groups)+' · додано або вилучено записів · '+count(roster)+'</p>')
 const item=r.change==='removed'||r.change==='withheld'?'№ '+e(r.event):voteA(r)
 return '<article><div class="kicker">'+e(date(r.observed))+'</div><h3>'+item+' · '+e(names[r.change])+'</h3>'+
 '<p>За · '+totals(d.before)+' → '+totals(d.after)+'</p>'+explanation+
 block('Зміни за архівним ідентифікатором',d.positions,x=>'ID '+e(x.archive_id)+' · '+pos(x.before)+' → '+pos(x.after))+
 '<small>Джерела · <a href="/v1/evidence/'+enc(r.prior_receipt)+'">попередній файл</a> → <a href="/v1/evidence/'+enc(r.next_receipt)+'">новий файл</a></small></article>'
}
function renderRevisions(rows){
 return '<section aria-label="Історія протоколів"><h2>Зміни протоколів</h2><p class="sub">Порівняння завантажених наборів з моменту підключення журналу. Зміна запису в архіві не означає повторне голосування.</p>'+
 (rows.length?rows.map(revisionCard).join(''):'<p>У журналі ще немає змін для цієї вибірки. Раніші виправлення могли не потрапити до нього.</p>')+'</section>'
}
