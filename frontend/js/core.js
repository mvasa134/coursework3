const $=(s,root=document)=>root.querySelector(s);
const $$=(s,root=document)=>Array.from(root.querySelectorAll(s));
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const debounce=(fn,ms=300)=>{let t;return(...a)=>{clearTimeout(t);t=setTimeout(()=>fn(...a),ms)}};

let base=location.origin,tok=null,rtok=null,me=null,autoTimer=null;

const mem={};
const safeStore=s=>{try{s.setItem('__t','1');s.removeItem('__t');return s}catch{return null}};
const LS=safeStore(window.localStorage)||{getItem:k=>mem[k]??null,setItem:(k,v)=>mem[k]=v,removeItem:k=>delete mem[k]};
const SS=safeStore(window.sessionStorage)||LS;
const ss=SS;
const prefs={
  get(k,d=null){try{const v=LS.getItem('ui_'+k);return v==null?d:JSON.parse(v)}catch{return d}},
  set(k,v){LS.setItem('ui_'+k,JSON.stringify(v))}
};

const ICONS={
  nav:'<path d="M3 11 22 2l-9 19-2-8-8-2z"/>',
  dashboard:'<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
  map:'<path d="M9 3 3 5v16l6-2 6 2 6-2V3l-6 2-6-2z"/><path d="M9 3v16M15 5v16"/>',
  lamp:'<path d="M9 18h6M10 22h4"/><path d="M12 2a7 7 0 0 0-4 12.7V17h8v-2.3A7 7 0 0 0 12 2z"/>',
  alert:'<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  wrench:'<path d="M14.7 6.3a4 4 0 0 0 5 5L22 14l-8 8-2.3-2.3a4 4 0 0 0-5-5L2 10l8-8z" transform="scale(.9) translate(1.3 1.3)"/>',
  road:'<path d="M4 21 8 3M20 21 16 3M12 4v3M12 11v3M12 18v3"/>',
  cpu:'<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v4M15 1v4M9 19v4M15 19v4M1 9h4M1 15h4M19 9h4M19 15h4"/>',
  radar:'<circle cx="12" cy="12" r="2"/><path d="M16.2 7.8a6 6 0 0 1 0 8.4M7.8 16.2a6 6 0 0 1 0-8.4M19.1 4.9a10 10 0 0 1 0 14.2M4.9 19.1a10 10 0 0 1 0-14.2"/>',
  activity:'<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  gauge:'<path d="M12 14 16 9"/><path d="M3.3 19a10 10 0 1 1 17.4 0z"/>',
  send:'<path d="M22 2 11 13M22 2l-7 20-4-9-9-4z"/>',
  sliders:'<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  shield:'<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  leaf:'<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.5 19 2c1 2 2 4.2 2 8 0 5.5-4.8 10-10 10z"/><path d="M2 21c0-3 1.9-5.4 5.2-6.1"/>',
  file:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/>',
  bell:'<path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
  list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  users:'<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
  user:'<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
  search:'<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
  menu:'<path d="M3 6h18M3 12h18M3 18h18"/>',
  sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon:'<path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z"/>',
  logout:'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
  refresh:'<path d="M23 4v6h-6M1 20v-6h6"/><path d="M3.5 9a9 9 0 0 1 14.9-3.4L23 10M1 14l4.6 4.4A9 9 0 0 0 20.5 15"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',
  x:'<path d="M18 6 6 18M6 6l12 12"/>',
  check:'<path d="M20 6 9 17l-5-5"/>',
  info:'<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
  edit:'<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  trash:'<path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/>',
  download:'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
  upload:'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
  eye:'<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8S1 12 1 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff:'<path d="M17.9 17.9A10 10 0 0 1 12 20c-7 0-11-8-11-8a18 18 0 0 1 5.1-5.9M9.9 4.2A9 9 0 0 1 12 4c7 0 11 8 11 8a18 18 0 0 1-2.2 3.2M1 1l22 22"/><path d="M14.1 14.1a3 3 0 1 1-4.2-4.2"/>',
  mail:'<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 6-10 7L2 6"/>',
  key:'<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6M15.5 7.5l3 3L22 7l-3-3"/>',
  lock:'<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  unlock:'<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/>',
  copy:'<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  pin:'<path d="M21 10c0 7-9 13-9 13S3 17 3 10a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/>',
  zap:'<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>',
  chevron:'<path d="m9 18 6-6-6-6"/>',
  chevronLeft:'<path d="m15 18-6-6 6-6"/>',
  more:'<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
  clock:'<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  filter:'<path d="M22 3H2l8 9.5V19l4 2v-8.5z"/>',
  power:'<path d="M18.4 6.6a9 9 0 1 1-12.8 0M12 2v10"/>',
  wave:'<path d="M2 12c2-3 4-3 6 0s4 3 6 0 4-3 6 0 2 3 2 3"/>',
  inbox:'<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.8 4H7.2a2 2 0 0 0-1.7 1.1z"/>',
  history:'<path d="M3 3v5h5"/><path d="M3.1 13A9 9 0 1 0 6 5.3L3 8"/><path d="M12 7v5l4 2"/>'
};
const icon=(n,cls='')=>`<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[n]||ICONS.info}</svg>`;

const VAL={
  state:{normal:'Норма',alarm:'Аварія',no_link:'Немає зв’язку',maintenance:'Обслуговування',off:'Вимкнено'},
  status:{
    online:'Онлайн',offline:'Офлайн',open:'Відкрита',in_progress:'У роботі',verifying:'На перевірці',resolved:'Вирішена',
    new:'Новий',assigned:'Призначено',closed:'Закрито',pending:'Очікує',sent:'Надіслано',
    confirmed:'Підтверджено',failed:'Помилка',queued:'У черзі'
  },
  severity:{low:'Низька',medium:'Середня',high:'Висока',critical:'Критична'},
  incident_type:{
    phase_loss:'Втрата фази',short_circuit:'Коротке замикання',overvoltage:'Перенапруга',
    undervoltage:'Занижена напруга',led_failure:'Відмова LED',no_link:'Немає відповіді',
    overheating:'Перегрів',overcurrent:'Перевищення струму',overpower:'Перевищення потужності'
  },
  source:{schedule:'Розклад',wave:'Світлова хвиля',manual:'Вручну'},
  sensor_type:{motion:'Датчик руху',light:'Датчик освітленості'},
  parameter_name:{voltage:'Напруга',current:'Струм',power:'Потужність',temperature:'Температура'},
  time_basis:{fixed:'Фіксований час',sunset:'Від заходу сонця',sunrise:'До сходу сонця'},
  mode:{normal:'Стандартний',holiday:'Святковий',curfew:'Комендантська година'},
  event_type:{incident_new:'Нова аварія',wo_assigned:'Призначено наряд',closure_confirmed:'Закриття підтверджено',
    closure_rejected:'Запит відхилено',closure_expired:'Закриття не підтверджено',incident_auto_resolved:'Усунено автоматично',wo_incident_added:'Аварію додано до наряду',
    link_lost:'ШУВО без зв’язку',link_restored:'Зв’язок відновлено',test:'Тестове'}
};
const VAL_ALIAS={work_order_status:'status',controller_status:'status'};
const tr=(field,v)=>{const m=VAL[VAL_ALIAS[field]||field];return (m&&m[v])||v};
const TONE={
  normal:'ok',online:'ok',confirmed:'ok',resolved:'ok',closed:'ok',sent:'ok',healthy:'ok',
  alarm:'bad',offline:'bad',failed:'bad',critical:'bad',high:'bad',open:'bad',degraded:'bad',
  no_link:'warn',pending:'warn',medium:'warn',in_progress:'info',assigned:'info',verifying:'verify',queued:'warn',new:'warn',low:'mute',
  holiday:'info',curfew:'bad'
};
const badge=(field,v)=>v==null||v===''?'<span class="mut">—</span>':`<span class="badge ${TONE[v]||'mute'}">${esc(tr(field,v))}</span>`;

const NF=new Intl.NumberFormat('uk-UA',{maximumFractionDigits:2});
const num=(v,d)=>v==null||v===''||isNaN(v)?'—':(d==null?NF.format(Number(v)):Number(v).toLocaleString('uk-UA',{minimumFractionDigits:d,maximumFractionDigits:d}));
const parseUtc=v=>{if(!v)return null;const s=String(v);return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s)||s.length<=10?s:s+'Z')};
const fmtDateTime=v=>{const d=parseUtc(v);return d&&!isNaN(d)?d.toLocaleString('uk-UA',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}):'—'};
const fmtDate=v=>{if(!v)return '—';const d=new Date(String(v).length<=10?v+'T00:00:00':parseUtc(v));return isNaN(d)?esc(v):d.toLocaleDateString('uk-UA')};
const RTF=new Intl.RelativeTimeFormat('uk',{numeric:'auto'});
function fmtAgo(v){
  const d=parseUtc(v);if(!d||isNaN(d))return '—';
  const s=(d-Date.now())/1000,a=Math.abs(s);
  if(a<45)return 'щойно';
  if(a<3600)return RTF.format(Math.round(s/60),'minute');
  if(a<86400)return RTF.format(Math.round(s/3600),'hour');
  if(a<86400*14)return RTF.format(Math.round(s/86400),'day');
  return d.toLocaleDateString('uk-UA');
}
const timeCell=v=>v?`<time title="${esc(fmtDateTime(v))}" datetime="${esc(v)}">${esc(fmtAgo(v))}</time>`:'<span class="mut">—</span>';
const today=()=>new Date().toISOString().slice(0,10);
const daysAgo=n=>new Date(Date.now()-n*864e5).toISOString().slice(0,10);
const initials=n=>String(n||'?').trim().split(/\s+/).slice(0,2).map(x=>x[0]).join('').toUpperCase();

function toast(msg,kind){
  const type=kind===true?'ok':kind===false||kind==null?'bad':kind;
  const host=$('#toasts');if(!host)return alert(msg);
  const el=document.createElement('div');
  el.className='toast '+type;
  el.setAttribute('role',type==='bad'?'alert':'status');
  el.innerHTML=`${icon(type==='ok'?'check':type==='bad'?'alert':'info')}<div class="toast-msg">${esc(String(msg).replace(/^\d{3}: /,''))}</div><button class="toast-x" aria-label="Закрити">${icon('x')}</button>`;
  const kill=()=>{el.classList.add('out');setTimeout(()=>el.remove(),200)};
  el.querySelector('.toast-x').onclick=kill;
  host.appendChild(el);
  while(host.children.length>4)host.firstChild.remove();
  setTimeout(kill,type==='bad'?7000:4200);
}

let modalStack=[],lastFocus=null;
function openModal(title,html,onMount,{size='md',onClose}={}){
  const bg=$('#modal');
  lastFocus=document.activeElement;
  $('#modalTitle').textContent=title;
  $('#modalBody').innerHTML=html;
  bg.querySelector('.modal-box').className='modal-box '+size;
  bg.hidden=false;
  requestAnimationFrame(()=>bg.classList.add('show'));
  document.body.classList.add('noscroll');
  modalStack=[onClose];
  if(onMount)onMount($('#modalBody'));
  setTimeout(()=>{const f=$('#modalBody').querySelector('[autofocus],input:not([type=hidden]):not([disabled]),select,textarea,button');(f||$('#modalClose')).focus()},40);
}
function closeModal(){
  const bg=$('#modal');if(bg.hidden)return;
  bg.classList.remove('show');
  document.body.classList.remove('noscroll');
  const cb=modalStack.pop();modalStack=[];
  setTimeout(()=>{bg.hidden=true;$('#modalBody').innerHTML=''},150);
  if(cb)cb();
  if(lastFocus&&lastFocus.focus)lastFocus.focus();
}
const modalOpen=()=>!$('#modal').hidden;

function confirmDialog({title='Підтвердження',message='',confirmText='Підтвердити',danger=false,details=''}={}){
  return new Promise(resolve=>{
    const host=$('#confirm');
    host.innerHTML=`<div class="dialog" role="alertdialog" aria-modal="true" aria-labelledby="cfT">
      <div class="dialog-icon ${danger?'bad':'info'}">${icon(danger?'alert':'info')}</div>
      <h3 id="cfT">${esc(title)}</h3>
      <p>${esc(message)}</p>${details}
      <div class="dialog-actions"><button class="btn" data-r="0">Скасувати</button><button class="btn ${danger?'danger':'primary'}" data-r="1">${esc(confirmText)}</button></div>
    </div>`;
    host.hidden=false;requestAnimationFrame(()=>host.classList.add('show'));
    const done=v=>{host.classList.remove('show');setTimeout(()=>{host.hidden=true;host.innerHTML=''},150);document.removeEventListener('keydown',onKey,true);resolve(v)};
    const onKey=e=>{if(e.key==='Escape'){e.stopPropagation();done(false)}};
    document.addEventListener('keydown',onKey,true);
    host.querySelectorAll('[data-r]').forEach(b=>b.onclick=()=>done(b.dataset.r==='1'));
    host.onclick=e=>{if(e.target===host)done(false)};
    setTimeout(()=>host.querySelector('[data-r="1"]').focus(),30);
  });
}

async function busy(btn,fn){
  if(!btn)return fn();
  if(btn.disabled)return;
  btn.disabled=true;btn.classList.add('loading');
  try{return await fn()}finally{btn.disabled=false;btn.classList.remove('loading')}
}

const emptyState=(ic,title,text='',action='')=>`<div class="empty">${icon(ic)}<b>${esc(title)}</b>${text?`<p>${esc(text)}</p>`:''}${action}</div>`;
const skeletonRows=(n=6,cols=5)=>`<div class="skel-table">${Array.from({length:n},()=>`<div class="skel-row">${Array.from({length:cols},(_,i)=>`<span class="skel" style="width:${[40,70,55,30,45][i%5]}%"></span>`).join('')}</div>`).join('')}</div>`;
const skeletonCards=(n=4)=>`<div class="kpis">${Array.from({length:n},()=>`<div class="card kpi"><span class="skel" style="width:40%;height:26px"></span><span class="skel" style="width:70%"></span></div>`).join('')}</div>`;

const roleName=()=>me?.role?.role_name||'';
const isAdmin=()=>roleName()==='Адміністратор';
const isDispatcher=()=>['Адміністратор','Диспетчер'].includes(roleName());
const isEngineer=()=>['Адміністратор','Інженер'].includes(roleName());
const isAnalyst=()=>['Адміністратор','Диспетчер','Аналітик'].includes(roleName());

function setTok(t,remember){
  tok=t.access_token;rtok=t.refresh_token;
  if(remember===undefined)remember=LS.getItem('rtok')!=null;
  const s=remember?LS:SS,o=remember?SS:LS;
  s.setItem('tok',tok);s.setItem('rtok',rtok);o.removeItem('tok');o.removeItem('rtok');
}
function clearTok(){tok=rtok=null;['tok','rtok'].forEach(k=>{LS.removeItem(k);SS.removeItem(k)})}

class ApiError extends Error{constructor(status,message){super(message);this.status=status}}

let refreshing=null;
async function refreshSession(){
  if(!rtok)return false;
  if(!refreshing)refreshing=(async()=>{
    const rr=await fetch(base+'/api/v1/auth/refresh',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({refresh_token:rtok})});
    if(rr.ok){setTok(await rr.json());return true}
    return false;
  })().finally(()=>setTimeout(()=>refreshing=null,0));
  return refreshing;
}

async function api(path,{method='GET',body,q,rawUrl,signal}={}){
  let u=rawUrl?(base+path):(base+'/api/v1'+path);
  if(q){
    const s=new URLSearchParams();
    for(const k in q)if(q[k]!==''&&q[k]!=null)s.set(k,q[k]);
    const x=s.toString();if(x)u+='?'+x;
  }
  const go=()=>fetch(u,{method,signal,headers:{'Content-Type':'application/json',...(tok?{Authorization:'Bearer '+tok}:{})},body:body!==undefined?JSON.stringify(body):undefined});
  let r;
  try{r=await go()}catch(e){if(e.name==='AbortError')throw e;throw new ApiError(0,'Немає з’єднання з сервером')}
  if(r.status===401&&rtok&&!path.startsWith('/auth/login')&&!path.startsWith('/auth/refresh')){
    if(await refreshSession())r=await go();
    else{sessionExpired();throw new ApiError(401,'Сесія завершилась, увійдіть знову')}
  }
  if(!r.ok){
    let d=await r.text();
    try{const j=JSON.parse(d);d=typeof j.detail==='string'?j.detail:Array.isArray(j.detail)?j.detail.map(x=>`${(x.loc||[]).slice(1).join('.')}: ${x.msg}`).join('; '):JSON.stringify(j.detail)}catch{}
    if(r.status===429&&!d)d='Забагато запитів, зачекайте трохи';
    throw new ApiError(r.status,d||`Помилка ${r.status}`);
  }
  if(r.status===204)return null;
  return r.json();
}

async function apiDownload(path,filename){
  const go=()=>fetch(base+'/api/v1'+path,{headers:tok?{Authorization:'Bearer '+tok}:{}});
  let r=await go();
  if(r.status===401&&await refreshSession())r=await go();
  if(!r.ok){let d=await r.text();try{d=JSON.parse(d).detail}catch{}throw new ApiError(r.status,d)}
  const cd=r.headers.get('content-disposition')||'';
  const m=/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  const url=URL.createObjectURL(await r.blob());
  const a=document.createElement('a');a.href=url;a.download=filename||(m?decodeURIComponent(m[1]):'download');
  document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1500);
}

async function apiUpload(path,file){
  const fd=new FormData();fd.append('file',file);
  const go=()=>fetch(base+'/api/v1'+path,{method:'POST',body:fd,headers:tok?{Authorization:'Bearer '+tok}:{}});
  let r=await go();
  if(r.status===401&&await refreshSession())r=await go();
  const txt=await r.text();let j=null;try{j=JSON.parse(txt)}catch{}
  if(!r.ok)throw new ApiError(r.status,j&&typeof j.detail==='string'?j.detail:txt);
  return j;
}

async function fetchAllPages(path,q={},pageSize=500){
  const first=await api(path,{q:{...q,page:1,page_size:pageSize}});
  const items=[...(first.items||[])];
  const totalPages=first.total_pages||1;
  if(totalPages>1){
    const rest=await Promise.all(Array.from({length:totalPages-1},(_,i)=>api(path,{q:{...q,page:i+2,page_size:pageSize}})));
    rest.forEach(p=>items.push(...(p.items||[])));
  }
  return {items,total:first.total??items.length};
}

const CTX={zones:{},controllers:{},ctrlBySerial:{},luminaires:{},sensors:{},scenarios:{},loadedAt:0};
let ctxLoading=null;
async function syncContext(force=false){
  if(!force&&Date.now()-CTX.loadedAt<15000&&Object.keys(CTX.luminaires).length)return;
  if(ctxLoading)return ctxLoading;
  ctxLoading=(async()=>{
    const [zRes,cRes,lRes,sRes,scRes]=await Promise.allSettled([
      fetchAllPages('/zones',{},500),
      fetchAllPages('/controllers',{},500),
      fetchAllPages('/luminaires/status/map',{},500),
      fetchAllPages('/sensors',{},500),
      fetchAllPages('/dimming-scenarios',{},200)
    ]);
    if(zRes.status==='fulfilled'){CTX.zones={};zRes.value.items.forEach(z=>CTX.zones[z.zone_id]=z)}
    if(cRes.status==='fulfilled'){CTX.controllers={};CTX.ctrlBySerial={};cRes.value.items.forEach(c=>{CTX.controllers[c.controller_id]=c;CTX.ctrlBySerial[c.serial_number]=c})}
    if(lRes.status==='fulfilled'){CTX.luminaires={};lRes.value.items.forEach(l=>CTX.luminaires[l.luminaire_id]=l)}
    if(sRes.status==='fulfilled'){CTX.sensors={};sRes.value.items.forEach(s=>CTX.sensors[s.sensor_id]=s)}
    if(scRes.status==='fulfilled'){CTX.scenarios={};scRes.value.items.forEach(sc=>CTX.scenarios[sc.scenario_id]=sc)}
    CTX.loadedAt=Date.now();
  })().finally(()=>ctxLoading=null);
  return ctxLoading;
}

function copyText(txt,okMsg='Скопійовано'){
  (navigator.clipboard?navigator.clipboard.writeText(txt):Promise.reject()).then(()=>toast(okMsg,'ok')).catch(()=>{
    const ta=document.createElement('textarea');ta.value=txt;document.body.appendChild(ta);ta.select();
    try{document.execCommand('copy');toast(okMsg,'ok')}catch{toast(txt,'info')}ta.remove();
  });
}
function copyCoords(lat,lon,ev){
  if(ev)ev.stopPropagation();
  const txt=`${Number(lat).toFixed(6)}, ${Number(lon).toFixed(6)}`;
  copyText(txt,`Координати скопійовано: ${txt}`);
}
function goMapLuminaire(lumId,ev){
  if(ev)ev.stopPropagation();
  SS.setItem('focusLum',String(lumId));
  if(location.hash==='#map')route();else location.hash='#map';
}
function goFilteredList(hash,preset){
  SS.setItem('listPreset',JSON.stringify(preset));
  if(location.hash==='#'+hash)route();else location.hash='#'+hash;
}
function renderCoordPill(lat,lon,lumId=null){
  if(lat==null||lon==null)return '';
  const la=Number(lat).toFixed(5),lo=Number(lon).toFixed(5);
  const act=lumId?`onclick="goMapLuminaire(${Number(lumId)},event)" title="Показати на карті"`:`onclick="copyCoords(${Number(lat)},${Number(lon)},event)" title="Скопіювати координати"`;
  return `<button type="button" class="coord" ${act}>${icon('pin')}${la}, ${lo}</button>`;
}
function renderLuminaireRef(lumId,row={}){
  if(!lumId)return '<span class="mut">—</span>';
  const l=CTX.luminaires[lumId]||{};
  const zone=l.zone_name||row.zone_name||(l.zone_id&&CTX.zones[l.zone_id]?.zone_name)||'Невідома вулиця';
  const serial=l.controller_serial||row.controller_serial||'';
  const pos=l.position_no??row.position_no;
  return `<div class="ref"><div class="ref-main">${esc(zone)}${pos!=null?` <span class="ref-pos">· поз. ${esc(pos)}</span>`:''}</div>
    <div class="ref-sub"><span class="id">#${esc(lumId)}</span>${serial?`<span>${esc(serial)}</span>`:''}${renderCoordPill(l.latitude??row.latitude,l.longitude??row.longitude,lumId)}</div></div>`;
}
function renderControllerRef(ctrlId,row={}){
  const c=(ctrlId&&CTX.controllers[ctrlId])||(row.serial_number&&CTX.ctrlBySerial[row.serial_number])||row;
  const id=c.controller_id??ctrlId;
  const serial=c.serial_number||row.controller_serial||(id?`#${id}`:'—');
  const z=c.zone_id?CTX.zones[c.zone_id]:null;
  const zone=c.zone_name||z?.zone_name||row.zone_name||'Без зони';
  return `<div class="ref"><div class="ref-main">${esc(serial)}</div><div class="ref-sub">${id?`<span class="id">#${esc(id)}</span>`:''}<span>${esc(zone)}</span>${renderCoordPill(c.latitude??z?.latitude,c.longitude??z?.longitude)}</div></div>`;
}
function renderZoneRef(zoneId,fallbackName=''){
  if(!zoneId&&!fallbackName)return '<span class="mut">—</span>';
  const z=zoneId?CTX.zones[zoneId]:null;
  const name=z?.zone_name||fallbackName||`Зона #${zoneId}`;
  return `<div class="ref"><div class="ref-main">${esc(name)}</div><div class="ref-sub">${zoneId?`<span class="id">#${esc(zoneId)}</span>`:''}${z&&z.mode&&z.mode!=='normal'?badge('mode',z.mode):''}${z?renderCoordPill(z.latitude,z.longitude):''}</div></div>`;
}
function renderSensorRef(sensorId){
  if(!sensorId)return '<span class="mut">—</span>';
  const s=CTX.sensors[sensorId];
  if(!s)return `<span class="id">Датчик #${esc(sensorId)}</span>`;
  const typeLbl=tr('sensor_type',s.sensor_type);
  const l=s.luminaire_id?CTX.luminaires[s.luminaire_id]:null;
  return `<div class="ref"><div class="ref-main">${esc(typeLbl)}</div><div class="ref-sub"><span class="id">#${esc(sensorId)}</span>${l?`<span>${esc(l.zone_name)} · поз. ${esc(l.position_no)}</span>${renderCoordPill(l.latitude,l.longitude,l.luminaire_id)}`:`<span>${esc(s.controller_serial||'ШУВО #'+s.controller_id)}</span>`}</div></div>`;
}
function renderScenarioRef(scenarioId){
  if(!scenarioId)return '<span class="mut">—</span>';
  const sc=CTX.scenarios[scenarioId];
  return sc?`<b>${esc(sc.scenario_name)}</b> <span class="id">#${esc(scenarioId)}</span>`:`<span class="id">Сценарій #${esc(scenarioId)}</span>`;
}

function passwordField({name,label,autocomplete='new-password',strength=false,required=true,hint=''}){
  return `<label class="field"><span class="field-label">${esc(label)}</span>
    <span class="pw-wrap"><input name="${name}" type="password" autocomplete="${autocomplete}" ${required?'required':''} ${strength?'minlength="8"':''}>
    <button type="button" class="pw-eye" aria-label="Показати пароль" tabindex="-1">${icon('eye')}</button></span>
    ${strength?'<span class="pw-meter"><i></i></span><span class="field-hint pw-hint">Щонайменше 8 символів, літери й цифри</span>':hint?`<span class="field-hint">${esc(hint)}</span>`:''}
    <span class="field-hint caps" hidden>Увімкнено Caps Lock</span></label>`;
}
function passwordScore(p){
  if(!p)return 0;let s=0;
  if(p.length>=8)s++;if(p.length>=12)s++;
  if(/[a-zа-яіїєґ]/i.test(p)&&/\d/.test(p))s++;
  if(/[A-ZА-ЯІЇЄҐ]/.test(p)&&/[a-zа-яіїєґ]/.test(p))s++;
  if(/[^\wа-яіїєґ]/i.test(p))s++;
  if(p.length<8||!/\d/.test(p)||!/[a-zа-яіїєґ]/i.test(p))s=Math.min(s,1);
  return Math.min(s,4);
}
function bindPasswordFields(root){
  root.querySelectorAll('.pw-wrap').forEach(w=>{
    const inp=w.querySelector('input'),eye=w.querySelector('.pw-eye'),fld=w.closest('.field');
    eye.onclick=()=>{const show=inp.type==='password';inp.type=show?'text':'password';eye.innerHTML=icon(show?'eyeOff':'eye');eye.setAttribute('aria-label',show?'Сховати пароль':'Показати пароль')};
    const caps=fld.querySelector('.caps');
    inp.addEventListener('keyup',e=>{if(caps&&e.getModifierState)caps.hidden=!e.getModifierState('CapsLock')});
    const meter=fld.querySelector('.pw-meter i'),hint=fld.querySelector('.pw-hint');
    if(meter)inp.addEventListener('input',()=>{
      const sc=passwordScore(inp.value);
      meter.style.width=(inp.value?Math.max(sc,1)*25:0)+'%';
      meter.dataset.s=sc;
      hint.textContent=!inp.value?'Щонайменше 8 символів, літери й цифри':['Занадто простий','Слабкий','Нормальний','Добрий','Надійний'][sc];
    });
  });
}
