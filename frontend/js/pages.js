const STATE_COL={normal:'var(--ok)',alarm:'var(--bad)',no_link:'var(--warn)'};
const SEV_COL={critical:'var(--bad)',high:'#e4793b',medium:'var(--warn)',low:'#9aa3b5'};
const pct=(a,b)=>b?Math.round(a/b*100):0;

function kpiCard({label,value,unit='',sub='',ic='info',tone='',meter=null,meterTone='',onclick=''}){
  return `<div class="card kpi ${onclick?'clickable':''}" ${onclick?`onclick="${onclick}" role="button" tabindex="0"`:''}>
    <div class="kpi-top"><span>${esc(label)}</span><span class="kpi-ic ${tone}">${icon(ic)}</span></div>
    <div class="kpi-val">${value}${unit?`<small>${esc(unit)}</small>`:''}</div>
    ${meter!=null?`<div class="meter ${meterTone}"><i style="width:${Math.max(0,Math.min(100,meter))}%"></i></div>`:''}
    ${sub?`<div class="kpi-sub">${sub}</div>`:''}</div>`;
}

async function energyByDay(from,to,zone_id=''){
  const {items}=await fetchAllPages('/energy-savings',{from_date:from,to_date:to,zone_id},500);
  const by={};
  items.forEach(r=>{const d=String(r.period_date).slice(0,10);(by[d]=by[d]||{a:0,b:0,s:0});by[d].a+=+r.actual_kwh||0;by[d].b+=+r.baseline_kwh||0;by[d].s+=+r.savings_kwh||0});
  const out=[];
  for(let t=new Date(from+'T00:00:00');t<=new Date(to+'T00:00:00');t=new Date(t.getTime()+864e5)){
    const d=`${t.getFullYear()}-${String(t.getMonth()+1).padStart(2,'0')}-${String(t.getDate()).padStart(2,'0')}`;
    const x=by[d]||{a:0,b:0,s:0};
    out.push({label:new Date(d+'T00:00:00').toLocaleDateString('uk-UA',{day:'2-digit',month:'short'}),short:d.slice(8)+'.'+d.slice(5,7),values:[x.a,Math.max(0,x.s)]});
  }
  return out;
}
const ENERGY_SERIES=[{name:'Фактичне споживання',color:'var(--info)'},{name:'Зекономлено',color:'var(--ok)'}];

async function dashboard(){
  const v=$('#view');
  if(!v.querySelector('.kpis'))v.innerHTML=skeletonCards(5)+'<div class="grid-2-1"><div class="card"><span class="skel" style="height:220px"></span></div><div class="card"><span class="skel" style="height:220px"></span></div></div>';
  const to=today(),from14=daysAgo(13),from30=daysAgo(30);
  const [lumRes,inc,en,ctrlsRes,openInc,daily]=await Promise.allSettled([
    fetchAllPages('/luminaires/status/map',{},500),
    api('/incidents/stats/summary'),
    isAnalyst()?api('/energy-savings/summary',{q:{from_date:from30,to_date:to}}):Promise.reject(),
    fetchAllPages('/controllers',{},500),
    api('/incidents',{q:{status:'open',page_size:6}}),
    isAnalyst()?energyByDay(from14,to):Promise.reject()
  ]);
  if(location.hash.replace('#','')!=='dashboard'&&location.hash)return;

  const lums=lumRes.status==='fulfilled'?lumRes.value.items:[];
  if(lums.length){CTX.luminaires={};lums.forEach(l=>CTX.luminaires[l.luminaire_id]=l)}
  const c={normal:0,alarm:0,no_link:0};lums.forEach(i=>c[i.state]=(c[i.state]||0)+1);
  const tot=lums.length;
  const ctrls=ctrlsRes.status==='fulfilled'?ctrlsRes.value.items:[];
  const on=ctrls.filter(x=>x.status==='online').length;
  const s=inc.status==='fulfilled'?inc.value:null;
  const e=en.status==='fulfilled'?en.value:null;
  const avgBright=tot?Math.round(lums.reduce((a,l)=>a+(l.current_brightness_pct||0),0)/tot):0;

  let h=`<div class="kpis">
    ${kpiCard({label:'Світильників у мережі',value:num(tot),ic:'lamp',tone:'lamp',sub:`середня яскравість ${avgBright}%`,meter:avgBright,meterTone:'lamp',onclick:"location.hash='#luminaires'"})}
    ${kpiCard({label:'Працюють штатно',value:num(c.normal),unit:`${pct(c.normal,tot)}%`,ic:'check',tone:'ok',meter:pct(c.normal,tot),onclick:"goFilteredList('luminaires',{state:'normal'})"})}
    ${kpiCard({label:'Аварії',value:num(c.alarm),ic:'alert',tone:c.alarm?'bad':'',meter:pct(c.alarm,tot),meterTone:'bad',sub:s?`${s.critical_high_open} критичних / високих відкрито`:'',onclick:"goFilteredList('luminaires',{state:'alarm'})"})}
    ${kpiCard({label:'Немає зв’язку',value:num(c.no_link),ic:'wave',tone:c.no_link?'warn':'',meter:pct(c.no_link,tot),meterTone:'warn',onclick:"goFilteredList('luminaires',{state:'no_link'})"})}
    ${ctrls.length?kpiCard({label:'ШУВО онлайн',value:`${on}<small>/ ${ctrls.length}</small>`,ic:'cpu',tone:on===ctrls.length?'ok':'warn',meter:pct(on,ctrls.length),meterTone:on===ctrls.length?'':'warn',onclick:"location.hash='#controllers'"}):''}
    ${e?kpiCard({label:'Економія за 30 днів',value:num(e.total_savings_kwh,e.total_savings_kwh<100?1:0),unit:'кВт·год',ic:'leaf',tone:'ok',sub:`${num(e.savings_percent,1)}% · −${num(e.total_co2_saved_kg,1)} кг CO₂`,onclick:"location.hash='#energy'"}):''}
  </div>`;

  const stateSegs=[
    {label:'Норма',value:c.normal,color:STATE_COL.normal,onclick:()=>goFilteredList('luminaires',{state:'normal'})},
    {label:'Аварія',value:c.alarm,color:STATE_COL.alarm,onclick:()=>goFilteredList('luminaires',{state:'alarm'})},
    {label:'Немає зв’язку',value:c.no_link,color:STATE_COL.no_link,onclick:()=>goFilteredList('luminaires',{state:'no_link'})}
  ];
  const left=daily.status==='fulfilled'
    ?`<div class="card"><div class="card-head"><h3>${icon('leaf')}Енергоспоживання за 14 днів, кВт·год</h3><a class="btn sm ghost" href="#energy">Детальніше ${icon('chevron')}</a></div>${barChart(daily.value,ENERGY_SERIES,{unit:'кВт·год'})}</div>`
    :problemZonesCard(lums);
  h+=`<div class="grid-2-1" style="margin-bottom:16px">${left}
    <div class="card"><div class="card-head"><h3>${icon('lamp')}Стан світильників</h3></div>${donutChart(stateSegs,{center:`${pct(c.normal,tot)}%`,sub:'у нормі'})}
      ${s?`<hr><div class="card-head" style="margin-bottom:10px"><h3>${icon('alert')}Відкриті аварії за критичністю</h3></div>${hBars(ST.sev.slice().reverse().map(k=>({label:tr('severity',k),value:(s.by_severity||{})[k]||0,color:SEV_COL[k]})))}`:''}
    </div></div>`;

  const incItems=openInc.status==='fulfilled'?openInc.value.items:[];
  h+=`<div class="grid-2">
    ${daily.status==='fulfilled'?problemZonesCard(lums):incidentsSummaryCard(s)}
    <div class="card flush"><div class="card-head"><h3>${icon('alert')}Останні відкриті аварії</h3><a class="btn sm ghost" href="#incidents">Усі ${icon('chevron')}</a></div>
      ${incItems.length?`<div style="overflow:auto"><table><tbody>${incItems.map(i=>`<tr>
        <td class="wrap">${renderLuminaireRef(i.luminaire_id,i)}</td>
        <td><div>${esc(tr('incident_type',i.incident_type))}</div><div class="small">${badge('severity',i.severity)}</div></td>
        <td class="nowrap small">${timeCell(i.detected_at)}</td>
        <td class="acts"><button class="btn sm ghost icon" onclick="goMapLuminaire(${i.luminaire_id},event)" title="На карті">${icon('map')}</button></td></tr>`).join('')}</tbody></table></div>`
        :emptyState('check','Відкритих аварій немає','Усі світильники працюють штатно.')}
    </div></div>`;
  v.innerHTML=h;
  v.querySelectorAll('.kpi.clickable').forEach(k=>k.onkeydown=ev=>{if(ev.key==='Enter')k.click()});
  bindDonut(v,stateSegs);
}

function problemZonesCard(lums){
  const by={};
  lums.forEach(l=>{const z=l.zone_name||'Невідома вулиця';(by[z]=by[z]||{zone:z,zone_id:l.zone_id,total:0,alarm:0,no_link:0,normal:0});by[z].total++;by[z][l.state]=(by[z][l.state]||0)+1});
  const rows=Object.values(by).filter(z=>z.alarm||z.no_link).sort((a,b)=>(b.alarm*10+b.no_link)-(a.alarm*10+a.no_link)).slice(0,6);
  return `<div class="card flush"><div class="card-head"><h3>${icon('road')}Проблемні вулиці</h3></div>
    ${rows.length?`<div style="overflow:auto"><table><thead><tr><th>Вулиця</th><th class="num">Усього</th><th class="num">Аварії</th><th class="num">Без зв’язку</th><th></th></tr></thead><tbody>${rows.map(z=>`<tr>
      <td><b>${esc(z.zone)}</b><div class="meter bad" style="max-width:160px"><i style="width:${pct(z.alarm+z.no_link,z.total)}%"></i></div></td>
      <td class="num">${z.total}</td><td class="num">${z.alarm?`<b class="bad-t">${z.alarm}</b>`:0}</td><td class="num">${z.no_link?`<b class="warn-t">${z.no_link}</b>`:0}</td>
      <td class="acts"><button class="btn xs" onclick='goFilteredList("luminaires",${esc(JSON.stringify({zone_name:z.zone}))})'>Світильники</button></td></tr>`).join('')}</tbody></table></div>`
      :emptyState('check','Проблемних вулиць немає')}</div>`;
}
function incidentsSummaryCard(s){
  if(!s)return '<div></div>';
  return `<div class="card"><div class="card-head"><h3>${icon('alert')}Аварії</h3></div><div class="kv">
    <div class="clickable" style="cursor:pointer" onclick="goFilteredList('incidents',{status:'open'})"><span>Відкриті</span><b class="bad-t">${s.total_open}</b></div>
    <div style="cursor:pointer" onclick="goFilteredList('incidents',{status:'in_progress'})"><span>У роботі</span><b>${s.total_in_progress}</b></div>
    <div style="cursor:pointer" onclick="goFilteredList('incidents',{status:'verifying'})"><span>На перевірці</span><b>${s.total_verifying??0}</b></div>
    <div style="cursor:pointer" onclick="goFilteredList('incidents',{status:'resolved'})"><span>Вирішені</span><b class="ok-t">${s.total_resolved}</b></div>
  </div></div>`;
}

async function map(){
  const v=$('#view');
  await syncContext();
  const zones=Object.values(CTX.zones).sort((a,b)=>a.zone_name.localeCompare(b.zone_name,'uk'));
  v.innerHTML=`
    <div class="toolbar">
      <select id="mz"><option value="">Усі вулиці (${zones.length})</option>${zones.map(z=>`<option value="${z.zone_id}">${esc(z.zone_name)}</option>`).join('')}</select>
      <select id="ms">${enumOptions('state',ST.luminaire,'','Усі стани')}</select>
      <span class="search-input">${icon('search')}<input id="mq" type="search" placeholder="Вулиця, ШУВО або №" style="width:220px"></span>
      <span class="grow"></span>
      <div class="legend"><span><i style="background:${STATE_COL.normal}"></i>Норма</span><span><i style="background:${STATE_COL.alarm}"></i>Аварія</span><span><i style="background:${STATE_COL.no_link}"></i>Немає зв’язку</span><span class="mut">розмір — яскравість</span></div>
      <button class="btn ghost icon" id="mref" title="Оновити">${icon('refresh')}</button>
    </div>
    <div class="map-layout">
      <div><div id="gisMap"></div><div class="small mut" id="mc" style="margin-top:6px"></div></div>
      <div class="card map-side" id="mapSide"></div>
    </div>`;

  const lmap=L.map('gisMap',{zoomControl:true}).setView([50.4501,30.5234],13);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; OpenStreetMap'}).addTo(lmap);
  const layer=L.layerGroup().addTo(lmap);
  const markers={};
  let fitted=false,current=[],selId=null;
  const colHex={normal:'#14866d',alarm:'#c93a3a',no_link:'#e8a400'};

  const sideOverview=()=>{
    const by={};
    current.forEach(l=>{(by[l.zone_id]=by[l.zone_id]||{name:l.zone_name,zone_id:l.zone_id,n:0,bad:0,pts:[]});by[l.zone_id].n++;if(l.state!=='normal')by[l.zone_id].bad++;by[l.zone_id].pts.push([l.latitude,l.longitude])});
    const list=Object.values(by).sort((a,b)=>b.bad-a.bad||a.name.localeCompare(b.name,'uk'));
    $('#mapSide').innerHTML=`<div class="card-head"><h3>${icon('road')}Вулиці на карті</h3><span class="chip">${current.length} світильників</span></div>
      <p class="small mut">Натисніть на маркер, щоб побачити діагностику світильника, або на вулицю — щоб наблизити.</p>
      ${list.length?`<div class="qs-list">${list.map(z=>`<div class="qs-item" data-z="${z.zone_id}">${icon('road')}<div class="qs-t"><b>${esc(z.name)}</b><small>${z.n} світильників${z.bad?` · <span class="bad-t">${z.bad} з проблемами</span>`:''}</small></div>${CTX.zones[z.zone_id]?.mode&&CTX.zones[z.zone_id].mode!=='normal'?badge('mode',CTX.zones[z.zone_id].mode):''}</div>`).join('')}</div>`:emptyState('map','Немає світильників за фільтром')}`;
    $$('#mapSide [data-z]').forEach(el=>el.onclick=()=>{const z=by[el.dataset.z];if(z)lmap.fitBounds(L.latLngBounds(z.pts).pad(.3),{maxZoom:17})});
  };

  const selectPoint=async item=>{
    selId=item.luminaire_id;
    $$('.lamp-dot.sel').forEach(d=>d.classList.remove('sel'));
    markers[selId]?.getElement()?.querySelector('.lamp-dot')?.classList.add('sel');
    $('#mapSide').innerHTML=`
      <div class="card-head"><button class="btn sm ghost" id="mBack">${icon('chevronLeft')}Усі вулиці</button>${badge('state',item.state)}</div>
      <h3 style="margin-bottom:4px">${esc(item.zone_name)} · поз. ${esc(item.position_no)}</h3>
      <dl class="dl" style="margin:12px 0">
        <dt>Світильник</dt><dd><span class="id">#${item.luminaire_id}</span></dd>
        <dt>ШУВО</dt><dd>${esc(item.controller_serial)} ${badge('status',item.controller_status)}</dd>
        <dt>Координати</dt><dd>${renderCoordPill(item.latitude,item.longitude)}</dd>
        <dt>Яскравість</dt><dd>${brightCell(item.current_brightness_pct)}</dd>
      </dl>
      <div class="btn-group" style="margin-bottom:14px">
        ${isDispatcher()?`<button class="btn sm primary" id="mDim">${icon('sun')}Яскравість</button>`:''}
        <button class="btn sm" id="mFull">${icon('activity')}Діагностика</button>
      </div>
      <div id="mLatest"><span class="skel" style="height:80px"></span></div>`;
    $('#mBack').onclick=()=>{selId=null;$$('.lamp-dot.sel').forEach(d=>d.classList.remove('sel'));sideOverview()};
    if($('#mDim'))$('#mDim').onclick=()=>openDimModal(item.luminaire_id,item.current_brightness_pct,draw);
    $('#mFull').onclick=()=>openLuminaireInspector(item.luminaire_id);
    try{
      const t=await api(`/telemetry/latest/${item.luminaire_id}`);
      if(!$('#mLatest'))return;
      $('#mLatest').innerHTML=t?`<h4 style="margin-top:0">Останній вимір · ${timeCell(t.measured_at)}</h4><div class="kv">
        <div><span>Напруга</span><b>${num(t.voltage_v,1)} В</b></div><div><span>Струм</span><b>${num(t.current_a,2)} А</b></div>
        <div><span>Потужність</span><b>${num(t.power_w,1)} Вт</b></div><div><span>Температура</span><b>${num(t.temperature_c,1)} °C</b></div></div>`
        :emptyState('gauge','Телеметрії ще немає');
    }catch{if($('#mLatest'))$('#mLatest').innerHTML=''}
  };

  const draw=async()=>{
    try{
      const d=await fetchAllPages('/luminaires/status/map',{zone_id:$('#mz').value,state:$('#ms').value},500);
      if(!$('#gisMap'))return;
      d.items.forEach(i=>CTX.luminaires[i.luminaire_id]=i);
      const q=$('#mq').value.trim().toLowerCase();
      current=q?d.items.filter(i=>String(i.luminaire_id)===q||i.controller_serial.toLowerCase().includes(q)||i.zone_name.toLowerCase().includes(q)):d.items;
      layer.clearLayers();for(const k in markers)delete markers[k];
      const pts=[];
      current.forEach(i=>{
        if(i.latitude==null||i.longitude==null)return;
        pts.push([i.latitude,i.longitude]);
        const sz=Math.round(11+(i.current_brightness_pct||0)/12);
        const ic=L.divIcon({className:'lamp-pin',html:`<div class="lamp-dot ${i.current_brightness_pct>0&&i.state==='normal'?'lit':''} ${i.luminaire_id===selId?'sel':''}" style="width:${sz}px;height:${sz}px;background:${colHex[i.state]||'#64748b'}"></div>`,iconSize:[sz,sz],iconAnchor:[sz/2,sz/2]});
        const m=L.marker([i.latitude,i.longitude],{icon:ic,keyboard:true,title:`${i.zone_name} · поз. ${i.position_no}`}).addTo(layer);
        m.bindTooltip(`<b>${esc(i.zone_name)} · поз. ${i.position_no}</b><br>${esc(tr('state',i.state))} · ${i.current_brightness_pct}%`);
        m.on('click',()=>selectPoint(i));
        markers[i.luminaire_id]=m;
      });
      const focusId=SS.getItem('focusLum');
      if(focusId){
        SS.removeItem('focusLum');
        const t=current.find(x=>String(x.luminaire_id)===focusId);
        if(t){lmap.setView([t.latitude,t.longitude],18);selectPoint(t);fitted=true}
      }else if(!fitted&&pts.length){lmap.fitBounds(L.latLngBounds(pts).pad(.15),{maxZoom:16});fitted=true}
      if(selId){const t=current.find(x=>x.luminaire_id===selId);if(!t){selId=null;sideOverview()}}
      else sideOverview();
      $('#mc').textContent=`Показано ${pts.length} з ${d.total} світильників`;
    }catch(e){toast(e.message)}
  };
  $('#mz').onchange=()=>{fitted=false;selId=null;draw()};
  $('#ms').onchange=draw;
  $('#mq').oninput=debounce(draw,250);
  $('#mref').onclick=ev=>busy(ev.currentTarget,draw);
  await draw();
  setTimeout(()=>lmap.invalidateSize(),120);
  return draw;
}

function scenarioTimeline(rules){
  const SUNSET=18*60,SUNRISE=6*60+30;
  const t2m=t=>{if(!t)return null;const [h,m]=String(t).split(':').map(Number);return h*60+(m||0)};
  const inRange=(x,s,e)=>s==null&&e==null?false:s==null?x<e:e==null?x>=s:s<=e?(x>=s&&x<e):(x>=s||x<e);
  const level=x=>{
    let fb=null;
    for(const r of rules){
      const off=r.offset_min||0;
      if(r.time_basis==='fixed'){
        if(!r.start_time&&!r.end_time){fb=r.brightness_pct;continue}
        if(inRange(x,t2m(r.start_time),t2m(r.end_time)))return r.brightness_pct;
      }else if(r.time_basis==='sunset'){
        if(inRange(x,(SUNSET+off+1440)%1440,t2m(r.end_time)??SUNRISE))return r.brightness_pct;
      }else if(r.time_basis==='sunrise'){
        if(inRange(x,t2m(r.start_time)??SUNSET,(SUNRISE+off+1440)%1440))return r.brightness_pct;
      }
    }
    return fb;
  };
  const segs=[];
  for(let x=0;x<1440;x+=15){
    const l=level(x);
    const last=segs[segs.length-1];
    if(last&&last.l===l)last.e=x+15;else segs.push({s:x,e:x+15,l});
  }
  const hm=m=>`${String(Math.floor(m/60)%24).padStart(2,'0')}:${String(m%60).padStart(2,'0')}`;
  return `<div class="timeline">${segs.filter(s=>s.l!=null).map(s=>`<div class="seg-b" style="left:${s.s/14.4}%;width:${(s.e-s.s)/14.4}%;background:rgba(242,177,0,${(.2+.8*s.l/100).toFixed(2)})" title="${hm(s.s)}–${hm(s.e)}: ${s.l}%">${(s.e-s.s)>=90?s.l+'%':''}</div>`).join('')}</div>
    <div class="timeline-axis">${['00','03','06','09','12','15','18','21','24'].map(h=>`<span>${h}</span>`).join('')}</div>`;
}

async function scenarios(){
  const v=$('#view');
  await syncContext();
  let tab=SS.getItem('scTab')||'list';
  v.innerHTML=`
    <div class="page-head"><p>Розклади яскравості за часом доби та сходом/заходом сонця, «світлова хвиля» за датчиками руху</p>
      <div class="btn-group" id="scActs"></div></div>
    <div class="tabs" role="tablist">
      <button data-t="list" class="${tab==='list'?'on':''}">${icon('list')}Сценарії</button>
      <button data-t="assign" class="${tab==='assign'?'on':''}">${icon('road')}Призначення вулицям</button>
    </div>
    <div id="scBody"></div>`;
  $$('.tabs button').forEach(b=>b.onclick=()=>{$$('.tabs button').forEach(x=>x.classList.toggle('on',x===b));tab=b.dataset.t;SS.setItem('scTab',tab);render()});
  const reload=async()=>{await syncContext(true);render()};

  const render=async()=>{
    const box=$('#scBody');if(!box)return;
    $('#scActs').innerHTML=isDispatcher()?(tab==='list'?`<button class="btn primary" id="scAdd">${icon('plus')}Новий сценарій</button>`:`<button class="btn primary" id="zaAdd">${icon('plus')}Призначити</button>`):'';
    if($('#scAdd'))$('#scAdd').onclick=()=>openScenarioModal(null,reload);
    if($('#zaAdd'))$('#zaAdd').onclick=()=>openAssignScenarioModal(render);
    if(tab==='list'){
      box.innerHTML=`<div class="toolbar"><div class="seg" id="scF"><button data-v="" class="on">Усі</button><button data-v="true">Активні</button><button data-v="false">Вимкнені</button></div></div><div id="scList">${skeletonRows(3,4)}</div>`;
      let flt='';
      const draw=async()=>{
        try{
          const d=await api('/dimming-scenarios',{q:{page_size:100,is_active:flt}});
          const assigned={};
          try{(await api('/dimming-scenarios/zone-assignments',{q:{page_size:500}})).items.forEach(a=>{(assigned[a.scenario_id]=assigned[a.scenario_id]||[]).push(a)})}catch{}
          $('#scList').innerHTML=d.items.length?`<div class="grid-2">${d.items.map(s=>`
            <div class="card">
              <div class="card-head">
                <div><h3>${esc(s.scenario_name)} <span class="id">#${s.scenario_id}</span></h3>
                  <div class="btn-group" style="margin-top:6px">${s.is_active?'<span class="badge ok">Активний</span>':'<span class="badge mute">Вимкнено</span>'}
                  ${s.wave_enabled?`<span class="chip">${icon('wave')}хвиля ${s.wave_boost_pct??100}% · ${s.wave_luminaires_count??3} св. · ${s.wave_duration_sec||30} с</span>`:''}
                  <span class="chip">${icon('road')}${(assigned[s.scenario_id]||[]).length} вулиць</span></div></div>
                ${isDispatcher()?`<div class="btn-group"><button class="btn sm ghost icon" data-edit="${s.scenario_id}" title="Редагувати">${icon('edit')}</button><button class="btn sm ghost icon danger-ghost" data-del="${s.scenario_id}" title="Видалити">${icon('trash')}</button></div>`:''}
              </div>
              ${s.description?`<p class="mut small">${esc(s.description)}</p>`:''}
              ${scenarioTimeline(s.rules||[])}
              <details style="margin-top:10px"><summary class="small mut" style="cursor:pointer">Правила (${(s.rules||[]).length})</summary>
                <table style="margin-top:6px"><thead><tr><th>Базис</th><th>Початок</th><th>Кінець</th><th class="num">Зміщ., хв</th><th class="num">Яскравість</th></tr></thead>
                <tbody>${(s.rules||[]).map(r=>`<tr><td>${esc(tr('time_basis',r.time_basis))}</td><td>${esc((r.start_time||'—').slice(0,5))}</td><td>${esc((r.end_time||'—').slice(0,5))}</td><td class="num">${r.offset_min||0}</td><td class="num"><b>${r.brightness_pct}%</b></td></tr>`).join('')}</tbody></table></details>
            </div>`).join('')}</div><p class="small mut" style="margin-top:10px">${icon('info')} Шкала доби орієнтовна: схід/захід сонця прийнято 06:30 / 18:00, фактично планувальник розраховує їх для координат зони.</p>`
            :`<div class="card">${emptyState('sliders','Сценаріїв поки немає',isDispatcher()?'Створіть сценарій і призначте його вулицям.':'')}</div>`;
          box.querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>openScenarioModal(d.items.find(x=>x.scenario_id===+b.dataset.edit),reload));
          box.querySelectorAll('[data-del]').forEach(b=>b.onclick=async()=>{
            const sc=d.items.find(x=>x.scenario_id===+b.dataset.del);
            if(!await confirmDialog({title:'Видалити сценарій?',message:`«${sc?.scenario_name}» буде видалено разом із правилами.`,confirmText:'Видалити',danger:true}))return;
            try{await api(`/dimming-scenarios/${b.dataset.del}`,{method:'DELETE'});toast('Сценарій видалено','ok');reload()}catch(e){toast(e.message)}
          });
        }catch(e){$('#scList').innerHTML=`<div class="card">${emptyState('alert','Помилка завантаження',e.message)}</div>`}
      };
      $$('#scF button').forEach(b=>b.onclick=()=>{$$('#scF button').forEach(x=>x.classList.toggle('on',x===b));flt=b.dataset.v;draw()});
      draw();
    }else{
      const scOpts=Object.values(CTX.scenarios).map(s=>`<option value="${s.scenario_id}">${esc(s.scenario_name)}</option>`).join('');
      box.innerHTML=`<div class="toolbar"><select id="zaZone">${zoneOptions('','Усі вулиці')}</select><select id="zaScen"><option value="">Усі сценарії</option>${scOpts}</select></div><div id="zaTbl">${skeletonRows(4,4)}</div>`;
      const draw=async()=>{
        try{
          const d=await api('/dimming-scenarios/zone-assignments',{q:{zone_id:$('#zaZone').value,scenario_id:$('#zaScen').value,page_size:200}});
          const now=today();
          $('#zaTbl').innerHTML=d.items.length?`<div class="table-wrap"><table><thead><tr><th>Вулиця / зона</th><th>Сценарій</th><th>Діє з</th><th>Діє до</th><th>Статус</th>${isDispatcher()?'<th></th>':''}</tr></thead><tbody>${d.items.map(a=>{
            const act=a.valid_from<=now&&(!a.valid_to||a.valid_to>=now),fut=a.valid_from>now;
            return `<tr><td>${renderZoneRef(a.zone_id)}</td><td>${renderScenarioRef(a.scenario_id)}</td><td>${fmtDate(a.valid_from)}</td><td>${a.valid_to?fmtDate(a.valid_to):'<span class="mut">безстроково</span>'}</td>
              <td>${act?'<span class="badge ok">діє</span>':fut?'<span class="badge info">заплановано</span>':'<span class="badge mute">завершено</span>'}</td>
              ${isDispatcher()?`<td class="acts"><button class="btn sm ghost icon danger-ghost" data-z="${a.zone_id}" data-s="${a.scenario_id}" data-f="${a.valid_from}" title="Видалити">${icon('trash')}</button></td>`:''}</tr>`}).join('')}</tbody></table></div>`
            :`<div class="card">${emptyState('road','Призначень не знайдено')}</div>`;
          box.querySelectorAll('[data-z]').forEach(b=>b.onclick=async()=>{
            if(!await confirmDialog({title:'Видалити призначення?',message:`${CTX.zones[b.dataset.z]?.zone_name||'Зона'} — ${CTX.scenarios[b.dataset.s]?.scenario_name||'сценарій'} з ${fmtDate(b.dataset.f)}`,confirmText:'Видалити',danger:true}))return;
            try{await api(`/dimming-scenarios/zone-assignments/${b.dataset.z}/${b.dataset.s}/${b.dataset.f}`,{method:'DELETE'});toast('Призначення видалено','ok');draw()}catch(e){toast(e.message)}
          });
        }catch(e){$('#zaTbl').innerHTML=`<div class="card">${emptyState('alert','Помилка завантаження',e.message)}</div>`}
      };
      $('#zaZone').onchange=draw;$('#zaScen').onchange=draw;
      draw();
    }
  };
  render();
  return render;
}

function openScenarioModal(sc,onDone){
  const rules=sc?.rules?.length?sc.rules:[{time_basis:'sunset',start_time:null,end_time:'23:00:00',offset_min:0,brightness_pct:100},{time_basis:'fixed',start_time:'23:00:00',end_time:'05:00:00',offset_min:0,brightness_pct:40}];
  const ruleRow=r=>`<div class="rule-row">
      <select class="rb" aria-label="Базис часу">${enumOptions('time_basis',['fixed','sunset','sunrise'],r.time_basis)}</select>
      <input class="rs" type="time" value="${esc((r.start_time||'').slice(0,5))}" aria-label="Початок">
      <input class="re" type="time" value="${esc((r.end_time||'').slice(0,5))}" aria-label="Кінець">
      <input class="ro" type="number" value="${r.offset_min??0}" aria-label="Зміщення, хв">
      <input class="rp" type="number" min="0" max="100" value="${r.brightness_pct??100}" required aria-label="Яскравість, %">
      <button type="button" class="btn sm ghost icon danger-ghost rmRule" title="Прибрати">${icon('x')}</button></div>`;
  openModal(sc?`Сценарій «${sc.scenario_name}»`:'Новий сценарій димування',`
    <form id="scForm" class="form-grid">
      <label class="field full"><span class="field-label">Назва</span><input name="scenario_name" required value="${esc(sc?.scenario_name??'')}"></label>
      <label class="field full"><span class="field-label">Опис</span><textarea name="description" style="min-height:60px">${esc(sc?.description??'')}</textarea></label>
      <label class="switch full"><input type="checkbox" name="is_active" ${sc?.is_active!==false?'checked':''}> Активний</label>
      <div class="full">
        <div class="card-head" style="margin-bottom:8px"><b>Правила яскравості</b><button type="button" class="btn sm" id="addRule">${icon('plus')}Правило</button></div>
        <div class="rule-head"><span>Базис</span><span>Початок</span><span>Кінець</span><span>Зміщ., хв</span><span>Яскр., %</span><span></span></div>
        <div id="rulesWrap">${rules.map(ruleRow).join('')}</div>
        <div class="field-hint">Правила перевіряються згори вниз — спрацьовує перше, що підходить. «Від заходу сонця»: початок = захід + зміщення; «До сходу»: кінець = схід + зміщення.</div>
        <div id="tlPrev" style="margin-top:10px"></div>
      </div>
      <hr class="full" style="margin:4px 0">
      <label class="switch full"><input type="checkbox" name="wave_enabled" ${sc?.wave_enabled?'checked':''}> «Світлова хвиля» — підсвічувати світильники попереду за датчиком руху</label>
      <div class="full form-grid" id="waveBox" style="grid-template-columns:repeat(3,1fr)">
        <label class="field"><span class="field-label">Яскравість хвилі, %</span><input name="wave_boost_pct" type="number" min="0" max="100" value="${esc(sc?.wave_boost_pct??100)}"></label>
        <label class="field"><span class="field-label">Світильників попереду</span><input name="wave_luminaires_count" type="number" min="1" max="10" value="${esc(sc?.wave_luminaires_count??3)}"></label>
        <label class="field"><span class="field-label">Тривалість, с</span><input name="wave_duration_sec" type="number" min="1" max="3600" value="${esc(sc?.wave_duration_sec??30)}"></label>
      </div>
      ${formActions('Зберегти сценарій')}
    </form>`,box=>{
    const wrap=box.querySelector('#rulesWrap'),f=box.querySelector('#scForm');
    const parse=()=>Array.from(wrap.querySelectorAll('.rule-row')).map(row=>({
      time_basis:row.querySelector('.rb').value,start_time:row.querySelector('.rs').value||null,end_time:row.querySelector('.re').value||null,
      offset_min:Number(row.querySelector('.ro').value||0),brightness_pct:Number(row.querySelector('.rp').value)}));
    const prev=()=>box.querySelector('#tlPrev').innerHTML=scenarioTimeline(parse());
    const bind=()=>{wrap.querySelectorAll('.rmRule').forEach(b=>b.onclick=()=>{if(wrap.children.length>1){b.parentElement.remove();prev()}else toast('Потрібне хоча б одне правило','info')})};
    bind();prev();
    wrap.addEventListener('input',prev);wrap.addEventListener('change',prev);
    box.querySelector('#addRule').onclick=()=>{wrap.insertAdjacentHTML('beforeend',ruleRow({time_basis:'fixed',start_time:'05:00',end_time:'07:00',offset_min:0,brightness_pct:70}));bind();prev()};
    const waveToggle=()=>box.querySelector('#waveBox').style.opacity=f.wave_enabled.checked?1:.45;
    f.wave_enabled.onchange=waveToggle;waveToggle();
    f.onsubmit=e=>{
      e.preventDefault();
      const rs=parse();
      if(rs.some(r=>isNaN(r.brightness_pct)||r.brightness_pct<0||r.brightness_pct>100))return toast('Яскравість у правилах має бути від 0 до 100%');
      const n=v=>v===''?null:Number(v);
      const body={scenario_name:f.scenario_name.value.trim(),description:f.description.value.trim()||null,is_active:f.is_active.checked,
        wave_enabled:f.wave_enabled.checked,wave_boost_pct:n(f.wave_boost_pct.value),wave_duration_sec:n(f.wave_duration_sec.value),
        wave_luminaires_count:n(f.wave_luminaires_count.value)??3,rules:rs.map(r=>({...r,start_time:r.start_time&&r.start_time.length===5?r.start_time+':00':r.start_time,end_time:r.end_time&&r.end_time.length===5?r.end_time+':00':r.end_time}))};
      if(!body.scenario_name)return toast('Вкажіть назву сценарію');
      busy(f.querySelector('[type=submit]'),async()=>{
        try{
          if(sc)await api(`/dimming-scenarios/${sc.scenario_id}`,{method:'PATCH',body});
          else await api('/dimming-scenarios',{method:'POST',body});
          toast('Сценарій збережено','ok');closeModal();onDone();
        }catch(err){toast(err.message)}
      });
    };
  },{size:'lg'});
}

async function openAssignScenarioModal(onDone){
  await syncContext();
  const scOpts=Object.values(CTX.scenarios).filter(s=>s.is_active!==false).map(s=>`<option value="${s.scenario_id}">${esc(s.scenario_name)}</option>`).join('');
  openModal('Призначити сценарій вулиці',`
    <form id="zaForm" class="form-grid">
      <label class="field full"><span class="field-label">Вулиця / зона</span><select name="zone_id" required>${zoneOptions()}</select></label>
      <label class="field full"><span class="field-label">Сценарій</span><select name="scenario_id" required><option value="">— оберіть сценарій —</option>${scOpts}</select></label>
      <label class="field"><span class="field-label">Діє з</span><input name="valid_from" type="date" required value="${today()}"></label>
      <label class="field"><span class="field-label">Діє до <span class="mut small">(необов’язково)</span></span><input name="valid_to" type="date"></label>
      ${formActions('Призначити')}
    </form>`,box=>{
    const f=box.querySelector('#zaForm');
    f.onsubmit=e=>{
      e.preventDefault();
      if(!f.checkValidity())return f.reportValidity();
      if(f.valid_to.value&&f.valid_to.value<f.valid_from.value)return toast('Дата завершення раніше за дату початку');
      busy(f.querySelector('[type=submit]'),async()=>{
        try{
          await api('/dimming-scenarios/zone-assignments',{method:'POST',body:{zone_id:+f.zone_id.value,scenario_id:+f.scenario_id.value,valid_from:f.valid_from.value,valid_to:f.valid_to.value||null}});
          toast('Сценарій призначено','ok');closeModal();onDone();
        }catch(err){toast(err.message)}
      });
    };
  },{size:'sm'});
}

async function energy(){
  await syncContext();
  const v=$('#view');
  const st=prefs.get('energyRange',30);
  if(!$('#ef')){
    v.innerHTML=`
      <div class="toolbar">
        <div class="seg" id="eRange">${[7,30,90].map(d=>`<button data-d="${d}" class="${st===d?'on':''}">${d} днів</button>`).join('')}</div>
        <input type="date" id="ef" value="${daysAgo(st)}"><span class="mut">—</span><input type="date" id="et" value="${today()}">
        <select id="ez">${zoneOptions('','Усі вулиці')}</select>
        <span class="grow"></span>
        <button class="btn ghost icon" id="eg" title="Оновити">${icon('refresh')}</button>
      </div>
      <div id="eBody">${skeletonCards(4)}</div>`;
    $$('#eRange button').forEach(b=>b.onclick=()=>{$$('#eRange button').forEach(x=>x.classList.toggle('on',x===b));prefs.set('energyRange',+b.dataset.d);$('#ef').value=daysAgo(+b.dataset.d);$('#et').value=today();energy()});
    ['#ef','#et'].forEach(s=>$(s).onchange=()=>{$$('#eRange button').forEach(x=>x.classList.remove('on'));energy()});
    $('#ez').onchange=()=>energy();
    $('#eg').onclick=()=>energy();
  }
  const from=$('#ef').value,to=$('#et').value,zone_id=$('#ez').value;
  if(from>to){toast('Початок періоду пізніше за кінець');return}
  try{
    const [sum,agg,days]=await Promise.all([
      api('/energy-savings/summary',{q:{from_date:from,to_date:to}}),
      api('/energy-savings/aggregate',{q:{from_date:from,to_date:to,zone_id}}),
      energyByDay(from,to,zone_id)
    ]);
    if(!$('#eBody'))return;
    const totA=agg.reduce((a,r)=>a+r.total_actual_kwh,0),totB=agg.reduce((a,r)=>a+r.total_baseline_kwh,0),totS=agg.reduce((a,r)=>a+r.total_savings_kwh,0),totC=agg.reduce((a,r)=>a+r.total_co2_saved_kg,0);
    const k=zone_id?{a:totA,b:totB,s:totS,c:totC,p:totB?totS/totB*100:0}:{a:sum.total_actual_kwh,b:sum.total_baseline_kwh,s:sum.total_savings_kwh,c:sum.total_co2_saved_kg,p:sum.savings_percent};
    $('#eBody').innerHTML=`
      <div class="kpis">
        ${kpiCard({label:'Фактичне споживання',value:num(k.a,1),unit:'кВт·год',ic:'zap',tone:'info'})}
        ${kpiCard({label:'Без димування було б',value:num(k.b,1),unit:'кВт·год',ic:'lamp',tone:'lamp'})}
        ${kpiCard({label:'Зекономлено',value:num(k.s,1),unit:'кВт·год',ic:'leaf',tone:'ok',meter:k.p,sub:`${num(k.p,1)}% від базового споживання`})}
        ${kpiCard({label:'Скорочення CO₂',value:num(k.c,1),unit:'кг',ic:'leaf',tone:'ok'})}
      </div>
      <div class="card" style="margin-bottom:16px"><div class="card-head"><h3>${icon('activity')}Споживання по днях, кВт·год</h3><span class="small mut">висота стовпчика — споживання без димування</span></div>${barChart(days,ENERGY_SERIES,{unit:'кВт·год',height:240})}</div>
      <div class="card flush"><div class="card-head"><h3>${icon('road')}По вулицях</h3>
        <button class="btn sm" id="eCsv">${icon('download')}CSV</button></div>
        ${agg.length?`<div style="overflow:auto"><table><thead><tr><th>Вулиця / зона</th><th class="num">Факт, кВт·год</th><th class="num">База, кВт·год</th><th class="num">Економія, кВт·год</th><th>Економія, %</th><th class="num">CO₂, кг</th><th class="num">Днів</th></tr></thead>
        <tbody>${agg.sort((a,b)=>b.total_savings_kwh-a.total_savings_kwh).map(r=>`<tr><td>${renderZoneRef(r.zone_id,r.zone_name)}</td><td class="num">${num(r.total_actual_kwh,2)}</td><td class="num">${num(r.total_baseline_kwh,2)}</td><td class="num"><b class="ok-t">${num(r.total_savings_kwh,2)}</b></td>
          <td><div class="bright"><span class="bar"><i style="width:${Math.min(100,r.avg_savings_percent)}%;background:var(--ok)"></i></span><b>${num(r.avg_savings_percent,1)}%</b></div></td><td class="num">${num(r.total_co2_saved_kg,2)}</td><td class="num">${r.days_count}</td></tr>`).join('')}</tbody></table></div>`
        :emptyState('leaf','За цей період даних немає','Розрахунок економії виконується щодня планувальником.')}</div>`;
    if($('#eCsv'))$('#eCsv').onclick=()=>{
      const rows=[['Вулиця','Факт, кВт·год','База, кВт·год','Економія, кВт·год','Економія, %','CO2, кг','Днів'],...agg.map(r=>[r.zone_name,r.total_actual_kwh,r.total_baseline_kwh,r.total_savings_kwh,r.avg_savings_percent,r.total_co2_saved_kg,r.days_count])];
      const csv='﻿'+rows.map(r=>r.map(x=>`"${String(x).replace(/"/g,'""')}"`).join(';')).join('\n');
      const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));a.download=`energy_${from}_${to}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
    };
  }catch(e){if($('#eBody'))$('#eBody').innerHTML=`<div class="card">${emptyState('alert','Не вдалося розрахувати',e.message)}</div>`}
}

async function reports(){
  const v=$('#view');
  let meta={report_types:[],formats:['PDF','Excel']};
  try{meta=await api('/reports/types/list')}catch{}
  const typeLabel=t=>(meta.report_types.find(x=>x.value===t)||{}).label||t;
  v.innerHTML=`
    <div class="page-head"><p>Звіти про стан мережі, аварії та економію енергії у форматах PDF і Excel</p>
      <button class="btn primary" id="rpNew">${icon('plus')}Сформувати звіт</button></div>
    <div class="toolbar"><select id="rpType"><option value="">Усі типи звітів</option>${meta.report_types.map(t=>`<option value="${esc(t.value)}">${esc(t.label)}</option>`).join('')}</select>
      <span class="grow"></span><button class="btn ghost icon" id="rpRef" title="Оновити">${icon('refresh')}</button></div>
    <div id="rpTbl">${skeletonRows(5,5)}</div>`;

  const load=async()=>{
    try{
      const d=await api('/reports',{q:{report_type:$('#rpType').value,page_size:50}});
      if(!$('#rpTbl'))return;
      $('#rpTbl').innerHTML=d.items.length?`<div class="table-wrap"><table><thead><tr><th>Звіт</th><th>Період</th><th>Формат</th><th>Створено</th><th></th></tr></thead><tbody>${d.items.map(r=>`<tr>
        <td><div class="ref"><div class="ref-main">${esc(typeLabel(r.report_type))}</div><div class="ref-sub"><span class="id">#${r.report_id}</span></div></div></td>
        <td>${fmtDate(r.period_from)} — ${fmtDate(r.period_to)}</td>
        <td><span class="chip">${icon('file')}${esc(r.file_format)}</span></td>
        <td>${timeCell(r.created_at)}</td>
        <td class="acts"><div class="btn-group">${r.file_path?`<button class="btn xs" data-dl="${r.report_id}">${icon('download')}Завантажити</button>`:'<span class="badge warn">не сформовано</span>'}
          ${isAdmin()?`<button class="btn sm ghost icon danger-ghost" data-del="${r.report_id}" title="Видалити">${icon('trash')}</button>`:''}</div></td></tr>`).join('')}</tbody></table></div>`
        :`<div class="card">${emptyState('file','Звітів ще немає','Сформуйте перший звіт — файл одразу буде доступний для завантаження.')}</div>`;
      v.querySelectorAll('[data-dl]').forEach(b=>b.onclick=()=>busy(b,async()=>{try{await apiDownload(`/reports/${b.dataset.dl}/download`)}catch(e){toast(e.message)}}));
      v.querySelectorAll('[data-del]').forEach(b=>b.onclick=async()=>{
        if(!await confirmDialog({title:'Видалити звіт?',message:'Запис і файл звіту буде видалено.',confirmText:'Видалити',danger:true}))return;
        try{await api(`/reports/${b.dataset.del}`,{method:'DELETE'});toast('Звіт видалено','ok');load()}catch(e){toast(e.message)}
      });
    }catch(e){$('#rpTbl').innerHTML=`<div class="card">${emptyState('alert','Помилка завантаження',e.message)}</div>`}
  };

  $('#rpNew').onclick=()=>{
    openModal('Новий звіт',`
      <form id="rpForm" class="form-grid">
        <label class="field full"><span class="field-label">Тип звіту</span><select name="report_type">${meta.report_types.map(t=>`<option value="${esc(t.value)}">${esc(t.label)}</option>`).join('')}</select></label>
        <div class="field full"><span class="field-label">Період</span><div class="presets">${[['7 днів',7],['30 днів',30],['Квартал',90],['Рік',365]].map(([l,d])=>`<button type="button" class="btn sm" data-days="${d}">${l}</button>`).join('')}</div></div>
        <label class="field"><span class="field-label">З</span><input name="period_from" type="date" required value="${daysAgo(30)}"></label>
        <label class="field"><span class="field-label">По</span><input name="period_to" type="date" required value="${today()}"></label>
        <div class="field full"><span class="field-label">Формат</span><div class="seg" id="rpFmt">${meta.formats.map((f,i)=>`<button type="button" data-v="${esc(f)}" class="${i?'':'on'}">${esc(f)}</button>`).join('')}</div></div>
        ${formActions(icon('file')+'Сформувати')}
      </form>`,box=>{
      const f=box.querySelector('#rpForm');let format=meta.formats[0];
      box.querySelectorAll('[data-days]').forEach(b=>b.onclick=()=>{f.period_from.value=daysAgo(+b.dataset.days);f.period_to.value=today()});
      box.querySelectorAll('#rpFmt button').forEach(b=>b.onclick=()=>{format=b.dataset.v;box.querySelectorAll('#rpFmt button').forEach(x=>x.classList.toggle('on',x===b))});
      f.onsubmit=e=>{
        e.preventDefault();
        if(f.period_from.value>f.period_to.value)return toast('Початок періоду пізніше за кінець');
        busy(f.querySelector('[type=submit]'),async()=>{
          try{
            const r=await api('/reports',{method:'POST',body:{report_type:f.report_type.value,period_from:f.period_from.value,period_to:f.period_to.value,file_format:format}});
            closeModal();load();
            if(r.file_path){toast('Звіт сформовано','ok');try{await apiDownload(`/reports/${r.report_id}/download`)}catch{}}
            else toast('Заявку створено, файл формується','info');
          }catch(err){toast(err.message)}
        });
      };
    },{size:'sm'});
  };
  $('#rpType').onchange=load;
  $('#rpRef').onclick=ev=>busy(ev.currentTarget,load);
  load();
  return load;
}
