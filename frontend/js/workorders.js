
const WO_OPEN_INC=['open','in_progress','verifying'];
const pluralUk=(n,one,few,many)=>{const a=n%10,b=n%100;return `${n} ${a===1&&b!==11?one:a>=2&&a<=4&&!(b>=12&&b<=14)?few:many}`};
const incWord=n=>pluralUk(n,'аварія','аварії','аварій');

function woStops(wo,{all=false}={}){
  const seen=new Set();
  return (wo.incidents||[])
    .filter(i=>(all||i.status==='open'||i.status==='in_progress')&&i.latitude!=null&&i.longitude!=null)
    .sort((a,b)=>String(a.controller_serial||'').localeCompare(String(b.controller_serial||''))||(a.position_no??0)-(b.position_no??0))
    .filter(i=>{const k=(+i.latitude).toFixed(5)+','+(+i.longitude).toFixed(5);if(seen.has(k))return false;seen.add(k);return true})
    .map(i=>({...i,lat:+i.latitude,lng:+i.longitude,work_order_id:wo.work_order_id,zone_name:wo.zone_name}));
}
function woRouteUrl(wo){
  let s=woStops(wo);
  if(!s.length)s=woStops(wo,{all:true});
  if(!s.length&&wo.latitude!=null)s=[{lat:+wo.latitude,lng:+wo.longitude}];
  return s.length?mapsRouteUrl(s.slice(0,GMAPS_MAX_STOPS)):null;
}

function woIncidentsCell(r){
  const incs=r.incidents||[];
  if(!incs.length)return r.incident_id?`<span class="id">#${r.incident_id}</span>`:'<span class="mut">—</span>';
  const open=incs.filter(i=>i.status!=='resolved').length;
  const ids=incs.slice(0,3).map(i=>`<span class="id ${i.status==='resolved'?'done':''}">#${i.incident_id}</span>`).join(' ');
  const more=incs.length>3?` <span class="mut small">+${incs.length-3}</span>`:'';
  const sub=incs.length>1
    ?`${incWord(incs.length)}${r.status!=='closed'?` · відкритих ${open}`:''}`
    :esc(tr('incident_type',incs[0].incident_type));
  return `<div class="ref"><div class="wo-ids">${ids}${more}</div><div class="ref-sub">${sub}</div></div>`;
}

function incidentPicker(list,pre=new Set()){
  if(!list.length)return emptyState('check','Немає аварій без наряду','Усі незакриті аварії вже розподілено по нарядах.');
  const groups={};
  list.forEach(i=>{const lm=CTX.luminaires[i.luminaire_id]||{};const k=i.controller_serial||lm.controller_serial||'—';(groups[k]=groups[k]||[]).push(i)});
  return `<div class="inc-pick">${Object.entries(groups).map(([serial,items])=>{
    const zone=items[0].zone_name||(CTX.luminaires[items[0].luminaire_id]||{}).zone_name||'';
    return `<fieldset class="inc-group"><legend><label class="inc-grp-l"><input type="checkbox" data-grp="${esc(serial)}"> <b>ШУВО ${esc(serial)}</b>${zone?` <span class="mut">· ${esc(zone)}</span>`:''}</label></legend>
      ${items.map(i=>{const lm=CTX.luminaires[i.luminaire_id]||{};const pos=lm.position_no??i.position_no;
        return `<label class="inc-opt"><input type="checkbox" name="inc" value="${i.incident_id}" data-g="${esc(serial)}" ${pre.has(i.incident_id)?'checked':''}>
          <span class="id">#${i.incident_id}</span><span class="grow">${esc(tr('incident_type',i.incident_type))}${pos!=null?` <span class="mut">· опора ${esc(pos)}</span>`:''}</span>${badge('severity',i.severity)}</label>`}).join('')}
    </fieldset>`}).join('')}</div>`;
}
function bindPicker(box,onChange){
  const sync=()=>{
    box.querySelectorAll('[data-grp]').forEach(g=>{
      const items=[...box.querySelectorAll(`input[name=inc][data-g="${CSS.escape(g.dataset.grp)}"]`)];
      const n=items.filter(x=>x.checked).length;
      g.checked=n===items.length&&n>0;g.indeterminate=n>0&&n<items.length;
    });
    onChange([...box.querySelectorAll('input[name=inc]:checked')].map(x=>+x.value));
  };
  box.querySelectorAll('[data-grp]').forEach(g=>g.onchange=()=>{
    box.querySelectorAll(`input[name=inc][data-g="${CSS.escape(g.dataset.grp)}"]`).forEach(x=>x.checked=g.checked);sync()});
  box.querySelectorAll('input[name=inc]').forEach(x=>x.onchange=sync);
  sync();
}
async function freeIncidents(){
  const d=await api('/incidents',{q:{no_work_order:true,page_size:500}});
  return d.items.filter(i=>i.status!=='resolved');
}

async function openWoCreate(preIds=[],reload=()=>{}){
  await syncContext();
  const pre=new Set(preIds.map(Number));
  openModal('Новий наряд на ремонт',`<div id="wcBody"><span class="skel" style="height:200px"></span></div>`,null,{size:'lg'});
  let list,engineers;
  try{[list,engineers]=await Promise.all([freeIncidents(),loadEngineers()])}
  catch(e){$('#wcBody').innerHTML=emptyState('alert','Не вдалося завантажити аварії',e.message);return}
  const preSerials=new Set(list.filter(i=>pre.has(i.incident_id)).map(i=>i.controller_serial));
  list.sort((a,b)=>(preSerials.has(b.controller_serial)-preSerials.has(a.controller_serial))||String(a.controller_serial).localeCompare(String(b.controller_serial))||a.incident_id-b.incident_id);
  $('#wcBody').innerHTML=`<form id="wcForm" class="form-grid">
    <div class="full callout">${icon('info')}<div>Один наряд може охоплювати кілька аварій — наприклад, усі світильники на одній вулиці. Інженер отримає один маршрут через усі точки, а наряд закриється, коли телеметрія підтвердить усунення <b>кожної</b> аварії.</div></div>
    <div class="full"><div class="field-label" style="margin-bottom:6px">Аварії <span class="mut small" id="wcCnt"></span></div>${incidentPicker(list,pre)}</div>
    <label class="field"><span class="field-label">Інженер <span class="mut small">(необов’язково)</span></span>${engineerSelect('assigned_to',engineers,'')}</label>
    <label class="field full"><span class="field-label">Опис робіт <span class="mut small">(необов’язково)</span></span><textarea name="description" maxlength="1000" placeholder="Напр.: перевірити автомат фази L2, замінити драйвери"></textarea></label>
    ${formActions('Створити наряд')}
  </form>`;
  const f=$('#wcForm');let ids=[];
  bindPicker(f,v=>{ids=v;$('#wcCnt').textContent=v.length?`· обрано ${v.length}`:'';f.querySelector('[type=submit]').disabled=!v.length});
  f.onsubmit=e=>{e.preventDefault();if(!ids.length)return toast('Оберіть хоча б одну аварію');busy(f.querySelector('[type=submit]'),async()=>{
    try{
      const wo=await api('/work-orders',{method:'POST',body:{incident_ids:ids,assigned_to:f.assigned_to.value?Number(f.assigned_to.value):null,description:f.description.value.trim()||null}});
      toast(`Створено наряд #${wo.work_order_id} · ${incWord(ids.length)}`,'ok');closeModal();updateNavBadges();reload();
    }catch(err){toast(err.message)}
  })};
}

async function openWoAddIncidents(wo,reload){
  await syncContext();
  openModal(`Додати аварії до наряду #${wo.work_order_id}`,`<div id="waBody"><span class="skel" style="height:160px"></span></div>`,null,{size:'md'});
  let list;
  try{list=await freeIncidents()}catch(e){$('#waBody').innerHTML=emptyState('alert','Помилка',e.message);return}
  const mine=new Set((wo.incidents||[]).map(i=>i.controller_serial));
  list.sort((a,b)=>(mine.has(b.controller_serial)-mine.has(a.controller_serial))||a.incident_id-b.incident_id);
  $('#waBody').innerHTML=`<form id="waForm" class="form-grid"><div class="full">${incidentPicker(list)}</div>${list.length?formActions('Додати'):''}</form>`;
  const f=$('#waForm');if(!list.length)return;let ids=[];
  bindPicker(f,v=>{ids=v;f.querySelector('[type=submit]').disabled=!v.length});
  f.onsubmit=e=>{e.preventDefault();busy(f.querySelector('[type=submit]'),async()=>{
    try{await api(`/work-orders/${wo.work_order_id}/incidents`,{method:'POST',body:{incident_ids:ids}});
      toast(`Додано ${incWord(ids.length)}`,'ok');reload()}
    catch(err){toast(err.message)}
  })};
}

async function openWorkOrderCard(id){
  let wo;
  try{wo=await api(`/work-orders/${id}`)}catch(e){return toast(e.message)}
  await syncContext();
  const refreshList=()=>{if(typeof currentRefresh==='function')currentRefresh();updateNavBadges()};
  const reopen=()=>{refreshList();openWorkOrderCard(id)};
  const incs=wo.incidents||[];
  const open=incs.filter(i=>i.status!=='resolved').length;
  const done=incs.length-open;
  const canEdit=isDispatcher()&&wo.status!=='closed';
  const url=wo.status!=='closed'?woRouteUrl(wo):null;
  const rows=incs.map(i=>`<li class="wo-inc${i.status==='resolved'?' done':''}">
      <a href="#" data-inc="${i.incident_id}" class="id">#${i.incident_id}</a>
      <div class="wo-inc-main"><b>${esc(tr('incident_type',i.incident_type))}</b>
        <div class="small mut">${i.controller_serial?esc(i.controller_serial)+' · ':''}${i.position_no!=null?'опора '+esc(i.position_no):'—'}</div></div>
      <div class="wo-inc-st">${badge('severity',i.severity)}${incStatusCell(i)}</div>
      <div class="btn-group">
        ${i.latitude!=null&&i.status!=='resolved'?`<a class="btn sm ghost icon" href="${esc(mapsRouteUrl([{lat:+i.latitude,lng:+i.longitude}]))}" target="_blank" rel="noopener" title="Маршрут до цієї точки" aria-label="Маршрут до цієї точки">${icon('nav')}</a>`:''}
        ${canEdit&&incs.length>1&&i.status!=='resolved'?`<button class="btn sm ghost icon danger-ghost" data-rm="${i.incident_id}" title="Вилучити з наряду" aria-label="Вилучити з наряду">${icon('x')}</button>`:''}
      </div></li>`).join('');
  const pct=incs.length?Math.round(done*100/incs.length):0;
  const acts=[];
  if(url)acts.push(`<a class="btn primary" href="${esc(url)}" target="_blank" rel="noopener">${icon('nav')}Маршрут${woStops(wo).length>1?` (${pluralUk(woStops(wo).length,'точка','точки','точок')})`:''}</a>`);
  if(canEdit)acts.push(`<button class="btn" data-w="add">${icon('plus')}Додати аварії</button>`);
  if(canEdit)acts.push(`<button class="btn" data-w="assign">${icon('user')}${wo.assigned_to?'Змінити інженера':'Призначити інженера'}</button>`);
  if(isDispatcher()&&!['closed','verifying'].includes(wo.status))acts.push(`<button class="btn" data-w="close">${icon('check')}Запит на закриття</button>`);
  if(isEngineer()&&wo.assigned_to===me?.user_id&&!['closed','verifying'].includes(wo.status))acts.push(`<button class="btn primary" data-w="eng">${icon('check')}Виконати</button>`);
  openModal(`Наряд #${wo.work_order_id}`,`
    <div class="stack" style="gap:14px">
      <div class="wo-head">
        <div>${badge('status',wo.status)} <span class="mut small">${wo.is_auto?'створено автоматично':'створено вручну'} · ${esc(fmtDateTime(wo.created_at))}</span></div>
        <div class="small">${icon('user')} ${wo.assignee_name?esc(wo.assignee_name):'<span class="mut">інженера не призначено</span>'}</div>
      </div>
      ${incs.length>1?`<div class="wo-progress" title="Закрито ${done} з ${incs.length}"><span class="bar"><i style="width:${pct}%"></i></span><span class="small">Закрито ${done} з ${incs.length}</span></div>`:''}
      ${wo.description?`<div class="callout">${icon('info')}<div>${esc(wo.description)}</div></div>`:''}
      ${wo.status==='verifying'?`<div class="callout">${icon('activity')}<div>Наряд закриється автоматично, коли телеметрія підтвердить усунення всіх аварій.</div></div>`:''}
      ${wo.resolution_note?`<div class="callout">${icon('wrench')}<div><b>Виконані роботи</b><br>${esc(wo.resolution_note)}</div></div>`:''}
      ${rows?`<ul class="wo-incs">${rows}</ul>`:emptyState('inbox','Аварій немає')}
      ${acts.length?`<div class="form-actions" style="margin:0">${acts.join('')}</div>`:''}
    </div>`,box=>{
    box.querySelectorAll('[data-inc]').forEach(a=>a.onclick=e=>{e.preventDefault();openIncidentCard(+a.dataset.inc)});
    box.querySelectorAll('[data-rm]').forEach(b=>b.onclick=async()=>{
      const iid=+b.dataset.rm;
      const ok=await confirmDialog({title:`Вилучити аварію #${iid} з наряду?`,message:'Аварія знову стане «Відкритою» і чекатиме на інший наряд.',confirmText:'Вилучити',danger:true});
      if(!ok)return openWorkOrderCard(id);
      try{await api(`/work-orders/${id}/incidents/${iid}`,{method:'DELETE'});toast(`Аварію #${iid} вилучено з наряду`,'ok')}catch(err){toast(err.message)}
      reopen();
    });
    box.querySelectorAll('[data-w]').forEach(b=>b.onclick=()=>{
      const a=b.dataset.w;
      if(a==='add')openWoAddIncidents(wo,reopen);
      else if(a==='assign')openAssignModal(id,wo.assigned_to||'',reopen);
      else if(a==='close')openClosureModal('wo',id,wo,reopen);
      else if(a==='eng')openEngineerUpdate(id,wo,reopen);
    });
  },{size:'lg'});
}
