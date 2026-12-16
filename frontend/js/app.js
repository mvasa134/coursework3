/* ---------- router, global Ctrl+K search, theme & auto-refresh ---------- */
let currentRefresh=null;

async function route(){
  const k=(location.hash||'#dashboard').slice(1);
  $$('#nav a[data-k]').forEach(a=>a.classList.toggle('on',a.dataset.k===k));
  const titles={
    dashboard:'Огляд системи',
    map:'Інтерактивна карта світильників',
    scenarios:'Сценарії димування',
    energy:'Економія енергії',
    reports:'Звіти',
    profile:'Профіль і канали сповіщень'
  };
  $('#title').textContent=titles[k]||(R[k]&&R[k].t)||'';
  $('#sub').textContent='';
  currentRefresh=null;

  if(k==='dashboard'){await dashboard();currentRefresh=dashboard}
  else if(k==='map'){currentRefresh=await map()}
  else if(k==='scenarios'){currentRefresh=await scenarios()}
  else if(k==='energy'){await energy();currentRefresh=energy}
  else if(k==='reports'){await reports();currentRefresh=reports}
  else if(k==='profile'){await profile()}
  else if(R[k]){currentRefresh=await list(k)}
  else{location.hash='#dashboard'}
}

window.addEventListener('hashchange',()=>tok&&route());

$('#autoRef').onchange=e=>{
  clearInterval(autoTimer);
  if(e.target.checked){
    autoTimer=setInterval(()=>{
      if($('#modal').style.display==='none'&&currentRefresh){
        currentRefresh();
        updateNavBadges();
      }
      checkHealth();
    },15000);
  }
};

/* ---------- Theme switcher ---------- */
function applyTheme(t){
  if(t)document.documentElement.setAttribute('data-theme',t);
  else document.documentElement.removeAttribute('data-theme');
  try{localStorage.setItem('ui_theme',t||'')}catch{}
}
try{const saved=localStorage.getItem('ui_theme');if(saved)applyTheme(saved)}catch{}
$('#themeBtn').onclick=()=>{
  const cur=document.documentElement.getAttribute('data-theme');
  applyTheme(cur==='dark'?'light':'dark');
};

/* ---------- Global Quick Search (Ctrl+K) ---------- */
async function openQuickSearch(){
  await syncContext();
  openModal('Швидкий пошук по мережі',`
    <input id="qsInput" placeholder="Введіть назву вулиці, серійний № ШУВО, ID або координати…" style="width:100%;margin-bottom:12px">
    <div id="qsResults"><div class="mut">Почніть вводити запит, щоб знайти вулицю, контролер або світильник.</div></div>
  `,box=>{
    const inp=box.querySelector('#qsInput');
    const res=box.querySelector('#qsResults');
    setTimeout(()=>inp.focus(),30);
    inp.oninput=()=>{
      const q=inp.value.trim().toLowerCase();
      if(!q){res.innerHTML='<div class="mut">Почніть вводити запит…</div>';return}
      const out=[];
      Object.values(CTX.zones).filter(z=>z.zone_name.toLowerCase().includes(q)||String(z.zone_id)===q).slice(0,5).forEach(z=>{
        out.push(`<div class="qs-item" data-go-zone="${esc(z.zone_name)}">
          <div><b>🛣 Вулиця: ${esc(z.zone_name)}</b><div class="mut" style="font-size:12px">${z.latitude.toFixed(5)}, ${z.longitude.toFixed(5)}</div></div>
          <span class="tag normal">Зона #${z.zone_id}</span>
        </div>`);
      });
      Object.values(CTX.controllers).filter(c=>c.serial_number.toLowerCase().includes(q)||(c.zone_name||'').toLowerCase().includes(q)||String(c.controller_id)===q).slice(0,6).forEach(c=>{
        const z=c.zone_name||CTX.zones[c.zone_id]?.zone_name||'';
        out.push(`<div class="qs-item" data-go-ctrl="${esc(c.serial_number)}">
          <div><b>🎛 ШУВО: ${esc(c.serial_number)}</b><div class="mut" style="font-size:12px">🛣 ${esc(z)}</div></div>
          <span class="tag ${esc(c.status)}">${esc(c.status)}</span>
        </div>`);
      });
      Object.values(CTX.luminaires).filter(l=>String(l.luminaire_id)===q||(l.zone_name||'').toLowerCase().includes(q)||(l.controller_serial||'').toLowerCase().includes(q)).slice(0,8).forEach(l=>{
        out.push(`<div class="qs-item" data-go-lum="${l.luminaire_id}">
          <div><b>💡 ${esc(l.zone_name)} · поз. ${l.position_no} (#${l.luminaire_id})</b><div class="mut" style="font-size:12px">ШУВО: ${esc(l.controller_serial)} · 📍 ${l.latitude.toFixed(5)}, ${l.longitude.toFixed(5)}</div></div>
          <span class="tag ${esc(l.state)}">${esc(l.state)}</span>
        </div>`);
      });
      res.innerHTML=out.length?out.join(''):'<div class="mut">Збігів не знайдено.</div>';
      res.querySelectorAll('[data-go-zone]').forEach(el=>el.onclick=()=>{closeModal();goFilteredList('luminaires',{zone_name:el.dataset.goZone})});
      res.querySelectorAll('[data-go-ctrl]').forEach(el=>el.onclick=()=>{closeModal();goFilteredList('luminaires',{controller_serial:el.dataset.goCtrl})});
      res.querySelectorAll('[data-go-lum]').forEach(el=>el.onclick=()=>{closeModal();goMapLuminaire(Number(el.dataset.goLum))});
    };
  });
}

$('#quickSearchBtn').onclick=openQuickSearch;
window.addEventListener('keydown',e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
    e.preventDefault();
    if(tok)openQuickSearch();
  }
});

async function start(){
  try{me=await api('/auth/me')}catch(e){toast(e.message);return logout()}
  $('#login').style.display='none';
  $('#app').style.display='block';
  $('#who').textContent=me.full_name+(me.role?' · '+me.role.role_name:'');
  buildNav();
  checkHealth();
  await syncContext(true);
  route();
}

(function init(){
  const b=ss.getItem('base');
  if(b)$('#base').value=b;
  else if(/^https?:$/.test(location.protocol))$('#base').value=location.origin; // фронтенд віддається самим API
  tok=ss.getItem('tok');
  rtok=ss.getItem('rtok');
  if(tok&&b){base=b;start()}
})();
