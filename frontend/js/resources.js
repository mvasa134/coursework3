const ST={
  luminaire:['normal','alarm','no_link'],
  ctrl:['online','offline'],
  sensor:['motion','light'],
  inc:['open','in_progress','verifying','resolved'],
  sev:['low','medium','high','critical'],
  wo:['new','assigned','in_progress','verifying','closed'],
  cmdSrc:['schedule','wave','manual'],
  cmdSt:['pending','sent','confirmed','failed'],
  param:['voltage','current','power','temperature'],
  notifSt:['queued','sent','failed'],
  notifEv:['incident_new','wo_assigned','closure_confirmed','closure_rejected','closure_expired','incident_auto_resolved','wo_incident_added','link_lost','link_restored','test'],
  mode:['normal','holiday','curfew']
};
const OPT_FIELD={state:'state',status:'status',severity:'severity',sensor_type:'sensor_type',source:'source',parameter_name:'parameter_name',mode:'mode',event_type:'event_type'};

const LABELS={
  luminaire_id:'Світильник',luminaire_loc:'Світильник / розташування',
  controller_id:'Контролер (ШУВО)',controller_loc:'Контролер / вулиця',
  zone_id:'Вулиця / зона',zone_loc:'Вулиця / зона',
  sensor_id:'Датчик',sensor_loc:'Датчик / місце встановлення',
  incident_id:'Аварія',work_order_id:'Наряд',scenario_id:'Сценарій',threshold_id:'Поріг',
  command_id:'Команда',telemetry_id:'Запис',event_id:'Подія',notification_id:'Сповіщення',
  audit_id:'Запис',user_id:'Користувач',assigned_to:'Інженер',position_no:'Позиція',
  rated_power_w:'Потужність, Вт',current_brightness_pct:'Яскравість',brightness_pct:'Яскравість',
  state:'Стан',status:'Статус',severity:'Критичність',incident_type:'Тип аварії',
  measured_value:'Значення',detected_at:'Виявлено',resolved_at:'Вирішено',
  zone_name:'Вулиця / зона',description:'Опис',latitude:'Широта',longitude:'Довгота',
  coords:'Координати',serial_number:'Серійний №',ip_address:'IP-адреса',firmware_version:'Прошивка',
  last_seen_at:'Останній зв’язок',sensor_type:'Тип датчика',is_active:'Активний',
  voltage_v:'Напруга, В',current_a:'Струм, А',power_w:'Потужність, Вт',temperature_c:'Температура, °C',
  measured_at:'Час виміру',reading_value:'Показник',recorded_at:'Записано',
  source:'Джерело',priority:'Пріоритет',created_at:'Створено',executed_at:'Виконано',
  scenario_name:'Назва сценарію',parameter_name:'Параметр',min_value:'Мін.',max_value:'Макс.',
  message:'Повідомлення',channel_id:'Канал',sent_at:'Надіслано',
  notif:'Подія',channel_name:'Канал',user_name:'Отримувач',event_type:'Тип події',
  action_type:'Дія',entity_name:'Сутність',entity_id:'Об’єкт',resolution_note:'Примітка інженера',
  wo_info:'Наряд',wo_incs:'Аварії',assignee_name:'Інженер',is_auto:'Тип наряду',controller_serial:'ШУВО',
  mode:'Режим',min_brightness_pct:'Мін. яскравість',from_time:'З',to_time:'По',
  records_count:'Записів',avg_power_w:'Сер. потужність, Вт',min_power_w:'Мін. потужність, Вт',max_power_w:'Макс. потужність, Вт',
  avg_voltage_v:'Сер. напруга, В',min_voltage_v:'Мін. напруга, В',max_voltage_v:'Макс. напруга, В',avg_current_a:'Сер. струм, А'
};
const lbl=k=>LABELS[k]||k;

const R={
  luminaires:{
    t:'Світильники',icon:'lamp',p:'/luminaires',desc:'Реєстр світильників мережі з поточним станом і яскравістю',
    f:[['controller_serial','text','Серійний № ШУВО'],['zone_name','text','Вулиця'],['state',ST.luminaire]],
    c:['luminaire_loc','rated_power_w','current_brightness_pct','state'],
    canCreate:isAdmin,canEdit:isAdmin,canDelete:isAdmin,
    fields:[
      {n:'controller_id',l:'Контролер (ШУВО / вулиця)',t:'ctrl_select',req:1,full:1},
      {n:'position_no',l:'Номер позиції на лінії',t:'number',req:1,min:1},
      {n:'rated_power_w',l:'Номінальна потужність, Вт',t:'number',step:'0.1',req:1,def:100,min:0},
      {n:'latitude',l:'Широта',t:'number',step:'0.000001',req:1},
      {n:'longitude',l:'Довгота',t:'number',step:'0.000001',req:1},
      {n:'current_brightness_pct',l:'Яскравість, %',t:'number',def:70,min:0,max:100},
      {n:'state',l:'Стан',t:'select',opts:ST.luminaire,def:'normal',of:'state'}
    ]
  },
  incidents:{
    t:'Аварії',icon:'alert',p:'/incidents',desc:'Аварії, виявлені автоматичною діагностикою телеметрії',
    f:[['controller_serial','text','Серійний № ШУВО'],['zone_name','text','Вулиця'],['status',ST.inc],['severity',ST.sev]],
    c:['incident_id','luminaire_loc','incident_type','severity','measured_value','status','detected_at','wo_info'],
    select:r=>isDispatcher()&&r.status!=='resolved'&&!r.work_order_id
  },
  workorders:{
    t:'Наряди на ремонт',icon:'wrench',p:'/work-orders',desc:'Наряди інженерам на усунення аварій',
    f:[['controller_serial','text','Серійний № ШУВО'],['zone_name','text','Вулиця'],['status',ST.wo]],
    c:['work_order_id','wo_incs','luminaire_loc','assignee_name','is_auto','status','description','resolution_note','created_at'],
    canCreate:isDispatcher,
    fields:[
      {n:'incident_id',l:'Номер аварії',t:'number',req:1},
      {n:'assigned_to',l:'Інженер',t:'engineer'},
      {n:'description',l:'Опис робіт',t:'textarea',full:1}
    ]
  },
  zones:{
    t:'Вулиці та зони',icon:'road',p:'/zones',desc:'Зони освітлення, їхні режими роботи та координати',
    f:[],
    c:['zone_loc','mode','min_brightness_pct','description','coords'],
    canCreate:isAdmin,canEdit:isAdmin,canDelete:isAdmin,
    fields:[
      {n:'zone_name',l:'Назва вулиці / зони',t:'text',req:1,full:1},
      {n:'description',l:'Опис',t:'textarea',full:1},
      {n:'latitude',l:'Широта центру',t:'number',step:'0.000001',req:1},
      {n:'longitude',l:'Довгота центру',t:'number',step:'0.000001',req:1},
      {n:'min_brightness_pct',l:'Мінімальна яскравість димування, %',t:'number',def:10,min:0,max:100}
    ]
  },
  controllers:{
    t:'Контролери (ШУВО)',icon:'cpu',p:'/controllers',desc:'Шафи управління вуличним освітленням',
    f:[['zone_name','text','Вулиця'],['status',ST.ctrl]],
    c:['controller_loc','ip_address','firmware_version','status','last_seen_at'],
    canCreate:isAdmin,canEdit:isAdmin,canDelete:isAdmin,
    fields:[
      {n:'zone_id',l:'Вулиця / зона',t:'zone_select',req:1,full:1},
      {n:'serial_number',l:'Серійний номер',t:'text',req:1,createOnly:1},
      {n:'ip_address',l:'IP-адреса',t:'text'},
      {n:'firmware_version',l:'Версія прошивки',t:'text'},
      {n:'status',l:'Статус',t:'select',opts:ST.ctrl,editOnly:1,of:'status'},
      {n:'is_simulator',l:'Симулятор (тестовий контролер)',t:'checkbox',def:false}
    ]
  },
  sensors:{
    t:'Датчики',icon:'radar',p:'/sensors',desc:'Датчики руху та освітленості',
    f:[['controller_serial','text','Серійний № ШУВО'],['zone_name','text','Вулиця'],['sensor_type',ST.sensor]],
    c:['sensor_loc','sensor_type','is_active'],
    canCreate:isAdmin,canEdit:isAdmin,canDelete:isAdmin,
    fields:[
      {n:'controller_id',l:'Контролер (ШУВО / вулиця)',t:'ctrl_select',req:1,full:1},
      {n:'luminaire_id',l:'Прив’язка до світильника',t:'lum_select',full:1},
      {n:'sensor_type',l:'Тип датчика',t:'select',opts:ST.sensor,req:1,of:'sensor_type'},
      {n:'is_active',l:'Активний',t:'checkbox',def:true}
    ]
  },
  sensorevents:{
    t:'Події датчиків',icon:'activity',p:'/sensor-events',desc:'Спрацювання датчиків руху та виміри освітленості',
    f:[['sensor_id','sensor_select'],['from_time','datetime-local'],['to_time','datetime-local']],
    c:['event_id','sensor_loc','reading_value','recorded_at'],
    canCreate:isDispatcher,
    fields:[
      {n:'sensor_id',l:'Датчик',t:'sensor_select',req:1,full:1},
      {n:'reading_value',l:'Значення (1/0 — рух, люкси — освітленість)',t:'number',step:'0.01',req:1,full:1}
    ]
  },
  telemetry:{
    t:'Телеметрія',icon:'gauge',p:'/telemetry',desc:'Виміри напруги, струму, потужності та температури',
    f:[['luminaire_id','lum_select'],['controller_serial','text','Серійний № ШУВО'],['zone_name','text','Вулиця'],['from_time','datetime-local'],['to_time','datetime-local']],
    c:['telemetry_id','luminaire_loc','voltage_v','current_a','power_w','brightness_pct','temperature_c','measured_at']
  },
  commands:{
    t:'Команди яскравості',icon:'send',p:'/brightness-commands',desc:'Журнал команд, надісланих на ШУВО',
    f:[['controller_serial','text','Серійний № ШУВО'],['zone_name','text','Вулиця'],['source',ST.cmdSrc],['status',ST.cmdSt]],
    c:['command_id','luminaire_loc','brightness_pct','source','priority','status','created_at'],
    canCreate:isDispatcher,
    fields:[
      {n:'luminaire_id',l:'Світильник',t:'lum_select',req:1,full:1},
      {n:'brightness_pct',l:'Яскравість, %',t:'number',req:1,def:100,min:0,max:100},
      {n:'priority',l:'Пріоритет (1–255)',t:'number',def:3,min:1,max:255},
      {n:'source',l:'Джерело команди',t:'select',opts:ST.cmdSrc,def:'manual',of:'source'}
    ]
  },
  thresholds:{
    t:'Пороги діагностики',icon:'sliders',p:'/thresholds',desc:'Допустимі межі параметрів — їх порушення створює аварію',
    f:[['parameter_name',ST.param],['severity',ST.sev]],
    c:['threshold_id','parameter_name','min_value','max_value','severity','description'],
    canCreate:isAdmin,canEdit:isAdmin,canDelete:isAdmin,
    fields:[
      {n:'parameter_name',l:'Параметр',t:'select',opts:ST.param,req:1,createOnly:1,of:'parameter_name'},
      {n:'severity',l:'Критичність',t:'select',opts:ST.sev,def:'medium',of:'severity'},
      {n:'min_value',l:'Мінімальне значення',t:'number',step:'0.001'},
      {n:'max_value',l:'Максимальне значення',t:'number',step:'0.001'},
      {n:'description',l:'Опис порогу',t:'textarea',full:1}
    ]
  },
  notifications:{
    t:'Сповіщення',icon:'bell',p:'/notifications',desc:'Що й кому надіслано в Telegram, на email і в браузер. Канали підключаються в профілі.',
    f:[['event_type',ST.notifEv],['status',ST.notifSt],['incident_id','number','№ аварії']],
    c:['notif','channel_name','user_name','status','created_at']
  },
  audit:{
    t:'Журнал аудиту',icon:'history',p:'/audit-logs',desc:'Хто, що і коли змінював у системі',
    f:[['action_type','text','Дія'],['entity_name','text','Сутність'],['from_time','datetime-local'],['to_time','datetime-local']],
    c:['audit_id','user_id','action_type','entity_name','entity_id','created_at']
  }
};

const sel=(cur,v)=>String(cur??'')===String(v)?'selected':'';
function zoneOptions(cur='',allLabel='— оберіть вулицю / зону —'){
  const list=Object.values(CTX.zones).sort((a,b)=>a.zone_name.localeCompare(b.zone_name,'uk'));
  return `<option value="">${esc(allLabel)}</option>`+list.map(z=>`<option value="${z.zone_id}" ${sel(cur,z.zone_id)}>${esc(z.zone_name)}</option>`).join('');
}
function controllerOptions(cur='',allLabel='— оберіть ШУВО —'){
  const list=Object.values(CTX.controllers).sort((a,b)=>a.serial_number.localeCompare(b.serial_number));
  return `<option value="">${esc(allLabel)}</option>`+list.map(c=>{
    const z=c.zone_name||CTX.zones[c.zone_id]?.zone_name||'';
    return `<option value="${c.controller_id}" ${sel(cur,c.controller_id)}>${esc(c.serial_number)}${z?' · '+esc(z):''}</option>`;
  }).join('');
}
function luminaireOptions(cur='',allLabel='— оберіть світильник —'){
  const list=Object.values(CTX.luminaires).sort((a,b)=>(a.zone_name||'').localeCompare(b.zone_name||'','uk')||a.position_no-b.position_no);
  return `<option value="">${esc(allLabel)}</option>`+list.map(l=>`<option value="${l.luminaire_id}" ${sel(cur,l.luminaire_id)}>${esc(l.zone_name)} · поз. ${l.position_no} · ${esc(l.controller_serial)} (#${l.luminaire_id})</option>`).join('');
}
function sensorOptions(cur='',allLabel='— оберіть датчик —'){
  const list=Object.values(CTX.sensors).sort((a,b)=>a.sensor_id-b.sensor_id);
  return `<option value="">${esc(allLabel)}</option>`+list.map(s=>{
    const l=s.luminaire_id?CTX.luminaires[s.luminaire_id]:null;
    const place=l?`${l.zone_name} · поз. ${l.position_no}`:(s.controller_serial||`ШУВО #${s.controller_id}`);
    return `<option value="${s.sensor_id}" ${sel(cur,s.sensor_id)}>${esc(tr('sensor_type',s.sensor_type))} · ${esc(place)} (#${s.sensor_id})</option>`;
  }).join('');
}
const enumOptions=(field,opts,cur,allLabel)=>(allLabel!=null?`<option value="">${esc(allLabel)}</option>`:'')+opts.map(o=>`<option value="${o}" ${sel(cur,o)}>${esc(tr(field,o))}</option>`).join('');

const brightCell=v=>v==null?'<span class="mut">—</span>':`<span class="bright"><span class="bar"><i style="width:${Math.max(0,Math.min(100,v))}%"></i></span><span class="pct">${esc(v)}%</span></span>`;
const NUM_COLS=new Set(['rated_power_w','voltage_v','current_a','power_w','temperature_c','reading_value','measured_value','min_value','max_value','priority','min_brightness_pct']);
const ID_COLS=new Set(['incident_id','work_order_id','telemetry_id','command_id','event_id','notification_id','audit_id','threshold_id']);
function fmt(k,v,r={}){
  if(k==='luminaire_loc')return renderLuminaireRef(r.luminaire_id,r);
  if(k==='controller_loc')return renderControllerRef(r.controller_id,r);
  if(k==='zone_loc')return renderZoneRef(r.zone_id,r.zone_name);
  if(k==='sensor_loc')return renderSensorRef(r.sensor_id);
  if(k==='coords')return renderCoordPill(r.latitude,r.longitude)||'<span class="mut">—</span>';
  if(k==='wo_info')return woBadge(r);
  if(k==='wo_incs')return woIncidentsCell(r);
  if(k==='notif')return notifCell(r);
  if(k==='channel_name'&&'notification_id' in r)return channelChip(v);
  if(k==='status'&&'detected_at' in r&&'incident_type' in r)return incStatusCell(r);
  if(k==='entity_id'&&r.entity_name&&v){
    const en=String(r.entity_name).toLowerCase();
    if(en==='luminaire')return renderLuminaireRef(v);
    if(en==='controller')return renderControllerRef(v);
    if(en==='zone')return renderZoneRef(v);
  }
  if(k==='mode')return badge('mode',v||'normal')+(r.mode_until?`<div class="small mut">до ${esc(fmtDateTime(r.mode_until))}</div>`:'')+(r.autonomous_mode?`<div class="small mut">${icon('shield')} автономний · ${esc(r.safe_brightness_pct)}%</div>`:'');
  if(v==null||v==='')return '<span class="mut">—</span>';
  if(k==='is_auto')return v?'<span class="chip">авто</span>':'<span class="chip">вручну</span>';
  if(typeof v==='boolean')return v?'<span class="badge ok">так</span>':'<span class="badge mute">ні</span>';
  if(/_at$/.test(k))return timeCell(v);
  if(['state','status','severity'].includes(k))return badge(k,v);
  if(['incident_type','source','sensor_type','parameter_name'].includes(k))return esc(tr(k,v));
  if(k==='current_brightness_pct'||k==='brightness_pct')return brightCell(v);
  if(k==='min_brightness_pct')return esc(v)+'%';
  if(ID_COLS.has(k))return `<span class="id">#${esc(v)}</span>`;
  if(k==='user_id')return userName(v);
  if(typeof v==='number')return esc(num(v));
  return esc(v);
}
function incStatusCell(r){
  let h=badge('status',r.status);
  if(r.status==='verifying'){
    h+=`<div class="inc-note">${icon('activity')} Чекає підтвердження телеметрією${r.closure_requested_at?` · з ${esc(fmtDateTime(r.closure_requested_at))}`:''}${r.closure_requested_by_name?`<br>запит: ${esc(r.closure_requested_by_name)}`:''}</div>`;
  }else if(r.verification_note){
    const n=r.verification_note,rejected=r.status!=='resolved';
    const short=rejected?(/відхилено/i.test(n)?'Запит на закриття відхилено':'Запит на закриття скасовано')
      :(/примусово/i.test(n)?'Закрито примусово':/^Підтверджено/.test(n)?'Підтверджено телеметрією':'Закрито за телеметрією');
    h+=`<div class="inc-note${rejected?' bad':''}" title="${esc(n)}" role="button" tabindex="0" onclick="showIncNote(this,event)">${icon(rejected?'history':'check')} ${short}</div>`;
  }
  return h;
}
function showIncNote(el,e){e&&e.stopPropagation();openModal('Результат перевірки закриття',`<div class="callout">${icon('activity')}<div>${esc(el.title)}</div></div>`,null,{size:'sm'})}
const userCache={};
function userName(id){const u=userCache[id];return u?`${esc(u.full_name)} <span class="id">#${esc(id)}</span>`:`<span class="id">#${esc(id)}</span>`}

function woBadge(r){
  if(!r.work_order_id)return '<span class="mut small">немає</span>';
  const eng=r.work_order_assignee_name?esc(r.work_order_assignee_name):'<span class="mut">не призначено</span>';
  const size=r.work_order_size>1?` <span class="small mut" title="Наряд охоплює кілька аварій">· ${incWord(r.work_order_size)}</span>`:'';
  return `<div class="ref wo-link" role="button" tabindex="0" onclick="event.stopPropagation();openWorkOrderCard(${Number(r.work_order_id)})" title="Відкрити наряд"><div>${badge('status',r.work_order_status||'new')} <span class="id">#${r.work_order_id}</span>${size}</div><div class="ref-sub">${r.work_order_auto?'авто':'вручну'} · ${eng}</div></div>`;
}

async function loadEngineers(){
  try{return await api('/work-orders/engineers')}
  catch(e){toast(e.message);return []}
}
const engineerSelect=(name,list,cur,{required=false}={})=>
  `<select name="${name}" ${required?'required':''}><option value="">${required?'— оберіть інженера —':'— не призначати —'}</option>${list.map(u=>`<option value="${u.user_id}" ${sel(cur,u.user_id)}>${esc(u.full_name)} (${esc(u.login)})</option>`).join('')}</select>`;

const idField=key=>({
  luminaires:'luminaire_id',incidents:'incident_id',workorders:'work_order_id',
  zones:'zone_id',controllers:'controller_id',sensors:'sensor_id',
  sensorevents:'event_id',telemetry:'telemetry_id',commands:'command_id',
  thresholds:'threshold_id',notifications:'notification_id',audit:'audit_id'
}[key]);

function kv(o,skip=[]){
  const ent=Object.entries(o||{}).filter(([k,v])=>!skip.includes(k)&&(v===null||typeof v!=='object'));
  if(!ent.length)return '<div class="mut">Немає даних</div>';
  return '<div class="kv">'+ent.map(([k,v])=>`<div><span>${esc(lbl(k))}</span><b>${v==null?'—':/_at$/.test(k)?esc(fmtDateTime(v)):typeof v==='number'?esc(num(v)):typeof v==='boolean'?(v?'так':'ні'):esc(tr(k,v))}</b></div>`).join('')+'</div>';
}

async function list(key){
  const c=R[key],v=$('#view');
  let page=1,myOnly=false,lastItems=[];
  const picked=new Map();
  const pageSize=()=>prefs.get('pageSize',25);

  await syncContext();
  if(key==='audit'||key==='notifications')await loadUsersCache();

  let preset={};
  const presetRaw=SS.getItem('listPreset');
  if(presetRaw){SS.removeItem('listPreset');try{preset=JSON.parse(presetRaw)}catch{}}

  const actions=[];
  if(key==='luminaires'){
    actions.push(`<div class="menu-wrap"><button class="btn" id="expBtn">${icon('download')}Експорт</button><div class="menu" id="expMenu">
      <button data-f="csv">${icon('file')}CSV</button><button data-f="xlsx">${icon('file')}Excel (XLSX)</button><button data-f="geojson">${icon('map')}GeoJSON для ГІС</button></div></div>`);
    if(isAdmin())actions.push(`<label class="btn" title="Колонки: controller_serial або controller_id, position_no, latitude, longitude, rated_power_w">${icon('upload')}Імпорт<input type="file" id="impFile" accept=".csv,.xlsx" hidden></label>`);
    if(isDispatcher())actions.push(`<button class="btn" id="bulkDimBtn">${icon('sliders')}Масове димування</button>`);
  }
  if(key==='workorders'&&isEngineer())actions.push(`<button class="btn primary" id="routeBtn">${icon('nav')}Маршрут по моїх нарядах</button>`);
  if(c.canCreate&&c.canCreate())actions.push(`<button class="btn primary" id="addBtn">${icon('plus')}Створити</button>`);

  const filterHtml=c.f.map(([n,t,ph])=>{
    if(Array.isArray(t))return `<select data-n="${n}" aria-label="${esc(lbl(n))}">${enumOptions(OPT_FIELD[n]||n,t,preset[n],lbl(n)+': усі')}</select>`;
    if(t==='lum_select')return `<select data-n="${n}" style="max-width:280px">${luminaireOptions(preset[n]||'','Усі світильники')}</select>`;
    if(t==='sensor_select')return `<select data-n="${n}" style="max-width:280px">${sensorOptions(preset[n]||'','Усі датчики')}</select>`;
    if(t==='datetime-local')return `<label class="field" style="flex-direction:row;align-items:center;gap:6px"><span class="field-label mut">${esc(lbl(n))}</span><input data-n="${n}" type="datetime-local" value="${esc(preset[n]||'')}"></label>`;
    if(t==='text')return `<span class="search-input">${icon('search')}<input data-n="${n}" type="search" placeholder="${esc(ph||lbl(n))}" value="${esc(preset[n]||'')}" style="width:190px"></span>`;
    return `<input data-n="${n}" type="${t}" placeholder="${esc(ph||lbl(n))}" value="${esc(preset[n]||'')}" style="width:130px">`;
  }).join('');

  v.innerHTML=`
    <div class="page-head"><p>${esc(c.desc||'')}</p><div class="btn-group">${actions.join('')}</div></div>
    <div id="topStats"></div>
    <div class="toolbar" id="fb">${filterHtml}
      ${key==='workorders'&&isEngineer()?`<label class="switch"><input type="checkbox" id="myWoChk"> Тільки мої</label>`:''}
      <button class="btn ghost sm" id="clrF" hidden>${icon('x')}Скинути фільтри</button>
      <span class="grow"></span>
      <button class="btn ghost icon" id="ref" title="Оновити">${icon('refresh')}</button>
    </div>
    <div class="bulk-bar" id="bulk" hidden></div>
    <div id="tb">${skeletonRows(8,Math.min(6,c.c.length))}</div>
    <div class="pager" id="pg"></div>`;

  const reload=async()=>{await syncContext(true);load()};
  if($('#addBtn'))$('#addBtn').onclick=()=>key==='workorders'?openWoCreate([],reload):openCrudModal(key,null,reload);
  if($('#bulkDimBtn'))$('#bulkDimBtn').onclick=()=>openBulkDimModal(reload);
  if($('#routeBtn'))$('#routeBtn').onclick=()=>openRoutePlanner();
  if($('#expBtn')){
    bindMenu($('#expBtn'),$('#expMenu'));
    $$('#expMenu [data-f]').forEach(b=>b.onclick=async()=>{
      $('#expMenu').classList.remove('open');
      try{await apiDownload('/luminaires/export/'+b.dataset.f,`luminaires_${today()}.${b.dataset.f}`);toast('Файл сформовано','ok')}catch(err){toast(err.message)}
    });
  }
  if($('#impFile'))$('#impFile').onchange=async e=>{
    const file=e.target.files[0];e.target.value='';if(!file)return;
    const kind=file.name.toLowerCase().endsWith('.xlsx')?'xlsx':'csv';
    try{const r=await apiUpload('/luminaires/import/'+kind,file);toast(r.message,/Пропущено/.test(r.message)?'info':'ok');reload()}
    catch(err){toast(err.message)}
  };
  if($('#myWoChk'))$('#myWoChk').onchange=e=>{myOnly=e.target.checked;page=1;load()};

  const readFilters=()=>{
    const flt={};
    $$('#fb [data-n]').forEach(e=>{
      let val=e.value.trim();
      if(e.type==='datetime-local'&&val)val=new Date(val).toISOString();
      flt[e.dataset.n]=val;
    });
    return flt;
  };

  let ctl=null;
  const load=async()=>{
    if(!$('#tb'))return;
    const flt=readFilters();
    $('#clrF').hidden=!Object.values(flt).some(Boolean)&&!myOnly;
    if(key==='telemetry'&&flt.luminaire_id)renderTelemetryStats(flt.luminaire_id,flt.from_time,flt.to_time);
    else if(key==='audit'&&isAdmin())renderAuditStats();
    else $('#topStats').innerHTML='';

    if(ctl)ctl.abort();ctl=new AbortController();
    try{
      const endpoint=(key==='workorders'&&myOnly)?'/work-orders/my':c.p;
      const d=await api(endpoint,{q:{...flt,page,page_size:pageSize()},signal:ctl.signal});
      if(!$('#tb'))return;
      lastItems=d.items;
      if(d.total_pages&&page>d.total_pages&&page>1){page=d.total_pages;return load()}
      const hasActs=d.items.some(r=>rowActions(key,r));
      const selOn=Boolean(c.select)&&d.items.some(c.select);
      const idf=idField(key);
      const selTh=selOn?`<th class="sel"><input type="checkbox" id="selAll" aria-label="Обрати всі на сторінці"></th>`:'';
      const selTd=r=>selOn?`<td class="sel">${c.select(r)?`<input type="checkbox" data-pick="${r[idf]}" ${picked.has(r[idf])?'checked':''} aria-label="Обрати #${r[idf]}">`:''}</td>`:'';
      $('#tb').innerHTML=d.items.length
        ?`<div class="table-wrap"><table><thead><tr>${selTh}${c.c.map(x=>`<th class="${NUM_COLS.has(x)?'num':''}">${esc(lbl(x))}</th>`).join('')}${hasActs?'<th class="acts"></th>':''}</tr></thead>
          <tbody>${d.items.map(r=>`<tr class="${picked.has(r[idf])?'picked':''}">${selTd(r)}${c.c.map(x=>`<td class="${['message','description','resolution_note'].includes(x)?'wrap':''}${NUM_COLS.has(x)?' num':''}">${fmt(x,r[x],r)}</td>`).join('')}${hasActs?`<td class="acts"><div class="btn-group">${rowActions(key,r)}</div></td>`:''}</tr>`).join('')}</tbody></table></div>`
        :`<div class="card">${Object.values(flt).some(Boolean)
            ?emptyState('filter','Нічого не знайдено','Спробуйте змінити або скинути фільтри.')
            :emptyState(c.icon||'inbox','Записів ще немає',c.canCreate&&c.canCreate()?'Створіть перший запис кнопкою «Створити».':'')}</div>`;
      const from=d.total?(d.page-1)*d.page_size+1:0,to=Math.min(d.total,d.page*d.page_size);
      $('#pg').innerHTML=d.total?`<span>Показано ${from}–${to} з ${num(d.total)}</span>
        <div class="btn-group"><label class="small mut">На сторінці <select id="psz">${[10,25,50,100].map(n=>`<option ${n===pageSize()?'selected':''}>${n}</option>`).join('')}</select></label>
        <button class="btn sm icon" id="pv" ${page<=1?'disabled':''} aria-label="Попередня">${icon('chevronLeft')}</button>
        <span class="small">${d.page} / ${d.total_pages||1}</span>
        <button class="btn sm icon" id="nx" ${page>=(d.total_pages||1)?'disabled':''} aria-label="Наступна">${icon('chevron')}</button></div>`:'';
      if($('#pv')){
        $('#pv').onclick=()=>{page--;load()};
        $('#nx').onclick=()=>{page++;load()};
        $('#psz').onchange=e=>{prefs.set('pageSize',Number(e.target.value));page=1;load()};
      }
      v.querySelectorAll('[data-act]').forEach(b=>b.onclick=ev=>{ev.stopPropagation();handleRowAct(key,b,lastItems,reload)});
      if(selOn){
        const boxes=[...v.querySelectorAll('[data-pick]')];
        const syncAll=()=>{const n=boxes.filter(x=>x.checked).length;$('#selAll').checked=n===boxes.length&&n>0;$('#selAll').indeterminate=n>0&&n<boxes.length};
        boxes.forEach(x=>x.onchange=()=>{const id=+x.dataset.pick;if(x.checked)picked.set(id,d.items.find(r=>r[idf]===id));else picked.delete(id);x.closest('tr').classList.toggle('picked',x.checked);syncAll();renderBulk()});
        $('#selAll').onchange=e=>{boxes.forEach(x=>{x.checked=e.target.checked;x.onchange()})};
        syncAll();
      }
      renderBulk();
      v.querySelectorAll('select[data-st]').forEach(s=>s.onchange=()=>handleStatusChange(key,s,load));
    }catch(e){
      if(e.name==='AbortError'||!$('#tb'))return;
      $('#tb').innerHTML=`<div class="card">${emptyState('alert','Не вдалося завантажити дані',e.message,`<button class="btn" onclick="route()">${icon('refresh')}Спробувати ще раз</button>`)}</div>`;
    }
  };

  function renderBulk(){
    const bar=$('#bulk');if(!bar)return;
    bar.hidden=!picked.size;
    if(!picked.size){bar.innerHTML='';return}
    const rows=[...picked.values()];
    const ctrls=new Set(rows.map(r=>r.controller_serial).filter(Boolean));
    bar.innerHTML=`<span>${icon('check')} Обрано <b>${incWord(picked.size)}</b>${ctrls.size?` <span class="mut">· ШУВО ${esc([...ctrls].join(', '))}</span>`:''}</span><span class="grow"></span>
      <button class="btn ghost sm" id="bulkClr">${icon('x')}Скинути</button>
      <button class="btn primary sm" id="bulkWo">${icon('wrench')}Створити наряд</button>`;
    $('#bulkClr').onclick=()=>{picked.clear();load()};
    $('#bulkWo').onclick=()=>openWoCreate([...picked.keys()],()=>{picked.clear();reload()});
  }

  const reset=()=>{page=1;load()};
  const deb=debounce(reset,350);
  $$('#fb [data-n]').forEach(e=>{
    if(e.tagName==='INPUT'&&(e.type==='search'||e.type==='text'||e.type==='number'))e.oninput=deb;
    e.onchange=reset;
  });
  $('#clrF').onclick=()=>{$$('#fb [data-n]').forEach(e=>e.value='');if($('#myWoChk')){$('#myWoChk').checked=false;myOnly=false}reset()};
  $('#ref').onclick=ev=>busy(ev.currentTarget,reload);
  await load();
  return load;
}

async function loadUsersCache(){
  if(!isAdmin()||Object.keys(userCache).length)return;
  try{(await api('/auth/users')).forEach(u=>userCache[u.user_id]=u)}catch{}
}

const actBtn=(act,id,ic,title,extra='',cls='')=>`<button class="btn sm ghost icon ${cls}" data-act="${act}" data-id="${id}" ${extra} title="${esc(title)}" aria-label="${esc(title)}">${icon(ic)}</button>`;

function rowActions(key,r){
  const c=R[key],id=r[idField(key)];
  const b=[];
  const lumId=r.luminaire_id||(key==='luminaires'?id:null);
  if(key==='luminaires'){
    if(isDispatcher())b.push(`<button class="btn xs" data-act="dim" data-id="${id}" data-cur="${r.current_brightness_pct}">${icon('sun')}Яскравість</button>`);
    b.push(actBtn('luminfo',id,'activity','Діагностика'));
  }
  if(lumId&&CTX.luminaires[lumId])b.push(`<button class="btn sm ghost icon" onclick="goMapLuminaire(${Number(lumId)},event)" title="Показати на карті" aria-label="Показати на карті">${icon('map')}</button>`);
  if(key==='incidents'&&isDispatcher()){
    if(r.status==='open'||r.status==='in_progress')b.push(`<button class="btn xs" data-act="reqclose" data-id="${id}" title="Аварію буде закрито, коли телеметрія підтвердить усунення несправності">${icon('check')}Запит на закриття</button>`);
    if(r.status==='verifying')b.push(`<button class="btn xs" data-act="backwork" data-id="${id}">${icon('history')}Повернути в роботу</button>`);
    if(r.status!=='resolved'&&isAdmin())b.push(actBtn('forceclose',id,'lock','Закрити примусово (без телеметрії)','','danger-ghost'));
    if(r.status!=='resolved'&&r.work_order_id)b.push(actBtn('assign',r.work_order_id,'user',r.work_order_assigned_to?'Змінити інженера':'Призначити інженера',`data-cur="${r.work_order_assigned_to??''}"`));
    else if(r.status!=='resolved')b.push(`<button class="btn xs" data-act="mkwo" data-id="${id}" title="Новий наряд (можна додати й інші аварії)">${icon('plus')}Наряд</button>`);
  }
  if(key==='workorders'&&r.status!=='closed'&&woRouteUrl(r)){
    const n=woStops(r).length;
    b.push(`<a class="btn sm ghost icon" href="${esc(woRouteUrl(r))}" target="_blank" rel="noopener" title="${n>1?`Маршрут через ${pluralUk(n,'точку','точки','точок')}`:'Маршрут у Google Maps'}" aria-label="Маршрут у Google Maps">${icon('nav')}</a>`);
  }
  if(key==='workorders')b.push(actBtn('wocard',id,'eye','Склад наряду'));
  if(key==='workorders'){
    if(isDispatcher()){
      if(r.status!=='closed'){
        const opts=['new','assigned','in_progress'].concat(r.status==='verifying'?['verifying']:[]);
        b.push(`<select data-st="1" data-id="${id}" style="height:30px" aria-label="Статус">${enumOptions('status',opts,r.status)}</select>`);
        if(r.status!=='verifying')b.push(`<button class="btn xs" data-act="woclose" data-id="${id}" title="Наряд закриється після підтвердження телеметрією">${icon('check')}Запит на закриття</button>`);
        b.push(actBtn('assign',id,'user','Призначити інженера',`data-cur="${r.assigned_to??''}"`));
      }
    }else if(isEngineer()&&!['closed','verifying'].includes(r.status)){
      b.push(`<button class="btn xs primary" data-act="engupd" data-id="${id}">${icon('check')}Виконати</button>`);
    }
  }
  if(key==='zones'&&isDispatcher())b.push(`<button class="btn xs" data-act="zmode" data-id="${id}">${icon('sliders')}Режим</button>`);
  if(key==='commands'&&isDispatcher()&&['failed','pending'].includes(r.status))b.push(actBtn('retry',id,'refresh','Повторити команду'));
  if(key==='sensors')b.push(actBtn('latestev',id,'clock','Остання подія'));
  if(key==='notifications'&&r.incident_id)b.push(actBtn('openinc',r.incident_id,'eye','Відкрити аварію #'+r.incident_id));
  if(c.canEdit&&c.canEdit())b.push(actBtn('edit',id,'edit','Редагувати'));
  if(c.canDelete&&c.canDelete())b.push(actBtn('del',id,'trash','Видалити','','danger-ghost'));
  return b.join('');
}

async function handleStatusChange(key,el,reload){
  try{
    const path=key==='incidents'?`/incidents/${el.dataset.id}`:`/work-orders/${el.dataset.id}`;
    await api(path,{method:'PATCH',body:{status:el.value}});
    toast(`Статус змінено: ${tr('status',el.value)}`,'ok');
    updateNavBadges();
  }catch(e){toast(e.message)}
  reload();
}

function describeItem(key,item,id){
  if(!item)return `#${id}`;
  if(key==='zones')return item.zone_name;
  if(key==='controllers')return `ШУВО ${item.serial_number}`;
  if(key==='luminaires')return `${item.zone_name||'світильник'} · поз. ${item.position_no} (#${id})`;
  if(key==='sensors')return `${tr('sensor_type',item.sensor_type)} #${id}`;
  if(key==='thresholds')return `${tr('parameter_name',item.parameter_name)} (#${id})`;
  return `#${id}`;
}

async function handleRowAct(key,el,items,reload){
  const act=el.dataset.act,id=Number(el.dataset.id);
  const item=items.find(x=>x[idField(key)]===id);
  try{
    if(act==='dim')openDimModal(id,Number(el.dataset.cur||0),reload);
    else if(act==='luminfo')openLuminaireInspector(id);
    else if(act==='zmode')openZoneModeModal(item,reload);
    else if(act==='retry')await busy(el,async()=>{await api(`/brightness-commands/${id}/retry`,{method:'POST'});toast('Команду надіслано повторно','ok');reload()});
    else if(act==='edit')openCrudModal(key,item,reload);
    else if(act==='del'){
      const ok=await confirmDialog({title:'Видалити запис?',message:`${R[key].t}: ${describeItem(key,item,id)}. Цю дію неможливо скасувати.`,confirmText:'Видалити',danger:true});
      if(!ok)return;
      await api(`${R[key].p}/${id}`,{method:'DELETE'});
      toast('Запис видалено','ok');reload();
    }
    else if(act==='mkwo')openWoCreate([id],reload);
    else if(act==='wocard')openWorkOrderCard(id);
    else if(act==='assign')openAssignModal(id,el.dataset.cur||item?.assigned_to||'',reload);
    else if(act==='engupd')openEngineerUpdate(id,item,reload);
    else if(act==='openinc')openIncidentCard(id);
    else if(act==='reqclose')openClosureModal('request',id,item,reload);
    else if(act==='backwork')openClosureModal('back',id,item,reload);
    else if(act==='forceclose')openClosureModal('force',id,item,reload);
    else if(act==='woclose')openClosureModal('wo',id,item,reload);
    else if(act==='latestev'){
      const ev=await api(`/sensor-events/latest/${id}`);
      openModal(`Остання подія датчика #${id}`,`${renderSensorRef(id)}<div style="margin-top:14px">${ev?kv(ev,['sensor_id']):emptyState('clock','Подій ще не зафіксовано')}</div>`,null,{size:'sm'});
    }
  }catch(e){toast(e.message)}
}

const formActions=(submit,extra='')=>`<div class="form-actions full">${extra}<button type="button" class="btn" onclick="closeModal()">Скасувати</button><button class="btn primary" type="submit">${submit}</button></div>`;

async function openAssignModal(woId,cur,reload){
  const engineers=await loadEngineers();
  if(!engineers.length)return toast('В системі немає активних інженерів','info');
  openModal(`Призначити інженера · наряд #${woId}`,`
    <form id="asForm" class="form-grid">
      <label class="field full"><span class="field-label">Інженер</span>${engineerSelect('assigned_to',engineers,cur,{required:true})}</label>
      ${formActions('Призначити')}
    </form>`,box=>{
    const f=box.querySelector('#asForm');
    f.onsubmit=e=>{e.preventDefault();busy(f.querySelector('[type=submit]'),async()=>{
      try{await api(`/work-orders/${woId}`,{method:'PATCH',body:{assigned_to:Number(f.assigned_to.value)}});toast('Інженера призначено','ok');closeModal();updateNavBadges();reload()}
      catch(err){toast(err.message)}
    })};
  },{size:'sm'});
}

function openEngineerUpdate(id,item,reload){
  openModal(`Наряд #${id}`,`
    <form id="euForm" class="form-grid">
      ${(item?.incidents||[]).length>1?`<div class="full callout">${icon('alert')}<div>У наряді <b>${incWord(item.incidents.length)}</b>: ${item.incidents.map(i=>`#${i.incident_id} ${esc(tr('incident_type',i.incident_type))}${i.position_no!=null?' (опора '+esc(i.position_no)+')':''}`).join(', ')}. «Виконано» — запит на закриття всіх.</div></div>`
        :item?.luminaire_id?`<div class="full">${renderLuminaireRef(item.luminaire_id,item)}</div>`:''}
      ${item?.description?`<div class="full callout">${icon('info')}<div>${esc(item.description)}</div></div>`:''}
      <div class="field full"><span class="field-label">Статус</span>
        <div class="seg" id="euSeg"><button type="button" data-v="in_progress" class="on">У роботі</button><button type="button" data-v="closed">Виконано</button></div></div>
      <div class="full callout" id="euHint" hidden>${icon('activity')}<div>Наряд перейде у статус <b>«На перевірці»</b>. Аварію й наряд буде закрито автоматично, коли телеметрія світильника ${VERIFY_SAMPLES_TXT} покаже, що несправність усунено. Якщо несправність лишиться — наряд повернеться вам із поясненням.</div></div>
      <label class="field full"><span class="field-label">Примітка про виконання</span><textarea name="resolution_note" placeholder="Що зроблено, які деталі замінено…">${esc(item?.resolution_note??'')}</textarea></label>
      ${formActions('Зберегти')}
    </form>`,box=>{
    let status='in_progress';
    box.querySelectorAll('#euSeg button').forEach(b=>b.onclick=()=>{status=b.dataset.v;box.querySelectorAll('#euSeg button').forEach(x=>x.classList.toggle('on',x===b));box.querySelector('#euHint').hidden=status!=='closed'});
    const f=box.querySelector('#euForm');
    f.onsubmit=e=>{e.preventDefault();busy(f.querySelector('[type=submit]'),async()=>{
      try{await api(`/work-orders/${id}/engineer-update`,{method:'PATCH',body:{status,resolution_note:f.resolution_note.value.trim()||null}});
        toast(status==='closed'?'Запит на закриття надіслано — чекаємо підтвердження телеметрією':'Наряд оновлено',status==='closed'?'info':'ok');closeModal();updateNavBadges();reload()}
      catch(err){toast(err.message)}
    })};
  });
}

const VERIFY_SAMPLES_TXT='(кілька вимірювань поспіль)';

function openClosureModal(kind,id,item,reload){
  const cfg={
    request:{title:`Запит на закриття аварії #${id}`,label:'Що зроблено',ph:'Напр.: замінено драйвер LED, перевірено підключення',req:false,submit:'Надіслати запит',
      hint:`Аварія отримає статус <b>«На перевірці»</b> і закриється автоматично, коли телеметрія світильника ${VERIFY_SAMPLES_TXT} підтвердить, що несправність усунено. Якщо несправність лишиться або телеметрія не надійде — запит буде відхилено, аварія повернеться в роботу.`,
      call:v=>api(`/incidents/${id}/request-closure`,{method:'POST',body:{note:v||null}}),ok:'Запит надіслано — чекаємо підтвердження телеметрією',tone:'info'},
    wo:{title:`Запит на закриття наряду #${id}`,label:'Примітка про виконані роботи',ph:'Що зроблено…',req:false,submit:'Надіслати запит',
      hint:`Наряд і всі його аварії${(item?.incidents||[]).length>1?` (${incWord(item.incidents.length)})`:''} отримають статус <b>«На перевірці»</b>. Наряд закриється автоматично, коли телеметрія підтвердить усунення кожної аварії.`,
      call:v=>api(`/work-orders/${id}`,{method:'PATCH',body:{status:'closed',...(v?{resolution_note:v}:{})}}),ok:'Запит надіслано — чекаємо підтвердження телеметрією',tone:'info'},
    back:{title:`Повернути аварію #${id} в роботу`,label:'Причина',ph:'Чому запит на закриття скасовано',req:true,submit:'Повернути в роботу',
      hint:'Запит на закриття буде скасовано, аварія й наряд знову отримають статус «У роботі».',
      call:v=>api(`/incidents/${id}/return-to-work`,{method:'POST',body:{reason:v}}),ok:'Аварію повернуто в роботу',tone:'ok'},
    force:{title:`Примусово закрити аварію #${id}`,label:'Обґрунтування',ph:'Напр.: світильник демонтовано, датчик несправний',req:true,submit:'Закрити без підтвердження',danger:true,
      hint:'Аварію буде закрито <b>без підтвердження телеметрією</b>. Дію буде записано до журналу аудиту з вашим обґрунтуванням.',
      call:v=>api(`/incidents/${id}/force-close`,{method:'POST',body:{note:v}}),ok:'Аварію закрито примусово',tone:'ok'}
  }[kind];
  openModal(cfg.title,`
    <form id="clForm" class="form-grid">
      ${item?.luminaire_id?`<div class="full">${renderLuminaireRef(item.luminaire_id,item)}</div>`:''}
      <div class="full callout${cfg.danger?' warn':''}">${icon(cfg.danger?'shield':'activity')}<div>${cfg.hint}</div></div>
      ${item?.verification_note&&kind!=='force'?`<div class="full small mut">Остання перевірка: ${esc(item.verification_note)}</div>`:''}
      <label class="field full"><span class="field-label">${esc(cfg.label)}${cfg.req?'':' <span class="mut small">(необов’язково)</span>'}</span><textarea name="note" maxlength="500" ${cfg.req?'required minlength="3"':''} placeholder="${esc(cfg.ph)}">${kind==='wo'?esc(item?.resolution_note??''):''}</textarea></label>
      <div class="form-actions full"><button type="button" class="btn" onclick="closeModal()">Скасувати</button><button class="btn ${cfg.danger?'danger':'primary'}" type="submit">${esc(cfg.submit)}</button></div>
    </form>`,box=>{
    const f=box.querySelector('#clForm');
    f.onsubmit=e=>{e.preventDefault();busy(f.querySelector('[type=submit]'),async()=>{
      try{await cfg.call(f.note.value.trim());toast(cfg.ok,cfg.tone);closeModal();updateNavBadges();reload()}
      catch(err){toast(err.message)}
    })};
  },{size:'sm'});
}

async function openCrudModal(key,item,reload){
  await syncContext();
  const c=R[key],isEdit=Boolean(item&&item[idField(key)]);
  const flds=c.fields.filter(f=>(!isEdit||!f.createOnly)&&(isEdit||!f.editOnly));
  const engineers=flds.some(f=>f.t==='engineer')?await loadEngineers():[];
  const fieldHtml=f=>{
    const val=item&&item[f.n]!==undefined&&item[f.n]!==null?item[f.n]:(f.def??'');
    const cls=`field${f.full||f.t==='textarea'?' full':''}`;
    const L=`<span class="field-label">${esc(f.l)}${f.req?'':' <span class="mut small">(необов’язково)</span>'}</span>`;
    const req=f.req?'required':'';
    if(f.t==='engineer')return `<label class="${cls}">${L}${engineerSelect(f.n,engineers,val,{required:!!f.req})}</label>`;
    if(f.t==='zone_select')return `<label class="${cls}">${L}<select name="${f.n}" ${req}>${zoneOptions(val)}</select></label>`;
    if(f.t==='ctrl_select')return `<label class="${cls}">${L}<select name="${f.n}" ${req}>${controllerOptions(val)}</select></label>`;
    if(f.t==='lum_select')return `<label class="${cls}">${L}<select name="${f.n}" ${req}>${luminaireOptions(val,f.req?'— оберіть світильник —':'— без прив’язки —')}</select></label>`;
    if(f.t==='sensor_select')return `<label class="${cls}">${L}<select name="${f.n}" ${req}>${sensorOptions(val)}</select></label>`;
    if(f.t==='select')return `<label class="${cls}">${L}<select name="${f.n}">${enumOptions(f.of||f.n,f.opts,val)}</select></label>`;
    if(f.t==='textarea')return `<label class="${cls}">${L}<textarea name="${f.n}" ${req}>${esc(val)}</textarea></label>`;
    if(f.t==='checkbox')return `<label class="switch full"><input type="checkbox" name="${f.n}" ${val?'checked':''}> ${esc(f.l)}</label>`;
    return `<label class="${cls}">${L}<input name="${f.n}" type="${f.t}" step="${f.step||'any'}" ${f.min!=null?`min="${f.min}"`:''} ${f.max!=null?`max="${f.max}"`:''} value="${esc(val)}" ${req}></label>`;
  };
  const coordHelp=flds.some(f=>f.n==='latitude')?`<div class="full field-hint">${icon('info')} Координати можна вставити одним рядком «50.45, 30.52» у поле широти.</div>`:'';
  openModal(`${isEdit?'Редагування':'Новий запис'} · ${c.t}`,`<form id="crudForm" class="form-grid" novalidate>${flds.map(fieldHtml).join('')}${coordHelp}${formActions(isEdit?'Зберегти зміни':'Створити')}</form>`,box=>{
    const f=box.querySelector('#crudForm');
    if(f.latitude)f.latitude.addEventListener('paste',e=>{
      const t=(e.clipboardData||window.clipboardData).getData('text');
      const m=/(-?\d+(?:[.,]\d+)?)\s*[,; ]\s*(-?\d+(?:[.,]\d+)?)/.exec(t);
      if(m&&f.longitude){e.preventDefault();f.latitude.value=m[1].replace(',','.');f.longitude.value=m[2].replace(',','.')}
    });
    f.onsubmit=e=>{
      e.preventDefault();
      if(!f.checkValidity()){f.reportValidity();return}
      const body={};
      const numTypes=['number','engineer','zone_select','ctrl_select','lum_select','sensor_select'];
      for(const fd of flds){
        const el=f[fd.n];
        if(fd.t==='checkbox')body[fd.n]=el.checked;
        else if(numTypes.includes(fd.t))body[fd.n]=el.value===''?null:Number(el.value);
        else body[fd.n]=el.value.trim()===''?null:el.value.trim();
      }
      busy(f.querySelector('[type=submit]'),async()=>{
        try{
          if(isEdit)await api(`${c.p}/${item[idField(key)]}`,{method:'PATCH',body});
          else await api(c.p,{method:'POST',body});
          toast(isEdit?'Зміни збережено':'Запис створено','ok');
          closeModal();reload();
        }catch(err){toast(err.message)}
      });
    };
  });
}

function openZoneModeModal(z,reload){
  if(!z)return;
  const untilLocal=z.mode_until?new Date(parseUtc(z.mode_until).getTime()-new Date().getTimezoneOffset()*6e4).toISOString().slice(0,16):'';
  const MODE_HINT={normal:'Яскравість за призначеним сценарієм димування.',holiday:'Святкове освітлення: підвищена яскравість на всій вулиці.',curfew:'Комендантська година: мінімальне освітлення.'};
  openModal(`Режим роботи · ${z.zone_name}`,`
    <form id="zmForm" class="form-grid">
      <div class="field full"><span class="field-label">Режим</span>
        <div class="seg" id="zmSeg">${ST.mode.map(m=>`<button type="button" data-v="${m}" class="${(z.mode||'normal')===m?'on':''}">${esc(tr('mode',m))}</button>`).join('')}</div>
        <span class="field-hint" id="zmHint">${esc(MODE_HINT[z.mode||'normal'])}</span></div>
      <label class="field full" id="zmUntilWrap" ${(z.mode||'normal')==='normal'?'hidden':''}><span class="field-label">Діє до <span class="mut small">(необов’язково — потім автоматично «Стандартний»)</span></span><input type="datetime-local" name="until" value="${esc(untilLocal)}"></label>
      <hr class="full" style="margin:4px 0">
      <label class="switch full"><input type="checkbox" name="autonomous" ${z.autonomous_mode?'checked':''}> Автономний (безпечний) режим — ШУВО тримає фіксовану яскравість при втраті зв’язку</label>
      <div class="field full"><span class="field-label">Безпечна яскравість</span>
        <div class="range-row"><input type="range" name="safe" min="0" max="100" value="${esc(z.safe_brightness_pct??100)}"><output id="zmSafe">${esc(z.safe_brightness_pct??100)}%</output></div></div>
      ${formActions('Застосувати')}
    </form>`,box=>{
    let mode=z.mode||'normal';
    box.querySelectorAll('#zmSeg button').forEach(b=>b.onclick=()=>{
      mode=b.dataset.v;box.querySelectorAll('#zmSeg button').forEach(x=>x.classList.toggle('on',x===b));
      $('#zmHint').textContent=MODE_HINT[mode];$('#zmUntilWrap').hidden=mode==='normal';
    });
    const f=box.querySelector('#zmForm');
    f.safe.oninput=()=>$('#zmSafe').textContent=f.safe.value+'%';
    f.onsubmit=e=>{e.preventDefault();busy(f.querySelector('[type=submit]'),async()=>{
      try{
        const until=mode!=='normal'&&f.until.value?new Date(f.until.value).toISOString():null;
        const prevUntil=z.mode_until?parseUtc(z.mode_until).toISOString():null;
        if((z.mode||'normal')!==mode||prevUntil!==until)await api(`/zones/${z.zone_id}/mode`,{method:'PATCH',body:{mode,mode_until:until}});
        if(!!z.autonomous_mode!==f.autonomous.checked||Number(z.safe_brightness_pct)!==Number(f.safe.value))
          await api(`/zones/${z.zone_id}/safe-mode`,{method:'PATCH',body:{autonomous_mode:f.autonomous.checked,safe_brightness_pct:Number(f.safe.value)}});
        toast(`Режим зони «${z.zone_name}»: ${tr('mode',mode)}`,'ok');closeModal();reload();
      }catch(err){toast(err.message)}
    })};
  },{size:'sm'});
}

function dimControls(cur){
  return `<div class="field"><span class="field-label">Цільова яскравість</span>
    <div class="range-row"><input type="range" id="dimRng" min="0" max="100" value="${cur}"><output id="dimVal">${cur}%</output></div></div>
    <div class="presets" style="margin-top:10px">${[0,25,50,75,100].map(p=>`<button type="button" class="btn sm preset" data-p="${p}">${p===0?'Вимкнути':p+'%'}</button>`).join('')}</div>`;
}
function bindDim(box){
  const rng=box.querySelector('#dimRng'),out=box.querySelector('#dimVal');
  rng.oninput=()=>out.textContent=rng.value+'%';
  box.querySelectorAll('.preset').forEach(b=>b.onclick=()=>{rng.value=b.dataset.p;out.textContent=b.dataset.p+'%'});
  return rng;
}
function openDimModal(luminaireId,curPct,onDone){
  const l=CTX.luminaires[luminaireId];
  openModal('Керування яскравістю',`
    <form id="dimForm">
      <div style="margin-bottom:16px">${renderLuminaireRef(luminaireId)}</div>
      ${dimControls(curPct)}
      <div class="callout" style="margin-top:16px">${icon('info')}<div>Ручна команда має найвищий пріоритет і діє до наступної зміни за сценарієм.${l&&l.controller_status==='offline'?' <b>Увага: ШУВО зараз офлайн.</b>':''}</div></div>
      <div class="form-actions"><button type="button" class="btn" onclick="closeModal()">Скасувати</button><button class="btn primary" type="submit">${icon('send')}Надіслати команду</button></div>
    </form>`,box=>{
    const rng=bindDim(box);
    const f=box.querySelector('#dimForm');
    f.onsubmit=e=>{e.preventDefault();busy(f.querySelector('[type=submit]'),async()=>{
      try{
        await api('/brightness-commands/manual',{method:'POST',q:{luminaire_id:luminaireId,brightness_pct:Number(rng.value)}});
        toast(`Команду ${rng.value}% надіслано`,'ok');closeModal();if(onDone)onDone();
      }catch(err){toast(err.message)}
    })};
  },{size:'sm'});
}

async function openBulkDimModal(onDone,{zoneId=''}={}){
  await syncContext();
  openModal('Масове керування яскравістю',`
    <form id="bdimForm" class="form-grid">
      <div class="field full"><span class="field-label">Область дії</span>
        <div class="seg" id="bScope"><button type="button" data-v="zone" class="on">Вулиця</button><button type="button" data-v="ctrl">ШУВО</button><button type="button" data-v="all">Уся мережа</button></div></div>
      <label class="field full" id="bZoneWrap"><span class="field-label">Вулиця / зона</span><select name="zone_id">${zoneOptions(zoneId)}</select></label>
      <label class="field full" id="bCtrlWrap" hidden><span class="field-label">Контролер (ШУВО)</span><select name="controller_id">${controllerOptions()}</select></label>
      <div class="full">${dimControls(100)}</div>
      <div class="full small mut" id="bCount"></div>
      <div class="full" id="bProg" hidden><div class="meter lamp"><i style="width:0"></i></div><div class="small mut" style="margin-top:4px" id="bProgT"></div></div>
      ${formActions(icon('send')+'Застосувати')}
    </form>`,box=>{
    let scope='zone';
    const f=box.querySelector('#bdimForm');
    const targets=()=>{
      const all=Object.values(CTX.luminaires);
      if(scope==='zone')return f.zone_id.value?all.filter(l=>String(l.zone_id)===f.zone_id.value):[];
      if(scope==='ctrl')return f.controller_id.value?all.filter(l=>String(l.controller_id)===f.controller_id.value):[];
      return all;
    };
    const upd=()=>{const n=targets().length;$('#bCount').innerHTML=n?`Буде надіслано команди для <b>${n}</b> світильників`:'Оберіть область дії'};
    box.querySelectorAll('#bScope button').forEach(b=>b.onclick=()=>{
      scope=b.dataset.v;box.querySelectorAll('#bScope button').forEach(x=>x.classList.toggle('on',x===b));
      $('#bZoneWrap').hidden=scope!=='zone';$('#bCtrlWrap').hidden=scope!=='ctrl';upd();
    });
    f.zone_id.onchange=upd;f.controller_id.onchange=upd;upd();
    const rng=bindDim(box);
    f.onsubmit=e=>{e.preventDefault();busy(f.querySelector('[type=submit]'),async()=>{
      const items=targets();
      if(!items.length)return toast('Світильників не знайдено — оберіть область дії','info');
      const pct=Number(rng.value);
      if(scope==='all'&&!await confirmDialog({title:'Змінити яскравість усієї мережі?',message:`Команду ${pct}% буде надіслано на ${items.length} світильників.`,confirmText:'Надіслати'}))return;
      const prog=$('#bProg'),bar=prog.querySelector('i');prog.hidden=false;
      const queue=items.slice(),fails=[];let done=0;
      const tick=()=>{bar.style.width=(done/items.length*100)+'%';$('#bProgT').textContent=`${done} / ${items.length}`};
      const worker=async()=>{while(queue.length){const l=queue.shift();
        try{await api('/brightness-commands/manual',{method:'POST',q:{luminaire_id:l.luminaire_id,brightness_pct:pct}})}
        catch(err){fails.push(`#${l.luminaire_id}: ${err.message}`)}
        done++;tick()}};
      await Promise.all(Array.from({length:Math.min(8,items.length)},worker));
      if(fails.length)toast(`Надіслано ${items.length-fails.length} з ${items.length}. Не вдалося: ${fails.slice(0,2).join('; ')}${fails.length>2?` … (+${fails.length-2})`:''}`,'bad');
      else toast(`Команди ${pct}% надіслано на ${items.length} світильників`,'ok');
      closeModal();if(onDone)onDone();
    })};
  });
}

async function openLuminaireInspector(luminaireId){
  await syncContext();
  const cached=CTX.luminaires[luminaireId];
  const title=cached?`${cached.zone_name} · поз. ${cached.position_no}`:`Світильник #${luminaireId}`;
  openModal(title,`${skeletonCards(4)}<span class="skel" style="height:140px"></span>`,async box=>{
    try{
      const [lum,latest,stats,hist]=await Promise.all([
        api(`/luminaires/${luminaireId}`),
        api(`/telemetry/latest/${luminaireId}`),
        api(`/telemetry/stats/${luminaireId}`),
        api('/telemetry',{q:{luminaire_id:luminaireId,page_size:60}})
      ]);
      const pts=hist.items.slice().reverse();
      const labels=pts.map(p=>fmtDateTime(p.measured_at));
      const ctrl=CTX.controllers[lum.controller_id];
      box.innerHTML=`
        <div class="card-head" style="margin-bottom:16px">
          <div class="btn-group">${badge('state',lum.state)}${ctrl?badge('status',ctrl.status):''}<span class="chip">${icon('cpu')}${esc(lum.controller_serial||ctrl?.serial_number||'#'+lum.controller_id)}</span>${renderCoordPill(lum.latitude,lum.longitude)}</div>
          <div class="btn-group">
            ${isDispatcher()?`<button class="btn sm primary" id="inspDim">${icon('sun')}Яскравість</button>`:''}
            <button class="btn sm" onclick="closeModal();goMapLuminaire(${luminaireId},event)">${icon('map')}На карті</button>
          </div>
        </div>
        <div class="kpis">
          <div class="card kpi"><div class="kpi-top">Яскравість</div><div class="kpi-val">${esc(lum.current_brightness_pct)}<small>%</small></div><div class="meter lamp"><i style="width:${lum.current_brightness_pct}%"></i></div></div>
          <div class="card kpi"><div class="kpi-top">Номінал</div><div class="kpi-val">${num(lum.rated_power_w)}<small>Вт</small></div></div>
          <div class="card kpi"><div class="kpi-top">Напруга зараз</div><div class="kpi-val">${num(latest?.voltage_v,1)}<small>В</small></div><div class="kpi-sub">${latest?timeCell(latest.measured_at):'немає вимірів'}</div></div>
          <div class="card kpi"><div class="kpi-top">Потужність зараз</div><div class="kpi-val">${num(latest?.power_w,1)}<small>Вт</small></div><div class="kpi-sub">${latest?.temperature_c!=null?`${num(latest.temperature_c,1)} °C`:''}</div></div>
        </div>
        ${pts.length>1?`<div class="grid-2">
          <div class="card"><div class="card-head"><h3>${icon('zap')}Напруга, В</h3></div>${lineChart(labels,[{name:'Напруга',color:'var(--info)',values:pts.map(p=>p.voltage_v)}],{unit:'В'})}</div>
          <div class="card"><div class="card-head"><h3>${icon('activity')}Потужність, Вт</h3></div>${lineChart(labels,[{name:'Потужність',color:'#b88600',values:pts.map(p=>p.power_w)}],{unit:'Вт'})}</div>
        </div>`:`<div class="card">${emptyState('gauge','Замало вимірів для графіка')}</div>`}
        <h4>Статистика за весь час · ${num(stats.records_count||0)} записів</h4>
        ${kv(stats,['luminaire_id','records_count'])}`;
      if($('#inspDim'))$('#inspDim').onclick=()=>openDimModal(luminaireId,lum.current_brightness_pct,()=>openLuminaireInspector(luminaireId));
    }catch(e){box.innerHTML=emptyState('alert','Не вдалося завантажити діагностику',e.message)}
  },{size:'lg'});
}

async function renderTelemetryStats(luminaireId,fromTime,toTime){
  try{
    const s=await api(`/telemetry/stats/${luminaireId}`,{q:{from_time:fromTime,to_time:toTime}});
    if(!$('#topStats'))return;
    $('#topStats').innerHTML=`<div class="card" style="margin-bottom:14px"><div class="card-head"><div>${renderLuminaireRef(luminaireId)}</div><span class="chip">${num(s.records_count||0)} записів</span></div>${kv(s,['luminaire_id','records_count'])}</div>`;
  }catch{}
}

async function renderAuditStats(){
  try{
    const s=await api('/audit-logs/stats/summary');
    if(!$('#topStats'))return;
    const acts=Object.entries(s.top_actions||{}).slice(0,6);
    $('#topStats').innerHTML=`<div class="grid-3" style="margin-bottom:14px">
      <div class="card kpi"><div class="kpi-top">Усього подій<span class="kpi-ic info">${icon('history')}</span></div><div class="kpi-val">${num(s.total_logs)}</div></div>
      <div class="card"><div class="card-head"><h3>Найчастіші дії</h3></div>${acts.length?hBars(acts.map(([k,v])=>({label:k,value:v,color:'var(--info)'}))):'<span class="mut">—</span>'}</div>
      <div class="card"><div class="card-head"><h3>Найактивніші користувачі</h3></div>${(s.top_users||[]).length?hBars(s.top_users.slice(0,6).map(u=>({label:u.name||u.login,value:u.actions,color:'var(--lamp)'}))):'<span class="mut">—</span>'}</div>
    </div>`;
  }catch{}
}

function bindMenu(btn,menu){
  btn.onclick=e=>{e.stopPropagation();$$('.menu.open').forEach(m=>m!==menu&&m.classList.remove('open'));menu.classList.toggle('open')};
}
document.addEventListener('click',e=>{if(!e.target.closest('.menu'))$$('.menu.open').forEach(m=>m.classList.remove('open'))});
