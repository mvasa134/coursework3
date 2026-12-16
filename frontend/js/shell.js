const PAGES={
  dashboard:{t:'Огляд системи',icon:'dashboard',fn:async()=>{await dashboard();return dashboard}},
  map:{t:'Карта світильників',icon:'map',fn:()=>map()},
  scenarios:{t:'Сценарії димування',icon:'wave',fn:()=>scenarios(),gate:()=>true},
  energy:{t:'Економія енергії',icon:'leaf',fn:async()=>{await energy();return energy},gate:isAnalyst},
  reports:{t:'Звіти',icon:'file',fn:()=>reports(),gate:isAnalyst},
  users:{t:'Користувачі',icon:'users',fn:()=>usersPage(),gate:isAdmin},
  profile:{t:'Мій профіль',icon:'user',fn:async()=>{await profile();return null}}
};
const GATES={
  audit:isAdmin,thresholds:isAdmin,
  workorders:()=>isDispatcher()||isEngineer()
};
const NAV=[
  ['grp','Моніторинг'],['dashboard'],['map'],['luminaires'],['incidents'],['workorders'],
  ['grp','Обладнання'],['zones'],['controllers'],['sensors'],['sensorevents'],['telemetry'],['commands'],
  ['grp','Автоматизація й аналітика'],['scenarios'],['thresholds'],['energy'],['reports'],
  ['grp','Адміністрування'],['users'],['notifications'],['audit']
];
const pageMeta=k=>PAGES[k]||R[k]||null;
const allowed=k=>{const g=PAGES[k]?.gate||GATES[k];return !g||g()};
const crumbOf=k=>{let g='';for(const [x,l] of NAV){if(x==='grp')g=l;else if(x===k)return g}return ''};

function buildNav(){
  let html='',pendingGrp=null;
  for(const [k,l] of NAV){
    if(k==='grp'){pendingGrp=l;continue}
    if(!allowed(k)||!pageMeta(k))continue;
    if(pendingGrp){html+=`<div class="nav-grp">${esc(pendingGrp)}</div>`;pendingGrp=null}
    const m=pageMeta(k);
    html+=`<a href="#${k}" data-k="${k}" title="${esc(m.t)}">${icon(m.icon||'list')}<span class="nav-label">${esc(m.t)}</span></a>`;
  }
  $('#nav').innerHTML=html;
  $('#sideUser').innerHTML=`${avatar(me)}<div class="who"><b>${esc(me.full_name)}</b><small>${esc(roleName())}</small></div>`;
  $('#userBtn').innerHTML=avatar(me);
  $('#userMenu').innerHTML=`<div class="menu-head"><b>${esc(me.full_name)}</b><small>${esc(me.login)} · ${esc(roleName())}</small></div>
    <a href="#profile">${icon('user')}Мій профіль</a>
    ${isAdmin()?`<a href="#users">${icon('users')}Користувачі</a>`:''}
    <button id="menuTheme">${icon(document.documentElement.dataset.theme==='dark'?'sun':'moon')}Змінити тему</button>
    <button id="kbHelp">${icon('info')}Гарячі клавіші</button>
    <button class="danger" id="outBtn">${icon('logout')}Вийти</button>`;
  bindMenu($('#userBtn'),$('#userMenu'));
  $('#outBtn').onclick=async()=>{if(await confirmDialog({title:'Вийти із системи?',message:'Поточний сеанс буде завершено.',confirmText:'Вийти'}))logout()};
  $('#kbHelp').onclick=showShortcuts;
  $('#menuTheme').onclick=()=>{$('#userMenu').classList.remove('open');toggleTheme()};
  $$('#userMenu a').forEach(a=>a.addEventListener('click',()=>$('#userMenu').classList.remove('open')));
  updateNavBadges();
}

function setBadge(k,n,cls=''){
  const a=$(`#nav a[data-k="${k}"]`);if(!a)return;
  let b=a.querySelector('.nav-badge');
  if(n>0){if(!b){b=document.createElement('span');b.className='nav-badge '+cls;a.appendChild(b)}b.textContent=n>99?'99+':n}
  else if(b)b.remove();
}
async function updateNavBadges(){
  const [inc,wo]=await Promise.allSettled([
    api('/incidents/stats/summary'),
    isDispatcher()?api('/work-orders',{q:{status:'new',page_size:1}}):isEngineer()?api('/work-orders/my',{q:{status:'assigned',page_size:1}}):Promise.reject()
  ]);
  if(inc.status==='fulfilled'){
    const n=inc.value.total_open||0;setBadge('incidents',n);
    const bell=$('#bellBtn');bell.innerHTML=icon('bell')+(n?`<span class="dot">${n>99?'99+':n}</span>`:'');
    bell.title=n?`Відкритих аварій: ${n}`:'Відкритих аварій немає';
  }
  if(wo.status==='fulfilled')setBadge('workorders',wo.value.total||0,'warn');
}

async function checkHealth(){
  const b=$('#healthBadge');
  try{
    const h=await api('/health',{rawUrl:true});
    const ok=h.database&&h.mqtt;
    b.className='status-pill '+(ok?'ok':h.database?'warn':'bad');
    b.querySelector('span').textContent=ok?'Онлайн':h.database?'MQTT вимкнено':'БД недоступна';
    b.title=`База даних: ${h.database?'OK':'помилка'} · MQTT: ${h.mqtt?'підключено':'немає'}`;
  }catch{
    b.className='status-pill bad';b.querySelector('span').textContent='Сервер недоступний';b.title='API не відповідає';
  }
}

let currentRefresh=null,routeSeq=0;
async function route(){
  const hash=location.hash||'';
  if(hash.startsWith('#/')){
    const [,view,arg]=hash.slice(2).match(/^([^/]*)\/?(.*)$/)||[];
    if(view==='login'&&tok&&me){location.hash='#dashboard';return}
    return showAuth(view||'login',decodeURIComponent(arg||''));
  }
  if(!tok)return showAuth('login');
  if(!me)return start();
  $('#auth').hidden=true;$('#auth').innerHTML='';$('#app').hidden=false;
  let [k,deep]=(hash.slice(1)||'dashboard').split('/');
  if(k==='work-orders')k='workorders';
  if(!pageMeta(k)||!allowed(k)){if(k!=='dashboard')toast('Сторінку не знайдено або доступ обмежено','info');location.replace('#dashboard');k='dashboard'}
  const seq=++routeSeq;
  const m=pageMeta(k);
  $$('#nav a[data-k]').forEach(a=>{const on=a.dataset.k===k;a.classList.toggle('on',on);if(on)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')});
  $('#title').textContent=m.t;
  $('#crumb').textContent=crumbOf(k)||(k==='profile'?'Обліковий запис':'');
  document.title=`${m.t} — Вуличне освітлення`;
  document.body.classList.remove('side-open');
  closeModal();
  currentRefresh=null;
  $('#view').innerHTML='';
  $('#view').scrollTop=0;window.scrollTo(0,0);
  try{
    const r=PAGES[k]?await PAGES[k].fn():await list(k);
    if(seq===routeSeq)currentRefresh=typeof r==='function'?r:null;
    if(deep&&seq===routeSeq){
      history.replaceState(null,'','#'+k);
      if(k==='incidents'&&/^\d+$/.test(deep))openIncidentCard(+deep);
      if(k==='workorders'&&/^\d+$/.test(deep))openWorkOrderCard(+deep);
    }
  }catch(e){
    if(seq===routeSeq)$('#view').innerHTML=`<div class="card">${emptyState('alert','Не вдалося відкрити сторінку',e.message,`<button class="btn" onclick="route()">${icon('refresh')}Спробувати ще раз</button>`)}</div>`;
  }
}
window.addEventListener('hashchange',route);

function setAuto(on){
  clearInterval(autoTimer);autoTimer=null;
  prefs.set('autoRefresh',on);
  const b=$('#autoRefBtn');b.classList.toggle('primary',on);b.classList.toggle('ghost',!on);
  b.title=on?'Автооновлення увімкнено (кожні 15 с)':'Автооновлення вимкнено';
  b.innerHTML=icon('refresh');
  if(on)autoTimer=setInterval(()=>{
    if(document.hidden||!me)return;
    if(modalOpen()||!$('#confirm').hidden||$('.menu.open'))return;
    const a=document.activeElement;
    if(a&&$('#view').contains(a)&&/INPUT|SELECT|TEXTAREA/.test(a.tagName))return;
    if(currentRefresh)currentRefresh();
    updateNavBadges();checkHealth();
  },15000);
}
function stopAuto(){clearInterval(autoTimer);autoTimer=null}

function applyTheme(t){
  document.documentElement.dataset.theme=t;prefs.set('theme',t);
  const b=$('#themeBtn');if(b)b.innerHTML=icon(t==='dark'?'sun':'moon');
  const at=$('.theme-toggle');if(at)at.innerHTML=icon(t==='dark'?'sun':'moon');
}
function toggleTheme(){applyTheme(document.documentElement.dataset.theme==='dark'?'light':'dark')}

function setCollapsed(c){
  document.documentElement.classList.remove('pre-collapsed');
  document.body.classList.toggle('side-collapsed',c);prefs.set('sideCollapsed',c);
  $('#collapseBtn').innerHTML=`${icon('chevronLeft')}<span>Згорнути меню</span>`;
  $('#collapseBtn').title=c?'Розгорнути меню':'Згорнути меню';
}

async function openQuickSearch(){
  if(!me)return;
  openModal('Пошук по мережі',`
    <input id="qsInput" class="qs-input" type="search" placeholder="Вулиця, серійний № ШУВО, № світильника або сторінка…" autocomplete="off" autofocus>
    <div class="qs-list" id="qsResults"></div>
    <div class="small mut" style="margin-top:10px"><kbd>↑</kbd> <kbd>↓</kbd> вибір · <kbd>Enter</kbd> відкрити · <kbd>Esc</kbd> закрити</div>`,async box=>{
    const inp=box.querySelector('#qsInput'),res=box.querySelector('#qsResults');
    let items=[],act=0;
    const pages=NAV.filter(([k])=>k!=='grp'&&allowed(k)&&pageMeta(k)).map(([k])=>({k,...pageMeta(k)}));
    const paint=()=>{res.querySelectorAll('.qs-item').forEach((el,i)=>el.classList.toggle('act',i===act));res.querySelector('.qs-item.act')?.scrollIntoView({block:'nearest'})};
    const render=()=>{
      const q=inp.value.trim().toLowerCase();
      const groups=[];
      const pg=pages.filter(p=>!q||p.t.toLowerCase().includes(q)).slice(0,q?4:8);
      if(pg.length)groups.push(['Сторінки',pg.map(p=>({ic:p.icon,t:p.t,s:crumbOf(p.k),go:()=>{location.hash='#'+p.k}}))]);
      if(q){
        const zs=Object.values(CTX.zones).filter(z=>z.zone_name.toLowerCase().includes(q)||String(z.zone_id)===q).slice(0,5);
        if(zs.length)groups.push(['Вулиці',zs.map(z=>({ic:'road',t:z.zone_name,s:`зона #${z.zone_id} · ${Object.values(CTX.luminaires).filter(l=>l.zone_id===z.zone_id).length} світильників`,b:z.mode!=='normal'?badge('mode',z.mode):'',go:()=>goFilteredList('luminaires',{zone_name:z.zone_name})}))]);
        const cs=Object.values(CTX.controllers).filter(c=>c.serial_number.toLowerCase().includes(q)||String(c.controller_id)===q).slice(0,5);
        if(cs.length)groups.push(['Контролери (ШУВО)',cs.map(c=>({ic:'cpu',t:c.serial_number,s:c.zone_name||CTX.zones[c.zone_id]?.zone_name||'',b:badge('status',c.status),go:()=>goFilteredList('luminaires',{controller_serial:c.serial_number})}))]);
        const ls=Object.values(CTX.luminaires).filter(l=>String(l.luminaire_id)===q.replace('#','')||`${l.zone_name} ${l.position_no}`.toLowerCase().includes(q)).slice(0,6);
        if(ls.length)groups.push(['Світильники',ls.map(l=>({ic:'lamp',t:`${l.zone_name} · поз. ${l.position_no}`,s:`#${l.luminaire_id} · ${l.controller_serial} · ${l.current_brightness_pct}%`,b:badge('state',l.state),go:()=>goMapLuminaire(l.luminaire_id)}))]);
      }
      items=groups.flatMap(g=>g[1]);act=0;
      res.innerHTML=items.length?groups.map(([g,arr])=>`<div class="qs-group">${esc(g)}</div>`+arr.map(it=>`<div class="qs-item" data-i="${items.indexOf(it)}">${icon(it.ic)}<div class="qs-t"><b>${esc(it.t)}</b><small>${esc(it.s||'')}</small></div>${it.b||''}</div>`).join('')).join('')
        :emptyState('search','Нічого не знайдено','Спробуйте назву вулиці, серійний номер ШУВО або номер світильника.');
      res.querySelectorAll('.qs-item').forEach(el=>{el.onclick=()=>pick(+el.dataset.i);el.onmousemove=()=>{if(act!==+el.dataset.i){act=+el.dataset.i;paint()}}});
      paint();
    };
    const pick=i=>{const it=items[i];if(!it)return;closeModal();setTimeout(it.go,0)};
    inp.oninput=render;
    inp.onkeydown=e=>{
      if(e.key==='ArrowDown'){e.preventDefault();act=Math.min(items.length-1,act+1);paint()}
      else if(e.key==='ArrowUp'){e.preventDefault();act=Math.max(0,act-1);paint()}
      else if(e.key==='Enter'){e.preventDefault();pick(act)}
    };
    render();
    syncContext().then(()=>{if(inp.isConnected&&inp.value)render()});
  },{size:'md'});
}

function showShortcuts(){
  $('#userMenu').classList.remove('open');
  openModal('Гарячі клавіші',`<dl class="dl">
    <dt><kbd>Ctrl</kbd> + <kbd>K</kbd></dt><dd>Пошук по мережі та сторінках</dd>
    <dt><kbd>g</kbd> потім <kbd>d</kbd></dt><dd>Огляд системи</dd>
    <dt><kbd>g</kbd> потім <kbd>m</kbd></dt><dd>Карта</dd>
    <dt><kbd>g</kbd> потім <kbd>i</kbd></dt><dd>Аварії</dd>
    <dt><kbd>g</kbd> потім <kbd>l</kbd></dt><dd>Світильники</dd>
    <dt><kbd>r</kbd></dt><dd>Оновити поточну сторінку</dd>
    <dt><kbd>Esc</kbd></dt><dd>Закрити вікно або меню</dd></dl>`,null,{size:'sm'});
}

let gPrefix=0;
window.addEventListener('keydown',e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();if(me&&tok)openQuickSearch();return}
  if(e.key==='Escape'){
    if($$('.menu.open').length){$$('.menu.open').forEach(m=>m.classList.remove('open'));return}
    if(modalOpen()){closeModal();return}
    document.body.classList.remove('side-open');return;
  }
  if(e.key==='Tab'&&modalOpen()){
    const f=$$('#modal button:not([disabled]),#modal input:not([disabled]),#modal select,#modal textarea,#modal a[href]').filter(x=>x.offsetParent);
    if(f.length){const first=f[0],last=f[f.length-1];
      if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus()}
      else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus()}}
  }
  const t=e.target;
  if(!me||e.ctrlKey||e.metaKey||e.altKey||modalOpen()||/INPUT|SELECT|TEXTAREA/.test(t.tagName)||t.isContentEditable)return;
  if(e.key==='g'){gPrefix=Date.now();return}
  if(Date.now()-gPrefix<1200){
    const m={d:'dashboard',m:'map',i:'incidents',l:'luminaires',w:'workorders',e:'energy',s:'scenarios',p:'profile'}[e.key];
    gPrefix=0;if(m&&allowed(m)){location.hash='#'+m;return}
  }
  if(e.key==='r'&&currentRefresh){currentRefresh();toast('Оновлено','info')}
  if(e.key==='?')showShortcuts();
});

let starting=null;
async function start(){
  if(starting)return starting;
  starting=(async()=>{
    try{me=await api('/auth/me')}
    catch(e){
      if(e.status===401||e.status===403){clearTok();me=null;return showAuth('login')}
      showAuth('login');toast(e.message);return;
    }
    $('#auth').hidden=true;$('#auth').innerHTML='';
    $('#app').hidden=false;
    buildNav();
    checkHealth();
    setAuto(prefs.get('autoRefresh',false));
    await syncContext(true).catch(()=>{});
    const after=SS.getItem('afterLogin');SS.removeItem('afterLogin');
    if(after&&after!==location.hash)location.hash=after;
    else if(!location.hash||location.hash.startsWith('#/'))location.hash='#dashboard';
    else route();
  })().finally(()=>starting=null);
  return starting;
}

(function init(){
  $('#brandIcon').innerHTML=icon('lamp');
  $('#menuBtn').innerHTML=icon('menu');
  $('#modalClose').innerHTML=icon('x');
  $('#quickSearchBtn').innerHTML=`${icon('search')}<span>Пошук…</span><kbd>Ctrl K</kbd>`;
  applyTheme(prefs.get('theme',matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'));
  setCollapsed(prefs.get('sideCollapsed',false));
  $('#bellBtn').innerHTML=icon('bell');
  $('#bellBtn').onclick=()=>goFilteredList('incidents',{status:'open'});
  $('#themeBtn').onclick=toggleTheme;
  $('#autoRefBtn').onclick=()=>{const on=!prefs.get('autoRefresh',false);setAuto(on);toast(on?'Автооновлення увімкнено':'Автооновлення вимкнено','info')};
  $('#collapseBtn').onclick=()=>setCollapsed(!document.body.classList.contains('side-collapsed'));
  $('#menuBtn').onclick=()=>document.body.classList.toggle('side-open');
  $('#backdrop').onclick=()=>document.body.classList.remove('side-open');
  $('#nav').addEventListener('click',e=>{if(e.target.closest('a'))document.body.classList.remove('side-open')});
  $('#quickSearchBtn').onclick=openQuickSearch;
  $('#modalClose').onclick=closeModal;
  $('#modal').addEventListener('mousedown',e=>{if(e.target.id==='modal')closeModal()});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&me){checkHealth();updateNavBadges()}});
  window.addEventListener('resize',debounce(()=>{if(window.innerWidth>1024)document.body.classList.remove('side-open')},150));

  if(needsBaseField()){const b=LS.getItem('base');if(b)base=b}
  tok=LS.getItem('tok')||SS.getItem('tok');
  rtok=LS.getItem('rtok')||SS.getItem('rtok');
  if((location.hash||'').startsWith('#/'))route();
  else if(tok)start();
  else showAuth('login');
})();
