const $=q=>document.querySelector(q), hero=$('#hero'), content=$('#content')
const e=s=>String(s??'').replace(/[<>&"']/g,x=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&#39;'}[x]))
const date=s=>s?new Date(s).toLocaleString('uk-UA'):'—'
const day=s=>String(s||'').replace(/^(\d{4})(\d\d)(\d\d)$/,'$3.$2.$1')
const enc=encodeURIComponent
const makeLink=(url,label)=>/^https:\/\/([a-z0-9-]+\.)*rada\.gov\.ua\//i.test(url)?`<a rel="noopener" target="_blank" href="${e(url)}">${e(label)} ↗</a>`:e(label)
let run=0, pinned=null, statusData, watch=JSON.parse(localStorage.watch||'[]')
const titles={ask:'Що каже закон?',acts:'Законодавство України',bills:'Рух законопроєктів',votes:'Поіменні голосування',feed:'Стрічка змін',data:'Охоплення і якість даних',doc:'Текст документа'}
const examples=['Що гарантує стаття 57 Конституції України?','Яка тривалість щорічної основної відпустки?','Як подати запит на публічну інформацію?']
const nothing='<p class="warn">Збігів у завантажених матеріалах немає. Перевірте запит і стан джерел.</p>'
async function api(url,data){
 const r=await fetch('/api/'+url,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})
 if(!r.ok){const d=await r.json().catch(()=>({})); throw Error(typeof d.detail=='string'?d.detail:'Не вдалося завантажити дані • '+r.status)}
 return r.json()
}
function doclink(r){return '#doc?reg='+enc(r.reg)+(r.sha?'&sha='+enc(r.sha):'')+(r.article?'&article='+enc(r.article):'')}
function follow(ref){return `<button type="button" class="alt" data-watch="${e(ref)}">${watch.includes(ref)?'✓ Відстежую':'Відстежувати'}</button>`}
function flag(r){return `<button class="alt" data-pin="${e(JSON.stringify({reg:r.reg,seq:r.seq,sha:r.sha}))}">Повідомити про помилку</button>`}
function evidence(r,i){return `<details><summary>[${i+1}] ${e(r.title)} ${r.article?' · ст. '+e(r.article):''}<br><small>${e(r.reg)} · ред. ${day(r.edition)} ${r.stale?' · оновлення потрібне':''}</small></summary><p class="text">${e(r.content)}</p><div class="line">${makeLink(r.link,'Джерело')}<a href="${doclink(r)}">Відкрити акт</a>${flag(r)}</div></details>`}
async function status(){
 const s=statusData=await api('status')
 $('#health').textContent=`${s.indexed.toLocaleString('uk-UA')} текстів · ${s.jobs.bulk?'реєстр ВРУ':'стартовий набір'}`
 const events=await api('changes?since='+(Number(localStorage.seen)||0))
 $('#badge').textContent=events.filter(x=>watch.includes(x.ref)&&x.id>Number(localStorage.seen||0)).length||''
 return s
}
function searchPage(page,q){
 hero.innerHTML+=`<form class="line"><input id="query" aria-label="Пошук" placeholder="${page=='acts'?'Назва або номер акта':'Номер чи ключове слово'}" maxlength="100" value="${e(q)}"><button>Знайти</button></form>`
 $('#hero form').onsubmit=ev=>{ev.preventDefault();location.hash=page+'?q='+enc($('#query').value)}
}
function err(x){content.innerHTML=`<p class="error">${e(x.message)}</p>`}
async function route(){
 const id=++run, [page,params]=(location.hash.slice(1)||'ask').split('?'), a=new URLSearchParams(params),q=a.get('q')||'',offset=Number(a.get('offset'))||0
 const put=s=>{if(id===run)content.innerHTML=s}
 const next=(n,more)=>{a.set('offset',String(offset+n));return more?`<a href="#${page}?${a}">Далі →</a>`:''}
 window.scrollTo(0,0)
 document.querySelectorAll('nav a').forEach(x=>x.classList.toggle('on',x.hash=='#'+page))
 hero.innerHTML=`<span class="kicker">Open Law Ukraine / 04</span><h1>${e(titles[page])}</h1>`
 put('<p>Завантаження…</p>')
 if(page==='ask'){
  hero.innerHTML+=`<p class="intro">Запитайте українською. Перевірте відповідь за текстом статті та відкрийте першоджерело.</p><form class="panel"><textarea id="question" minlength="3" maxlength="550" required placeholder="Наприклад, скільки триває щорічна основна відпустка?" aria-label="Ваше питання"></textarea><div class="line end"><input id="scope" placeholder="Код акта, якщо відомий" aria-label="Код акта" maxlength="50" value="${e(a.get('reg'))}"><button>Знайти відповідь →</button></div><p class="sub">Не вводьте персональні дані. Запити не записуються в історію.</p></form><div class="line">${examples.map(x=>`<button class="alt" data-example="${e(x)}">${e(x)}</button>`).join('')}</div>`
  put('<article><h3>Як читати відповідь</h3>Кожне джерело відкривається окремо. Перевіряйте дату редакції та обмеження спеціальних законів. Автоматичне пояснення може містити помилки. <a href="#data">Переглянути охоплення →</a></article>')
  $('#hero form').onsubmit=async ev=>{
    ev.preventDefault();const btn=$('#hero form button');btn.disabled=true;put('<p>Зіставляємо норми та перевіряємо джерела…</p>')
    try{
     const r=await api('ask',{q:$('#question').value,reg:$('#scope').value.trim().toLowerCase()})
     const mode={insufficient:'Недостатньо даних',extract:'Цитата з документа',local_model:'ШІ · неперевірене пояснення',review:'Потрібна перевірка',reviewed:'Перевірено редакцією'}[r.mode]
     put(`<article><div class="kicker">${mode} ${r.citation?'['+r.citation+']':''}</div><h3>${e(r.text)}</h3>${r.quote?'<blockquote>'+e(r.quote)+'</blockquote>':''}<div class="warn">${e(r.notice)}</div></article>`+r.evidence.map(evidence).join(''))
    }catch(x){if(id===run)err(x)}finally{btn.disabled=false}
  };return
 }
 if(['acts','bills','votes'].includes(page)){
  searchPage(page,q)
  const rows=await api((page=='bills'?'records':page)+'?q='+enc(q)+'&offset='+offset)
  if(page=='acts')put(rows.map(r=>`<article><small>${e(r.reg)} · Редакція ${day(r.edition)} · ${r.active&&r.searchable?'в індексі':'архів або інший статус'}</small><h3><a href="${doclink(r)}">${e(r.title)}</a></h3>${follow(r.reg)}</article>`).join('')+next(40,rows.length===40)||nothing)
  if(page==='acts'&&q.trim().length>=2&&!offset){
   const pending=await api('catalogue?q='+enc(q))
   if(id===run&&pending.length)content.insertAdjacentHTML('beforeend','<h2>Ще без завантаженого тексту</h2><p>Загальний каталог ВРУ. Ці документи ще не використовуються у відповідях.</p>'+pending.map(r=>`<article><small>${e(r.reg)} · ${r.problem?'Очікує повторної спроби':'Джерело доступне за посиланням'}</small><h3>${e(r.title)}</h3><div class="line">${makeLink(r.link,'Відкрити у ВРУ')} ${r.available?`<button data-request="${e(r.reg)}" class="alt">Прискорити завантаження</button>`:''}</div></article>`).join(''))
  }
  if(page=='bills')put('<p>Фіксуємо етапи та ініціаторів із карток ВРУ. Фракція учасника голосування не встановлює авторство. Подія підписання не підтверджує особу підписанта без документа.</p>'+(rows.map(({data:r})=>`<details><summary><small>${e(r.registered)} · ${e(r.number||r.kind)} · ${e(r.stage)}</small><br>${e(r.title)}</summary>${Object.entries(r.fields||{}).map(([k,v])=>`<p><b>${e(k)}</b><br>${e(v)}</p>`).join('')}${(r.timeline||[]).map(x=>'<p>'+e(x)+'</p>').join('')}${(r.files||[]).map(f=>makeLink(f.url,f.title)+'<br>').join('')}<div class="line">${makeLink(r.url,'Картка ВРУ')}${follow(r.key)}<a href="#votes?q=${enc(r.number||'')}">Знайти голосування</a></div></details>`).join('')||nothing)+next(60,rows.length===60))
  if(page=='votes')put((statusData?.jobs?.task_vote_list?.last_ok&&!statusData?.jobs?.task_vote_list?.error?'':'<p class="warn">Оновлення списку голосувань не підтверджено. Показано збережені протоколи. Перевірте дату кожного голосування.</p>')+'<p>Оберіть голосування для перевірки поіменних результатів. Голос за документ у цілому не є окремим голосом за кожне положення.</p>'+(rows.map(r=>`<article><small>${e(r.voted)}</small><h3>${e(r.question)}</h3><div class="line">${Object.entries(r.totals).map(([k,v])=>`<span class="tag">${choices[k]} ${v}</span>`).join('')}<button data-vote="${e(r.key)}">Поіменно</button>${makeLink(r.url,'Протокол')}</div><div class="list"></div></article>`).join('')||nothing)+next(60,rows.length===60))
  return
 }
 if(page==='doc'){
  const d=await api('document?'+a), r=d.act,v=d.edition
  if(id!==run)return
  hero.innerHTML=`<span class="kicker">${e(r.reg)} · Редакція ${day(v.edition)}</span><h1>${e(r.title)}</h1><p>Код статусу ВРУ ${r.status}. Перевірте чинність у джерелі. ${v.sha!==r.current_sha?'Попередня редакція.':''}</p><div class="line">${makeLink(v.source,'Офіційний текст')}${follow(r.reg)}<a href="#ask?reg=${enc(r.reg)}">Запитати про акт</a> <a href="#doc?reg=${enc(r.reg)}&sha=${v.sha}">Весь текст</a></div><details><summary>Збережені редакції й публікації</summary><p>${e(r.meta.publics)}</p>${d.versions.map(x=>`<p><a href="#doc?reg=${enc(r.reg)}&sha=${x.sha}">${day(x.edition)} · ${x.sha.slice(0,12)}</a> ${v.sha!==x.sha?`<button data-compare="${x.sha}" class="alt">Порівняти з відкритою</button>`:''}</p>`).join('')}<pre hidden id="comparison"></pre></details>`
  if(d.signatures.length)hero.insertAdjacentHTML('beforeend',`<article><div class="kicker">Підпис у тексті акта</div>${d.signatures.map(s=>'<p>'+e(s)+'</p>').join('')}<small>Реквізити первісного акта з оприлюдненого тексту. Електронний підпис не перевірявся. Окремі зміни можуть мати інших підписантів.</small></article>`)
  const amendments=(r.meta.history||'').split('|').flatMap(x=>{const [when,kind,refs]=x.split(':');return /^\d{8}$/.test(when)&&refs?refs.split(',').filter(k=>/^[а-яієїґa-z0-9_/-]+$/i.test(k)).map(k=>[when,k]):[]}).reverse()
  if(amendments.length)hero.insertAdjacentHTML('beforeend',`<details><summary>Пов’язані акти в історії останньої картки · ${amendments.length}</summary>${amendments.map(([t,k])=>`<p>${day(t)} · ${makeLink('https://zakon.rada.gov.ua/laws/show/'+enc(k).replaceAll('%2F','/'),k)} · <a href="#acts?q=${enc(k)}">Пошук у базі</a></p>`).join('')}</details>`)
  put(d.rows.map(x=>`<article><small>`+makeLink(x.link,'ВРУ · '+(x.article?'ст. '+x.article:'п. '+x.seq))+`</small><p class="text">${e(x.content)}</p>${flag({...x,reg:r.reg,sha:v.sha})}</article>`).join('')+next(30,d.more)||nothing)
  document.querySelectorAll('[data-compare]').forEach(b=>b.onclick=async()=>{try{const c=await api(`diff?reg=${enc(r.reg)}&before=${b.dataset.compare}&after=${v.sha}`);$('#comparison').hidden=false;$('#comparison').textContent=c.diff.join('\n')}catch(x){err(x)}})
  return
 }

 if(page==='feed'){
  const rows=await api('changes?ref='+enc(a.get('ref')||''))
  const buttons=`<div class="line"><a href="#feed">Усі записи</a>${watch.map(k=>`<a class="tag" href="#feed?ref=${enc(k)}">${e(k)}</a>`).join('')}</div>`
  if(rows.length&&!a.get('ref')){localStorage.seen=rows[0].id;$('#badge').textContent=''}
  put(buttons+'<p class="sub">Останні 100 подій у цій базі. Дата фіксації може відрізнятися від дати юридичної дії. Підписки діють у цьому браузері.</p>'+(rows.map(x=>`<article><small>${date(x.recorded)} · ${e(x.kind)} · ${e(x.ref)}</small><h3>${e(x.detail.title||x.ref)}</h3><div class="line">${follow(x.ref)} <a href="${x.kind==='vote'?'#votes':x.ref.startsWith('bill-')||x.kind==='record'?'#bills?q='+enc(x.detail.number||''):doclink({reg:x.ref})}">Відкрити →</a></div></article>`).join('')||nothing));return
 }
 const s=await status(), j=s.jobs
 put(`<div class="grid">${[['Текстів у базі',s.indexed],['Доступно помічнику',s.eligible],['У черзі',s.pending],['Повторні спроби',s.errors],['Зібрано карток',s.records],['Голосувань',s.votes]].map(([k,v])=>`<article><div class="big">${v}</div>${k}</article>`).join('')}</div><p class="warn">Охоплення часткове. Ідентифіковано ${s.discovered} записів загального каталогу з ${j.catalogue?.total||'невідомої кількості'}. Реєстр включає різні типи документів. Для автоматичного пошуку використовуємо код статусу 5 і редакції без майбутньої дати. Це технічний фільтр.</p><article><h3>Джерела Верховної Ради</h3><p>Первинні акти · ${j.bulk?date(j.bulk.updated):'початковий набір із шести документів'} · без відповідної картки ${j.bulk?.unmapped?.length||0}</p><p>Бюджет і проєкти · ${j.monitor?.archived?'архів':'збір даних'} · ${date(j.monitor?.checked)} · голосування ${e(j.monitor?.vote)}</p><p>${makeLink('https://data.rada.gov.ua/laws/main/a','Загальний каталог')} · ${makeLink('https://itd.rada.gov.ua/billinfo/Bills/Period','Реєстрація')} · ${makeLink('https://meeting.rada.gov.ua/work/main/voting','Голосування')}</p><p>Налаштована модель · ${e(s.model||'пошук із цитатами')}. Режим кожної відповіді позначено окремо.</p></article>${Object.entries(j).filter(([k])=>k.startsWith('task_')).map(([k,x])=>`<div class="row"><b>${e(k.slice(5))}</b><span>Останній успіх · ${date(x.last_ok)}</span><span class="alert">${e(x.error||(x.running?'В роботі':'OK'))}</span></div>`).join('')}<p><a href="/api/status">Технічний звіт JSON</a> · <a href="/docs">API</a></p>`)
}
const choices={for:'За',against:'Проти',abstain:'Утримались',novote:'Не голосували',absent:'Відсутні'}
document.addEventListener('click',async ev=>{
 const b=ev.target.closest('button');if(!b)return
 const d=b.dataset
 if(d.request){
  b.disabled=true
  try{const r=await api('prioritize?reg='+enc(d.request),{});b.textContent=r.state=='indexed'?'Уже завантажено':'У черзі на перевірку'}catch(x){b.textContent=x.message;b.disabled=false}
 }
 if(d.example){$('#question').value=d.example;$('#hero form').requestSubmit()}
 if(d.watch){
  watch=watch.includes(d.watch)?watch.filter(k=>k!==d.watch):[...watch,d.watch]
  localStorage.watch=JSON.stringify(watch);b.textContent=watch.includes(d.watch)?'✓ Відстежую':'Відстежувати'
 }
 if(d.vote){
  try{
   const v=await api('vote?key='+enc(d.vote)),root=b.closest('article').querySelector('.list')
   root.innerHTML='<p><input placeholder="Прізвище або фракція" aria-label="Фільтр поіменних голосів"></p><div></div>'
   const redraw=()=>{const q=root.querySelector('input').value.toLowerCase();root.querySelector('div').innerHTML=v.rows.filter(r=>(r.name+' '+v.groups[r.group]).toLowerCase().includes(q)).map(r=>`<div class="row"><b>${e(r.name)}</b><small>${e(v.groups[r.group])}</small><span>${choices[r.choice]}</span></div>`).join('')||nothing}
   root.querySelector('input').oninput=redraw;redraw()
  }catch(x){err(x)}
 }
 if(d.pin){pinned=JSON.parse(d.pin);$('#report').showModal()}
})
$('#cancel').onclick=()=>$('#report').close()
$('#correction').onsubmit=async ev=>{
 ev.preventDefault();const note=$('#correction textarea')
 try{const r=await api('correction',{...pinned,note:note.value});$('#report').close();note.value='';alert('Номер звернення '+r.id)}catch(x){alert(x.message)}
}
const load=()=>route().catch(err)
window.onhashchange=load;load()
status().catch(()=>$('#health').textContent='База недоступна')
setInterval(()=>status().catch(()=>$('#health').textContent='Немає зв’язку'),60000)

