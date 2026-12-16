const $=s=>document.querySelector(s);
const $$=s=>Array.from(document.querySelectorAll(s));
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let base,tok,rtok,me,autoTimer=null;
const ss=(()=>{try{return sessionStorage}catch{return {getItem(){},setItem(){},removeItem(){}}}})();

/* ---------- Глобальний довідник контексту (зони, ШУВО, світильники, датчики, сценарії) ---------- */
const CTX={
  zones:{},       // zone_id -> zone
  controllers:{}, // controller_id -> ctrl
  ctrlBySerial:{},// serial_number -> ctrl
  luminaires:{},  // luminaire_id -> lum (з координатами, зоною, ШУВО, позицією)
  sensors:{},     // sensor_id -> sensor
  scenarios:{},   // scenario_id -> scenario
  loadedAt:0
};

function toast(m,ok){
  const t=$('#toast');
  t.textContent=m;
  t.className=ok?'ok':'';
  t.style.display='block';
  clearTimeout(toast.h);
  toast.h=setTimeout(()=>t.style.display='none',4000);
}

function setTok(t){
  tok=t.access_token;
  rtok=t.refresh_token;
  ss.setItem('tok',tok);
  ss.setItem('rtok',rtok);
}

function logout(){
  tok=rtok=me=null;
  clearInterval(autoTimer);
  ss.removeItem('tok');
  ss.removeItem('rtok');
  $('#app').style.display='none';
  $('#login').style.display='block';
}

function roleName(){
  return me?.role?.role_name||'';
}
const isAdmin=()=>roleName()==='Адміністратор';
const isDispatcher=()=>['Адміністратор','Диспетчер'].includes(roleName());
const isEngineer=()=>['Адміністратор','Інженер'].includes(roleName());
const isAnalyst=()=>['Адміністратор','Диспетчер','Аналітик'].includes(roleName());

async function api(path,{method='GET',body,q,rawUrl}={}){
  let u=rawUrl?(base+path):(base+'/api/v1'+path);
  if(q){
    const s=new URLSearchParams();
    for(const k in q)if(q[k]!==''&&q[k]!=null)s.set(k,q[k]);
    const x=s.toString();
    if(x)u+='?'+x;
  }
  const go=()=>fetch(u,{
    method,
    headers:{'Content-Type':'application/json',...(tok?{Authorization:'Bearer '+tok}:{})},
    body:body!==undefined?JSON.stringify(body):undefined
  });
  let r=await go();
  if(r.status===401&&rtok&&!path.startsWith('/auth/')){
    const rr=await fetch(base+'/api/v1/auth/refresh',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({refresh_token:rtok})});
    if(rr.ok){setTok(await rr.json());r=await go()}
    else{logout();throw new Error('Сесія завершилась, увійдіть знову')}
  }
  if(!r.ok){
    let d=await r.text();
    try{const j=JSON.parse(d);d=typeof j.detail==='string'?j.detail:JSON.stringify(j.detail)}catch{}
    throw new Error(r.status+': '+d);
  }
  if(r.status===204)return null;
  return r.json();
}

/* Завантаження файлу з авторизацією (експорт CSV/XLSX/GeoJSON, звіти) */
async function apiDownload(path,filename){
  const r=await fetch(base+'/api/v1'+path,{headers:tok?{Authorization:'Bearer '+tok}:{}});
  if(!r.ok){let d=await r.text();try{d=JSON.parse(d).detail}catch{}throw new Error(r.status+': '+d)}
  const url=URL.createObjectURL(await r.blob());
  const a=document.createElement('a');a.href=url;a.download=filename;document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

/* Відправка файлу (multipart/form-data) */
async function apiUpload(path,file){
  const fd=new FormData();fd.append('file',file);
  const r=await fetch(base+'/api/v1'+path,{method:'POST',body:fd,headers:tok?{Authorization:'Bearer '+tok}:{}});
  const txt=await r.text();let j=null;try{j=JSON.parse(txt)}catch{}
  if(!r.ok)throw new Error(r.status+': '+(j&&typeof j.detail==='string'?j.detail:txt));
  return j;
}

/* Автоматично витягує всі сторінки пагінованого API (щоб не було обрізання на 500) */
async function fetchAllPages(path,q={},pageSize=500){
  const first=await api(path,{q:{...q,page:1,page_size:pageSize}});
  const items=[...(first.items||[])];
  const totalPages=first.total_pages||1;
  if(totalPages>1){
    const rest=await Promise.all(
      Array.from({length:totalPages-1},(_,i)=>api(path,{q:{...q,page:i+2,page_size:pageSize}}))
    );
    rest.forEach(p=>items.push(...(p.items||[])));
  }
  return {items,total:first.total??items.length};
}

/* Завантаження та оновлення кешу місць, координат, вулиць та ШУВО */
async function syncContext(force=false){
  if(!force && Date.now()-CTX.loadedAt<10000 && Object.keys(CTX.luminaires).length) return;
  const [zRes,cRes,lRes,sRes,scRes]=await Promise.allSettled([
    fetchAllPages('/zones',{},500),
    fetchAllPages('/controllers',{},500),
    fetchAllPages('/luminaires/status/map',{},500),
    fetchAllPages('/sensors',{},500),
    fetchAllPages('/dimming-scenarios',{},200)
  ]);
  if(zRes.status==='fulfilled'){
    CTX.zones={};
    zRes.value.items.forEach(z=>CTX.zones[z.zone_id]=z);
  }
  if(cRes.status==='fulfilled'){
    CTX.controllers={};
    CTX.ctrlBySerial={};
    cRes.value.items.forEach(c=>{
      CTX.controllers[c.controller_id]=c;
      CTX.ctrlBySerial[c.serial_number]=c;
    });
  }
  if(lRes.status==='fulfilled'){
    CTX.luminaires={};
    lRes.value.items.forEach(l=>CTX.luminaires[l.luminaire_id]=l);
  }
  if(sRes.status==='fulfilled'){
    CTX.sensors={};
    sRes.value.items.forEach(s=>CTX.sensors[s.sensor_id]=s);
  }
  if(scRes.status==='fulfilled'){
    CTX.scenarios={};
    scRes.value.items.forEach(sc=>CTX.scenarios[sc.scenario_id]=sc);
  }
  CTX.loadedAt=Date.now();
}

/* ---------- Універсальні рендерери місця замість голих ID ---------- */
function copyCoords(lat,lon,ev){
  if(ev)ev.stopPropagation();
  const txt=`${Number(lat).toFixed(6)}, ${Number(lon).toFixed(6)}`;
  navigator.clipboard?.writeText(txt).then(()=>toast(`Координати скопійовано: ${txt}`,true)).catch(()=>toast(txt,true));
}

function goMapLuminaire(lumId,ev){
  if(ev)ev.stopPropagation();
  ss.setItem('focusLum',String(lumId));
  if(location.hash==='#map')route();
  else location.hash='#map';
}

function renderCoordPill(lat,lon,lumId=null){
  if(lat==null||lon==null)return '';
  const la=Number(lat).toFixed(5),lo=Number(lon).toFixed(5);
  const mapAct=lumId?`onclick="goMapLuminaire(${lumId},event)" title="Показати на карті"`:`onclick="copyCoords(${lat},${lon},event)" title="Скопіювати координати"`;
  return `<span class="coord-pill" ${mapAct}>📍 ${la}, ${lo}</span><button type="button" class="sm" style="padding:0 5px;font-size:11px" onclick="copyCoords(${lat},${lon},event)" title="Скопіювати координати">📋</button>`;
}

function renderLuminaireRef(lumId,fallbackRow={}){
  if(!lumId)return '<span class="mut">—</span>';
  const l=CTX.luminaires[lumId]||{};
  const zone=l.zone_name||fallbackRow.zone_name||(l.zone_id&&CTX.zones[l.zone_id]?.zone_name)||'Невідома вулиця';
  const serial=l.controller_serial||fallbackRow.controller_serial||'';
  const pos=l.position_no??fallbackRow.position_no;
  const lat=l.latitude??fallbackRow.latitude;
  const lon=l.longitude??fallbackRow.longitude;
  return `<div class="loc-card">
    <div class="loc-main"><span>🛣 ${esc(zone)}</span><span class="id-pill">#${lumId}${pos!=null?` · поз. ${pos}`:''}</span></div>
    <div class="loc-sub">${serial?`<span>ШУВО: <b>${esc(serial)}</b></span>`:''}${renderCoordPill(lat,lon,lumId)}</div>
  </div>`;
}

function renderControllerRef(ctrlId,fallbackRow={}){
  const c=(ctrlId&&CTX.controllers[ctrlId])||(fallbackRow.serial_number&&CTX.ctrlBySerial[fallbackRow.serial_number])||fallbackRow;
  const id=c.controller_id??ctrlId;
  const serial=c.serial_number||fallbackRow.controller_serial||(id?`#${id}`:'—');
  const zObj=c.zone_id?CTX.zones[c.zone_id]:null;
  const zone=c.zone_name||zObj?.zone_name||fallbackRow.zone_name||'Без зони';
  const lat=c.latitude??zObj?.latitude;
  const lon=c.longitude??zObj?.longitude;
  return `<div class="loc-card">
    <div class="loc-main"><span>🎛 <b>${esc(serial)}</b></span>${id?`<span class="id-pill">ID ${id}</span>`:''}</div>
    <div class="loc-sub"><span>🛣 ${esc(zone)}</span>${renderCoordPill(lat,lon)}</div>
  </div>`;
}

function renderZoneRef(zoneId,fallbackName=''){
  if(!zoneId&&!fallbackName)return '<span class="mut">—</span>';
  const z=zoneId?CTX.zones[zoneId]:null;
  const name=z?.zone_name||fallbackName||`Зона #${zoneId}`;
  return `<div class="loc-card">
    <div class="loc-main"><span>🛣 <b>${esc(name)}</b></span>${zoneId?`<span class="id-pill">#${zoneId}</span>`:''}</div>
    ${z?`<div class="loc-sub">${renderCoordPill(z.latitude,z.longitude)}</div>`:''}
  </div>`;
}

function renderSensorRef(sensorId){
  if(!sensorId)return '<span class="mut">—</span>';
  const s=CTX.sensors[sensorId];
  if(!s)return `<span class="id-pill">Датчик #${sensorId}</span>`;
  const typeLbl=s.sensor_type==='motion'?'🚶 Рух':'💡 Освітленість';
  if(s.luminaire_id && CTX.luminaires[s.luminaire_id]){
    const l=CTX.luminaires[s.luminaire_id];
    return `<div class="loc-card">
      <div class="loc-main"><span>${typeLbl}</span><span class="id-pill">#${sensorId}</span></div>
      <div class="loc-sub"><span>🛣 ${esc(l.zone_name)} · поз. ${l.position_no}</span>${renderCoordPill(l.latitude,l.longitude,l.luminaire_id)}</div>
    </div>`;
  }
  return `<div class="loc-card">
    <div class="loc-main"><span>${typeLbl}</span><span class="id-pill">#${sensorId}</span></div>
    <div class="loc-sub"><span>ШУВО: ${esc(s.controller_serial||'#'+s.controller_id)}</span></div>
  </div>`;
}

function renderScenarioRef(scenarioId){
  if(!scenarioId)return '<span class="mut">—</span>';
  const sc=CTX.scenarios[scenarioId];
  return sc
    ? `<b>${esc(sc.scenario_name)}</b> <span class="id-pill">#${scenarioId}</span>`
    : `<span class="id-pill">Сценарій #${scenarioId}</span>`;
}

function openModal(title,html,onMount){
  $('#modalTitle').textContent=title;
  $('#modalBody').innerHTML=html;
  $('#modal').style.display='flex';
  if(onMount)onMount($('#modalBody'));
}
function closeModal(){
  $('#modal').style.display='none';
  $('#modalBody').innerHTML='';
}
$('#modalClose').onclick=closeModal;
$('#modal').onclick=e=>{if(e.target.id==='modal')closeModal()};
window.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('#modal').style.display!=='none')closeModal()});

async function checkHealth(){
  try{
    const h=await api('/health',{rawUrl:true});
    const b=$('#healthBadge');
    b.textContent=`DB: ${h.database?'OK':'ERR'} · MQTT: ${h.mqtt?'ON':'OFF'}`;
    b.className='tag '+(h.database?'healthy':'degraded');
  }catch{
    const b=$('#healthBadge');
    b.textContent='API: offline';
    b.className='tag bad';
  }
}

/* Оновлення лічильників аварій та нарядів у бічному меню */
async function updateNavBadges(){
  try{
    const [inc,wo]=await Promise.allSettled([
      api('/incidents/stats/summary'),
      (isDispatcher()||isEngineer())?api('/work-orders',{q:{status:'new',page_size:1}}):Promise.resolve(null)
    ]);
    const incLink=document.querySelector('#nav a[data-k="incidents"]');
    if(incLink && inc.status==='fulfilled'){
      const n=inc.value.total_open||0;
      let b=incLink.querySelector('.nav-badge');
      if(n>0){
        if(!b){b=document.createElement('span');b.className='nav-badge';incLink.appendChild(b)}
        b.textContent=n;
      }else if(b)b.remove();
    }
    const woLink=document.querySelector('#nav a[data-k="workorders"]');
    if(woLink && wo.status==='fulfilled'){
      const n=wo.value.total||0;
      let b=woLink.querySelector('.nav-badge');
      if(n>0){
        if(!b){b=document.createElement('span');b.className='nav-badge warn';woLink.appendChild(b)}
        b.textContent=n;
      }else if(b)b.remove();
    }
  }catch{}
}
