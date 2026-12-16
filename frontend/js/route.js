
const GMAPS_MAX_STOPS=10;
const SEV_RANK={critical:0,high:1,medium:2,low:3};
const fmtLL=(lat,lng)=>`${(+lat).toFixed(6)},${(+lng).toFixed(6)}`;

function mapsRouteUrl(stops,origin){
  if(!stops.length)return null;
  const p=new URLSearchParams({api:'1',travelmode:'driving'});
  if(origin)p.set('origin',fmtLL(origin.lat,origin.lng));
  const last=stops[stops.length-1];
  p.set('destination',fmtLL(last.lat,last.lng));
  const mid=stops.slice(0,-1);
  if(mid.length)p.set('waypoints',mid.map(s=>fmtLL(s.lat,s.lng)).join('|'));
  return 'https://www.google.com/maps/dir/?'+p.toString();
}
function openRouteTo(lat,lng){
  if(lat==null||lng==null)return toast('У світильника не задано координати');
  window.open(mapsRouteUrl([{lat,lng}]),'_blank','noopener');
}

function haversineKm(a,b){
  const R=6371,r=x=>x*Math.PI/180;
  const dLat=r(b.lat-a.lat),dLng=r(b.lng-a.lng);
  const h=Math.sin(dLat/2)**2+Math.cos(r(a.lat))*Math.cos(r(b.lat))*Math.sin(dLng/2)**2;
  return 2*R*Math.asin(Math.sqrt(h));
}
function orderStops(stops,start,urgentFirst){
  const groups=urgentFirst?[stops.filter(s=>SEV_RANK[s.severity]<=1),stops.filter(s=>!(SEV_RANK[s.severity]<=1))]:[stops.slice()];
  const out=[];let cur=start;
  for(const g of groups){
    const left=g.slice();
    if(!cur&&left.length){left.sort((a,b)=>(SEV_RANK[a.severity]??9)-(SEV_RANK[b.severity]??9));cur=left[0]}
    while(left.length){
      let bi=0,bd=Infinity;
      left.forEach((s,i)=>{const d=haversineKm(cur,s);if(d<bd){bd=d;bi=i}});
      const s=left.splice(bi,1)[0];out.push(s);cur=s;
    }
  }
  return out;
}
function getPosition(timeout=6000){
  return new Promise(res=>{
    if(!navigator.geolocation)return res(null);
    navigator.geolocation.getCurrentPosition(p=>res({lat:p.coords.latitude,lng:p.coords.longitude}),()=>res(null),{enableHighAccuracy:true,timeout,maximumAge:120000});
  });
}

async function openRoutePlanner(){
  openModal('Маршрут по моїх нарядах',`<div id="rpBody"><span class="skel" style="height:220px"></span></div>`,null,{size:'lg'});
  let items;
  try{items=(await api('/work-orders/my',{q:{page_size:200}})).items}
  catch(e){$('#rpBody').innerHTML=emptyState('alert','Не вдалося завантажити наряди',e.message);return}
  const open=items.filter(w=>['new','assigned','in_progress'].includes(w.status));
  const stops=open.flatMap(w=>{
    const pts=woStops(w);
    return pts.length?pts:(w.latitude!=null&&w.longitude!=null?[{...w,lat:+w.latitude,lng:+w.longitude}]:[]);
  });
  if(!stops.length){$('#rpBody').innerHTML=emptyState('check','Немає нарядів для виїзду','Усі ваші наряди виконано або на перевірці телеметрією.');return}
  $('#rpBody').innerHTML=`<div class="rp-locating"><span class="spin"></span>Визначаємо ваше місцезнаходження…</div>`;
  const here=await getPosition();
  let urgentFirst=stops.some(s=>SEV_RANK[s.severity]<=1)&&stops.some(s=>!(SEV_RANK[s.severity]<=1));
  let rmap=null;
  const render=()=>{
    const ordered=orderStops(stops,here,urgentFirst);
    const route=ordered.slice(0,GMAPS_MAX_STOPS);
    let prev=here,total=0;
    const rows=route.map((s,i)=>{
      const d=prev?haversineKm(prev,s):null;if(d!=null)total+=d;prev=s;
      return `<li class="rp-stop"><span class="rp-n sev-${esc(s.severity||'low')}">${i+1}</span>
        <div class="rp-main"><b>${esc(s.zone_name||'Світильник #'+s.luminaire_id)}</b>${s.position_no!=null?` <span class="mut">· опора ${esc(s.position_no)}</span>`:''}
          <div class="small mut">${esc(tr('incident_type',s.incident_type)||'')} · наряд #${s.work_order_id}${s.controller_serial?` · ${esc(s.controller_serial)}`:''}</div></div>
        <div class="rp-side">${badge('severity',s.severity)}${d!=null?`<span class="small mut">≈ ${num(d<10?Math.round(d*10)/10:Math.round(d))} км</span>`:''}
          <button class="btn xs ghost icon" data-one="${i}" title="Маршрут лише до цієї точки">${icon('nav')}</button></div></li>`;
    }).join('');
    const url=mapsRouteUrl(route,here);
    $('#rpBody').innerHTML=`
      <div class="rp-head">
        <div class="rp-sum"><b>${route.length}</b> ${route.length===1?'точка':route.length<5?'точки':'точок'}${total?` · ≈ ${num(Math.round(total*1.3*10)/10)} км дорогою`:''}
          <div class="small mut">${here?'Старт — ваше поточне місцезнаходження':'Місцезнаходження недоступне — Google Maps запропонує старт сам'}</div></div>
        ${stops.some(s=>SEV_RANK[s.severity]<=1)?`<label class="switch"><input type="checkbox" id="rpUrg" ${urgentFirst?'checked':''}> Спочатку критичні та високі</label>`:''}
      </div>
      ${ordered.length>GMAPS_MAX_STOPS?`<div class="callout warn">${icon('info')}<div>Google Maps приймає до ${GMAPS_MAX_STOPS} точок за раз. У маршруті — найближчі ${GMAPS_MAX_STOPS} з ${ordered.length}; решту відкриєте наступним маршрутом після виконання.</div></div>`:''}
      ${open.length>stops.length?`<div class="small mut">Без координат (не потрапили в маршрут): ${open.length-stops.length}</div>`:''}
      <div class="rp-grid"><ol class="rp-list">${rows}</ol><div id="rpMap" class="rp-map"></div></div>
      <div class="form-actions" style="margin-top:4px">
        <button class="btn" id="rpCopy">${icon('copy')}Скопіювати посилання</button>
        <a class="btn primary" href="${esc(url)}" target="_blank" rel="noopener">${icon('nav')}Відкрити маршрут у Google Maps</a>
      </div>`;
    const u=$('#rpUrg');if(u)u.onchange=()=>{urgentFirst=u.checked;render()};
    $('#rpCopy').onclick=async()=>{try{await navigator.clipboard.writeText(url);toast('Посилання скопійовано — відкрийте його на телефоні','ok')}catch(e){prompt('Посилання на маршрут',url)}};
    $$('#rpBody [data-one]').forEach(b=>b.onclick=()=>{const s=route[+b.dataset.one];openRouteTo(s.lat,s.lng)});
    try{
      if(rmap){rmap.remove();rmap=null}
      rmap=L.map('rpMap',{zoomControl:false,attributionControl:false});
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19}).addTo(rmap);
      const pts=[...(here?[[here.lat,here.lng]]:[]),...route.map(s=>[s.lat,s.lng])];
      if(here)L.circleMarker([here.lat,here.lng],{radius:7,color:'#fff',weight:2,fillColor:'#2563eb',fillOpacity:1}).addTo(rmap).bindTooltip('Ви тут');
      route.forEach((s,i)=>L.marker([s.lat,s.lng],{icon:L.divIcon({className:'',html:`<span class="rp-pin sev-${esc(s.severity||'low')}">${i+1}</span>`,iconSize:[24,24],iconAnchor:[12,12]})}).addTo(rmap));
      L.polyline(pts,{color:'#f5b301',weight:3,dashArray:'6 6'}).addTo(rmap);
      rmap.fitBounds(L.latLngBounds(pts).pad(0.2));
    }catch(e){}
  };
  render();
}
