(() => {
'use strict';

const FMETA = {
  none:          ['Норма', '✅'],
  led_failure:   ['Вихід з ладу LED', '💀'],
  short_circuit: ['Коротке замикання', '⚡'],
  overvoltage:   ['Перенапруга', '📈'],
  undervoltage:  ['Занижена напруга', '📉'],
  overheating:   ['Перегрів', '🔥'],
  no_link:       ['Лампа не відповідає', '📵'],
  phase_loss:    ['Обрив фази', '🔌'],
  offline:       ['ШУВО офлайн', '⛔'],
};
const FAULT_KEYS = ['none', 'led_failure', 'short_circuit', 'overvoltage', 'undervoltage', 'overheating', 'no_link'];
const DURATIONS = [['', 'до ремонту'], ['60', '1 хв'], ['180', '3 хв'], ['600', '10 хв'], ['1800', '30 хв']];
const LOG_KINDS = {
  fault: ['⚠️', 'Несправності'], repair: ['🔧', 'Ремонт'], scenario: ['⚡', 'Сценарії'], cmd: ['⬇️', 'Команди'],
  sensor: ['🚶', 'Датчики'], register: ['📡', 'Реєстрація'], ctrl: ['🎛', 'Об’єкти'], mqtt: ['🔗', 'MQTT'],
  sim: ['⚙️', 'Система'], ping: ['📶', 'Ping'], tx: ['⬆️', 'Телеметрія'],
};
const SCENARIOS = [
  {id: 'storm', ic: '⛈', t: 'Гроза', d: 'Перенапруга 259–272 В на ~40 % світильників ШУВО.', exp: 'Перенапруга · high (через 60 с)'},
  {id: 'sag', ic: '📉', t: 'Просідання напруги', d: '182–199 В на всіх справних світильниках ШУВО.', exp: 'Занижена напруга · high'},
  {id: 'phase_loss', ic: '🔌', t: 'Обрив фази', d: 'Зникає одна з фаз L1–L3: кожен третій світильник без живлення, решта в нормі.', exp: 'Відсутність живлення у фазі · critical'},
  {id: 'short', ic: '⚡', t: 'Коротке замикання', d: 'Струм 220–340 % номіналу на одному світильнику.', exp: 'КЗ · critical'},
  {id: 'led_mass', ic: '💀', t: 'Відмова LED', d: '«Кількість» випадкових світильників: потужність < 12 % очікуваної.', exp: 'Вихід з ладу LED · medium'},
  {id: 'overheat', ic: '🔥', t: 'Перегрів', d: 'Корпус нагрівається до ~90 °C. Потрібен поріг temperature у «Порогах».', exp: 'Перегрів'},
  {id: 'offline', ic: '⛔', t: 'Втрата зв’язку', d: 'ШУВО перестає відповідати на ping і надсилати телеметрію.', exp: 'Немає зв’язку (no_link)'},
  {id: 'walk', ic: '🚶', t: 'Пішохід', d: 'Датчики руху спрацьовують по черзі вздовж вулиці (крок 2 с).', exp: 'Світлова хвиля (димування)'},
];

const S = {
  ctrls: {}, lums: {}, sens: {}, status: {}, hist: {},
  open: new Set(JSON.parse(localStorage.getItem('sim.open') || '[]')),
  sel: null, filter: 'all', q: '',
  log: [], logOff: new Set(JSON.parse(localStorage.getItem('sim.logOff') || '["tx","ping"]')),
  unread: 0, tab: 'objects', fitted: false, motion: {},
};
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const num = (v, d = 1) => v == null || isNaN(v) ? '—' : Number(v).toLocaleString('uk-UA', {maximumFractionDigits: d, minimumFractionDigits: 0});
const eff = l => l.effective || 'none';
const isAlert = e => e !== 'none' && e !== 'offline';
const timeHM = iso => { try { return new Date(iso).toLocaleTimeString('uk-UA', {hour: '2-digit', minute: '2-digit', second: '2-digit'}); } catch { return ''; } };
const saveOpen = () => localStorage.setItem('sim.open', JSON.stringify([...S.open]));

async function api(method, path, body) {
  const opt = {method, headers: {'Content-Type': 'application/json'}};
  if (body !== undefined) opt.body = JSON.stringify(body);
  let r;
  try { r = await fetch(path, opt); } catch (e) { toast('Симулятор недоступний', 'bad'); throw e; }
  const txt = await r.text();
  let data = null; try { data = txt ? JSON.parse(txt) : null; } catch {  }
  if (!r.ok) {
    let msg = data && data.detail;
    if (Array.isArray(msg)) msg = msg.map(x => x.msg).join('; ');
    toast(msg || `Помилка ${r.status}`, 'bad');
    throw new Error(msg || r.status);
  }
  return data;
}
function toast(text, kind = 'info', ms = 3800) {
  const el = document.createElement('div');
  el.className = 'toast ' + kind; el.textContent = text;
  $('#toasts').appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transition = 'opacity .3s'; setTimeout(() => el.remove(), 320); }, ms);
}

const map = L.map('map', {zoomControl: true, preferCanvas: false}).setView([50.45, 30.52], 13);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 19, className: 'dark-tiles', attribution: '© OpenStreetMap'}).addTo(map);
const lampLayer = L.layerGroup().addTo(map);
const ctrlLayer = L.layerGroup().addTo(map);
const mk = {lamp: {}, ctrl: {}};
const FitCtl = L.Control.extend({
  options: {position: 'topleft'},
  onAdd() {
    const d = L.DomUtil.create('div', 'leaflet-bar');
    d.innerHTML = '<a href="#" title="Показати всі об’єкти" role="button">⤢</a>';
    L.DomEvent.on(d, 'click', e => { L.DomEvent.stop(e); fitAll(); });
    return d;
  },
});
map.addControl(new FitCtl());

function fitAll(serial) {
  const pts = Object.values(S.lums).filter(l => !serial || l.controller_serial === serial).map(l => [l.latitude, l.longitude]);
  if (!serial) Object.values(S.ctrls).forEach(c => pts.push([c.latitude, c.longitude]));
  if (!pts.length) return;
  const b = L.latLngBounds(pts);
  if (b.isValid()) map.fitBounds(b.pad(0.15), {maxZoom: 18});
}

function lampIcon(l) {
  const e = eff(l);
  const lit = ['none', 'overvoltage', 'undervoltage', 'overheating', 'short_circuit'].includes(e) && l.current_brightness_pct > 0;
  const g = lit ? Math.round(14 + l.current_brightness_pct * 0.34) : 0;
  const cls = `lm st-${e}${isAlert(e) ? ' alert' : ''}${S.sel === l.luminaire_id ? ' sel' : ''}${S.motion[l.luminaire_id] ? ' motion' : ''}`;
  const key = cls + '|' + g;
  return {key, icon: L.divIcon({className: cls, iconSize: [12, 12], iconAnchor: [6, 6],
    html: (g ? `<span class="glow" style="width:${g}px;height:${g}px"></span>` : '') + '<i></i>'})};
}
function upsertLampMarker(l) {
  let m = mk.lamp[l.luminaire_id];
  const {key, icon} = lampIcon(l);
  if (!m) {
    m = L.marker([l.latitude, l.longitude], {icon, draggable: true, autoPan: true, keyboard: false}).addTo(lampLayer);
    m._key = key;
    m.on('click', () => selectLamp(l.luminaire_id, false));
    m.on('dragstart', () => { m._drag = true; });
    m.on('dragend', async e => {
      const p = e.target.getLatLng();
      try {
        const u = await api('PATCH', `/api/luminaires/${l.luminaire_id}`, {latitude: p.lat, longitude: p.lng});
        mergeLum(u);
        toast(`#${l.luminaire_id}: координати ${p.lat.toFixed(5)}, ${p.lng.toFixed(5)}`, 'ok', 2000);
      } finally { m._drag = false; }
    });
    m.bindTooltip(() => tipHtml(S.lums[l.luminaire_id] || l), {direction: 'top', offset: [0, -6], opacity: .95});
    mk.lamp[l.luminaire_id] = m;
  } else {
    if (m._key !== key) { m.setIcon(icon); m._key = key; }
    if (!m._drag) {
      const ll = m.getLatLng();
      if (ll.lat !== l.latitude || ll.lng !== l.longitude) m.setLatLng([l.latitude, l.longitude]);
    }
  }
}
function tipHtml(l) {
  const e = eff(l);
  return `<b>#${l.luminaire_id} ${esc(l.name)}</b><br>${esc(l.controller_serial)} · поз. ${l.position} · L${l.phase}<br>`
    + `${FMETA[e][1]} ${FMETA[e][0]} · ${l.current_brightness_pct}%<br>`
    + `<span class="mono">${num(l.voltage_v)} В · ${num(l.power_w)} Вт · ${num(l.temperature_c)} °C</span>`;
}
function upsertCtrlMarker(c) {
  const lamps = lampsOf(c.serial_number);
  const fault = lamps.some(l => isAlert(eff(l)));
  const cls = `cm${c.status !== 'online' ? ' offline' : ''}${fault ? ' fault' : ''}`;
  let m = mk.ctrl[c.serial_number];
  const icon = L.divIcon({className: cls, iconSize: [22, 22], iconAnchor: [11, 11], html: '<div>🎛</div>'});
  if (!m) {
    m = L.marker([c.latitude, c.longitude], {icon, zIndexOffset: 500}).addTo(ctrlLayer);
    m.on('click', () => { openCtrl(c.serial_number, true); });
    m.bindTooltip(() => `<b>${esc(c.serial_number)}</b><br>${esc(c.name)}<br>${lampsOf(c.serial_number).length} світильників`, {direction: 'top', offset: [0, -10]});
    mk.ctrl[c.serial_number] = m;
  } else {
    if (m._cls !== cls) m.setIcon(icon);
    m.setLatLng([c.latitude, c.longitude]);
  }
  m._cls = cls;
}
function syncMarkers() {
  for (const id of Object.keys(mk.lamp)) if (!S.lums[id]) { lampLayer.removeLayer(mk.lamp[id]); delete mk.lamp[id]; }
  for (const s of Object.keys(mk.ctrl)) if (!S.ctrls[s]) { ctrlLayer.removeLayer(mk.ctrl[s]); delete mk.ctrl[s]; }
  Object.values(S.lums).forEach(upsertLampMarker);
  Object.values(S.ctrls).forEach(upsertCtrlMarker);
}
function renderLegend() {
  $('#legend').innerHTML = ['none', 'led_failure', 'short_circuit', 'overvoltage', 'undervoltage', 'overheating', 'phase_loss', 'no_link', 'offline']
    .map(k => `<span><i class="dot st-${k}"></i>${FMETA[k][0]}</span>`).join('');
}

const lampsOf = serial => Object.values(S.lums).filter(l => l.controller_serial === serial).sort((a, b) => a.position - b.position);
const sensorsOf = lid => Object.values(S.sens).filter(s => s.luminaire_id === lid).sort((a, b) => a.sensor_type.localeCompare(b.sensor_type));

function applyInit(m) {
  S.ctrls = {}; S.lums = {}; S.sens = {};
  (m.controllers || []).forEach(c => S.ctrls[c.serial_number] = c);
  (m.luminaires || []).forEach(l => S.lums[l.luminaire_id] = l);
  (m.sensors || []).forEach(s => S.sens[s.sensor_id] = s);
  if (m.status) applyStatus(m.status);
  if (S.sel && !S.lums[S.sel]) closeDrawer();
  renderList(); syncMarkers(); fillScTargets();
  if (S.sel) renderDrawer();
  if (!S.fitted && Object.keys(S.lums).length) { S.fitted = true; fitAll(); }
}
function mergeLum(l) {
  const prev = S.lums[l.luminaire_id];
  S.lums[l.luminaire_id] = prev ? {...prev, ...l} : l;
  const cur = S.lums[l.luminaire_id];
  if (prev && prev._drag) { cur.latitude = prev.latitude; cur.longitude = prev.longitude; }
  updateLampRow(cur); upsertLampMarker(cur);
  if (S.sel === cur.luminaire_id) updateDrawer();
  return prev && prev.controller_serial;
}
function applyTelemetry(m) {
  const touched = new Set();
  (m.luminaires || []).forEach(l => {
    mergeLum(l); touched.add(l.controller_serial);
    if (l.last_update && l.effective !== 'offline' && l.effective !== 'no_link') {
      const h = S.hist[l.luminaire_id];
      if (h && (!h.length || h[h.length - 1][0] !== l.last_update))
        h.push([l.last_update, l.voltage_v, l.current_a, l.power_w, l.temperature_c, l.current_brightness_pct]), h.length > 60 && h.shift();
    }
  });
  (m.sensors || []).forEach(s => { S.sens[s.sensor_id] = s; });
  touched.forEach(s => { updateCtrlHead(s); S.ctrls[s] && upsertCtrlMarker(S.ctrls[s]); });
  if (S.sel) { updateDrawer(); drawSparks(); }
}
function applySensors(m) {
  (m.sensors || []).forEach(s => {
    S.sens[s.sensor_id] = s;
    if (s.sensor_type === 'motion' && s.reading_value >= 1 && s.luminaire_id) flashMotion(s.luminaire_id);
  });
  if (S.sel) updateSensorsBox();
}
function flashMotion(lid) {
  S.motion[lid] = true;
  const l = S.lums[lid]; if (l) upsertLampMarker(l);
  const row = $('#lamp-' + lid); if (row) { row.classList.remove('flash'); void row.offsetWidth; row.classList.add('flash'); }
  clearTimeout(flashMotion['t' + lid]);
  flashMotion['t' + lid] = setTimeout(() => { delete S.motion[lid]; const x = S.lums[lid]; if (x) upsertLampMarker(x); }, 1600);
}

function applyStatus(st) {
  S.status = st;
  const p = $('#pMqtt');
  p.className = 'pill ' + (st.mqtt ? 'ok' : 'bad');
  p.title = (st.mqtt ? 'Підключено до ' : 'Немає з’єднання з ') + (st.broker || 'брокером');
  $('#btnPause').classList.toggle('paused', !!st.paused);
  $('#btnPause').textContent = st.paused ? '▶' : '⏸';
  $('#btnPause').title = st.paused ? 'Продовжити телеметрію' : 'Призупинити телеметрію';
  $('#btnTick').title = 'Надіслати телеметрію зараз' + (st.msg_rate > 20 ? ` · ⚠ ${num(st.msg_rate)} повідомл./с — бекенд може не встигати; збільште інтервал` : '');
  $('#countdown').textContent = st.paused ? 'пауза' : Math.ceil(st.next_tick_in || 0) + ' с';
  const sel = $('#interval');
  if (document.activeElement !== sel) {
    const v = String(+st.interval);
    if (![...sel.options].some(o => o.value === v)) sel.add(new Option(v, v));
    sel.value = v;
  }
  $$('#lightSeg button').forEach(b => b.classList.toggle('on', b.dataset.m === st.light_mode));
  const ctrls = Object.values(S.ctrls), lums = Object.values(S.lums);
  const online = ctrls.filter(c => c.status === 'online').length;
  const faults = lums.filter(l => isAlert(eff(l))).length;
  const off = lums.filter(l => eff(l) === 'offline').length;
  $('#kpis').innerHTML = [
    ['ШУВО', `${online}/${ctrls.length}`, online < ctrls.length ? 'warn' : ''],
    ['Світильники', lums.length, ''],
    ['Аварії', faults, faults ? 'bad' : 'ok'],
    ['Без зв’язку', off, off ? 'warn' : ''],
    ['Навантаження', num((st.power_w || 0) / 1000, 2) + ' кВт', ''],
    ['Енергія', num(st.energy_kwh, 2) + ' кВт·год', ''],
    ['Повітря', (st.daytime ? '☀️ ' : '🌙 ') + num(st.ambient_c) + ' °C', ''],
    ['MQTT, повідомл./с', num(st.msg_rate), st.msg_rate > 20 ? 'warn' : ''],
  ].map(([k, v, c]) => `<div class="kpi ${c}"><b>${v}</b>${k}</div>`).join('');
  const s = st.stats || {};
  $('#stats').innerHTML = [
    ['telemetry', 'телеметрія ⬆'], ['sensor', 'датчики ⬆'], ['commands', 'команди ⬇'], ['acks', 'ack ⬆'],
    ['pings', 'ping ⬇'], ['registrations', 'реєстрації'], ['faults', 'несправності'], ['repairs', 'ремонти'],
  ].map(([k, t]) => `<div class="stat"><b>${(s[k] || 0).toLocaleString('uk-UA')}</b><small>${t}</small></div>`).join('');
  $('#saveNote').textContent = (st.autosave ? 'Автозбереження увімкнено. ' : '') + (st.saved_at ? 'Збережено ' + timeHM(st.saved_at) : 'Ще не збережено');
}

function matches(c, lamps) {
  if (S.filter === 'fault' && !lamps.some(l => isAlert(eff(l)))) return false;
  if (S.filter === 'offline' && c.status === 'online') return false;
  if (!S.q) return true;
  const q = S.q.toLowerCase();
  return [c.serial_number, c.name, c.zone].some(x => String(x).toLowerCase().includes(q))
    || lamps.some(l => String(l.name).toLowerCase().includes(q) || ('#' + l.luminaire_id) === q);
}
function renderList() {
  const box = $('#ctrlList');
  const ctrls = Object.values(S.ctrls).sort((a, b) => a.name.localeCompare(b.name, 'uk'));
  if (!ctrls.length) {
    box.innerHTML = `<div class="empty"><b>Ще немає жодного ШУВО</b>Натисніть «＋ Вулиця» — симулятор розставить світильники з датчиками,
      зареєструє контролер на сервері й почне надсилати телеметрію.</div>`;
    return;
  }
  const parts = [];
  let shown = 0;
  for (const c of ctrls) {
    const lamps = lampsOf(c.serial_number);
    if (!matches(c, lamps)) continue;
    shown++;
    parts.push(ctrlCard(c, lamps));
  }
  box.innerHTML = shown ? parts.join('') : '<div class="empty">Нічого не знайдено</div>';
}
function ctrlBadges(c, lamps) {
  const faults = lamps.filter(l => isAlert(eff(l))).length;
  const p = lamps.reduce((a, l) => a + (eff(l) === 'offline' ? 0 : (l.power_w || 0)), 0);
  return `<span class="bdg">${lamps.length} 💡</span>`
    + (faults ? `<span class="bdg bad">${faults} ⚠</span>` : '')
    + (c.lost_phases && c.lost_phases.length ? `<span class="bdg bad">L${c.lost_phases.join(',')} ✕</span>` : '')
    + (c.status === 'online' ? `<span class="bdg">${num(p, 0)} Вт</span>` : '<span class="bdg warn">офлайн</span>');
}
function ctrlCard(c, lamps) {
  const open = S.open.has(c.serial_number);
  const fault = lamps.some(l => isAlert(eff(l)));
  const lost = new Set(c.lost_phases || []);
  const avgB = lamps.length ? Math.round(lamps.reduce((a, l) => a + l.target_brightness_pct, 0) / lamps.length) : 70;
  const body = open ? `<div class="c-body">
      <div class="c-acts">
        <span class="phase"><span>Фази</span>${[1, 2, 3].map(p => `<button data-a="phase" data-p="${p}" class="${lost.has(p) ? 'lost' : ''}" title="${lost.has(p) ? 'Відновити' : 'Обірвати'} фазу L${p}">L${p}</button>`).join('')}</span>
        <button class="btn sm" data-a="walk" title="Пішохід уздовж вулиці">🚶</button>
        <button class="btn sm" data-a="repair" title="Відремонтувати все на цьому ШУВО">🔧</button>
        <button class="btn sm" data-a="register" title="Надіслати реєстрацію на сервер">📡</button>
        <button class="btn sm" data-a="fit" title="Показати на карті">🎯</button>
        <button class="btn sm" data-a="edit" title="Редагувати">✎</button>
        <button class="btn sm danger" data-a="del" title="Видалити ШУВО">🗑</button>
      </div>
      <div class="c-bright">☀ Усім<input type="range" min="0" max="100" value="${avgB}" data-a="bright"><b class="mono" style="width:38px">${avgB}%</b></div>
      <div class="lamps">${lamps.map(lampRow).join('')}</div>
      <button class="btn sm" data-a="addlamp" style="margin-top:6px;width:100%">＋ Світильник</button>
    </div>` : '';
  return `<div class="ctrl${open ? ' open' : ''}${c.status !== 'online' ? ' offline' : ''}${fault ? ' has-fault' : ''}" data-serial="${esc(c.serial_number)}" id="c-${esc(c.serial_number)}">
    <div class="c-head" data-a="toggle">
      <span class="chev">▶</span>
      <div class="c-title"><b>${esc(c.name)}</b><small class="mono">${esc(c.serial_number)} · ${esc(c.zone)}</small></div>
      <div class="c-badges">${ctrlBadges(c, lamps)}</div>
      <label class="sw" title="${c.status === 'online' ? 'Вимкнути' : 'Увімкнути'} контролер" data-a="noop"><input type="checkbox" data-a="online" ${c.status === 'online' ? 'checked' : ''}><span></span></label>
    </div>${body}</div>`;
}
function lampLine(l) {
  const e = eff(l);
  if (e === 'offline') return 'немає зв’язку з ШУВО';
  if (e === 'no_link') return 'не відповідає';
  return `${num(l.voltage_v, 0)} В · ${num(l.power_w, 0)} Вт · ${num(l.temperature_c, 0)} °C`;
}
function lampRow(l) {
  const e = eff(l);
  return `<div class="lamp${S.sel === l.luminaire_id ? ' sel' : ''}" id="lamp-${l.luminaire_id}" data-lid="${l.luminaire_id}">
    <i class="dot st-${e}"></i><span class="pos">${l.position}·L${l.phase}</span>
    <div class="nm"><b>${esc(l.name)}</b><small>${lampLine(l)}</small></div>
    <div class="lv">${e !== 'none' ? `<span class="tag st-${e}">${FMETA[e][0]}</span>` : `<span class="mono mut" style="font-size:11px">${l.current_brightness_pct}%</span>`}
      <span class="bar"><i style="width:${e === 'none' || isAlert(e) ? l.current_brightness_pct : 0}%"></i></span></div></div>`;
}
function updateLampRow(l) {
  const row = $('#lamp-' + l.luminaire_id);
  if (!row) return;
  const fresh = document.createElement('div');
  fresh.innerHTML = lampRow(l);
  const n = fresh.firstElementChild;
  if (row.classList.contains('flash')) n.classList.add('flash');
  row.replaceWith(n);
}
function updateCtrlHead(serial) {
  const card = $(`.ctrl[data-serial="${CSS.escape(serial)}"]`);
  const c = S.ctrls[serial];
  if (!card || !c) return;
  const lamps = lampsOf(serial);
  card.querySelector('.c-badges').innerHTML = ctrlBadges(c, lamps);
  card.classList.toggle('has-fault', lamps.some(l => isAlert(eff(l))));
}
function openCtrl(serial, scroll) {
  S.open.add(serial); saveOpen();
  if (S.tab !== 'objects') switchTab('objects');
  if (S.q || S.filter !== 'all') { S.q = ''; $('#search').value = ''; setFilter('all'); }
  renderList();
  if (scroll) { const el = $(`.ctrl[data-serial="${CSS.escape(serial)}"]`); el && el.scrollIntoView({block: 'start', behavior: 'smooth'}); }
}

$('#ctrlList').addEventListener('click', async e => {
  const t = e.target.closest('[data-a],[data-lid]');
  if (!t) return;
  const card = t.closest('.ctrl'); const serial = card && card.dataset.serial;
  if (t.dataset.lid && !t.dataset.a) return selectLamp(+t.dataset.lid, true);
  const a = t.dataset.a;
  if (a === 'noop' || a === 'online' || a === 'bright') return;
  if (a === 'toggle') {
    if (e.target.closest('.sw')) return;
    S.open.has(serial) ? S.open.delete(serial) : S.open.add(serial); saveOpen(); renderList(); return;
  }
  const c = S.ctrls[serial];
  if (a === 'phase') {
    const p = +t.dataset.p, lost = !(c.lost_phases || []).includes(p);
    await api('POST', `/api/controllers/${encodeURIComponent(serial)}/phase`, {phase: p, lost});
    toast(lost ? `L${p} обірвано на ${serial}` : `L${p} відновлено`, lost ? 'warn' : 'ok');
  } else if (a === 'walk') {
    const r = await api('POST', '/api/scenario', {name: 'walk', serial, step_s: 2}); toast(r.text, 'info');
  } else if (a === 'repair') {
    const r = await api('POST', `/api/controllers/${encodeURIComponent(serial)}/repair`); toast(`Відремонтовано: ${r.repaired}`, 'ok');
  } else if (a === 'register') {
    await api('POST', `/api/controllers/${encodeURIComponent(serial)}/register`); toast('Реєстрацію надіслано', 'ok');
  } else if (a === 'fit') {
    fitAll(serial);
  } else if (a === 'edit') {
    editCtrl(c);
  } else if (a === 'del') {
    if (!confirm(`Видалити ${serial} разом зі світильниками й датчиками?\n(На сервері контролер залишиться — видаліть його там окремо.)`)) return;
    await api('DELETE', `/api/controllers/${encodeURIComponent(serial)}`); S.open.delete(serial); saveOpen();
  } else if (a === 'addlamp') {
    addLamp(c);
  }
});
$('#ctrlList').addEventListener('change', async e => {
  const t = e.target; const card = t.closest('.ctrl'); if (!card) return;
  const serial = card.dataset.serial;
  if (t.dataset.a === 'online') {
    await api('PATCH', `/api/controllers/${encodeURIComponent(serial)}`, {status: t.checked ? 'online' : 'offline'})
      .catch(() => { t.checked = !t.checked; });
  } else if (t.dataset.a === 'bright') {
    await api('POST', `/api/controllers/${encodeURIComponent(serial)}/brightness`, {brightness_pct: +t.value});
  }
});
$('#ctrlList').addEventListener('input', e => {
  if (e.target.dataset.a === 'bright') e.target.nextElementSibling.textContent = e.target.value + '%';
});
$('#search').addEventListener('input', e => { S.q = e.target.value.trim(); renderList(); });
function setFilter(f) { S.filter = f; $$('#filterChips button').forEach(b => b.classList.toggle('on', b.dataset.f === f)); }
$('#filterChips').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; setFilter(b.dataset.f); renderList(); });

async function selectLamp(lid, pan) {
  const prev = S.sel;
  S.sel = lid;
  [prev, lid].forEach(id => { const l = S.lums[id]; if (l) { updateLampRow(l); upsertLampMarker(l); } });
  const l = S.lums[lid]; if (!l) return;
  if (pan) map.panTo([l.latitude, l.longitude]);
  if (!S.open.has(l.controller_serial)) { S.open.add(l.controller_serial); saveOpen(); renderList(); }
  const row = $('#lamp-' + lid); row && row.scrollIntoView({block: 'nearest'});
  renderDrawer();
  try { const h = await api('GET', `/api/luminaires/${lid}/history`); S.hist[lid] = h.items; drawSparks(); } catch {  }
}
function closeDrawer() {
  const prev = S.sel; S.sel = null; $('#drawer').hidden = true;
  const l = S.lums[prev]; if (l) { updateLampRow(l); upsertLampMarker(l); }
}
function renderDrawer() {
  const l = S.lums[S.sel]; const d = $('#drawer');
  if (!l) { d.hidden = true; return; }
  d.hidden = false;
  d.innerHTML = `
    <div class="d-head"><div class="t"><b>#${l.luminaire_id} · ${esc(l.name)}</b>
      <small class="mono">${esc(l.controller_serial)} · позиція ${l.position} · фаза L${l.phase} · ${num(l.rated_power_w, 0)} Вт</small></div>
      <span class="tag" id="dTag"></span><button class="x" id="dClose" title="Закрити">×</button></div>
    <div class="d-body">
      <div class="d-sec"><h4>Вимірювання</h4><div class="metrics" id="dMetrics"></div><div class="timer" id="dTimer"></div></div>
      <div class="d-sec spark"><figure><figcaption><span>Потужність, Вт</span><span id="spP"></span></figcaption><canvas data-k="3" data-c="#f5bd1f"></canvas></figure>
        <figure><figcaption><span>Напруга, В</span><span id="spV"></span></figcaption><canvas data-k="1" data-c="#6ea8ff" data-band="207,253"></canvas></figure>
        <figure><figcaption><span>Температура, °C</span><span id="spT"></span></figcaption><canvas data-k="4" data-c="#ff8f6b"></canvas></figure></div>
      <div class="d-sec"><h4>Несправність</h4>
        <div class="row" style="margin-bottom:6px"><select id="dDur">${DURATIONS.map(([v, t]) => `<option value="${v}">${t}</option>`).join('')}</select></div>
        <div class="faults" id="dFaults">${FAULT_KEYS.map(k => `<button data-f="${k}" class="st-${k}"><i class="dot st-${k}"></i>${FMETA[k][1]} ${FMETA[k][0]}</button>`).join('')}</div></div>
      <div class="d-sec"><h4>Яскравість (локально, без сервера)</h4>
        <div class="row"><input type="range" id="dBright" min="0" max="100"><b class="mono" id="dBrightV" style="flex:0 0 42px"></b></div></div>
      <div class="d-sec"><h4>Датчики</h4><div class="sens" id="dSens"></div></div>
      <div class="d-sec"><h4>Параметри</h4>
        <div class="row" style="margin-bottom:6px"><input id="dName" value="${esc(l.name)}" title="Назва"><input id="dPow" type="number" min="1" step="1" value="${l.rated_power_w}" title="Номінальна потужність, Вт" style="flex:0 0 80px"></div>
        <div class="row"><input id="dLat" type="number" step="any" value="${l.latitude.toFixed(6)}"><input id="dLon" type="number" step="any" value="${l.longitude.toFixed(6)}">
          <button class="btn sm" id="dPick" title="Вказати на карті">📍</button></div></div>
    </div>
    <div class="d-foot"><button class="btn danger sm" id="dDel">🗑 Видалити</button><button class="btn primary sm" id="dSave">Зберегти параметри</button></div>`;
  $('#dClose').onclick = closeDrawer;
  $('#dFaults').onclick = async e => {
    const b = e.target.closest('button'); if (!b) return;
    const dur = $('#dDur').value;
    const u = await api('POST', `/api/luminaires/${l.luminaire_id}/fault`, {fault: b.dataset.f, duration_s: dur ? +dur : null});
    mergeLum(u); updateCtrlHead(u.controller_serial);
    toast(b.dataset.f === 'none' ? `#${l.luminaire_id} відремонтовано` : `#${l.luminaire_id}: ${FMETA[b.dataset.f][0]}${dur ? ' на ' + $('#dDur').selectedOptions[0].text : ''}`, b.dataset.f === 'none' ? 'ok' : 'warn');
  };
  const br = $('#dBright');
  br.oninput = () => { $('#dBrightV').textContent = br.value + '%'; };
  br.onchange = async () => { mergeLum(await api('PATCH', `/api/luminaires/${l.luminaire_id}`, {brightness_pct: +br.value})); };
  $('#dPick').onclick = () => pickPoint('Клацніть, де стоїть опора', p => {
    $('#dLat').value = p.lat.toFixed(6); $('#dLon').value = p.lng.toFixed(6); $('#dSave').click();
  });
  $('#dSave').onclick = async () => {
    const u = await api('PATCH', `/api/luminaires/${l.luminaire_id}`, {
      name: $('#dName').value.trim() || l.name, rated_power_w: +$('#dPow').value || l.rated_power_w,
      latitude: +$('#dLat').value, longitude: +$('#dLon').value});
    mergeLum(u); toast('Збережено', 'ok', 1500);
  };
  $('#dDel').onclick = async () => {
    if (!confirm(`Видалити світильник #${l.luminaire_id} і його датчики?`)) return;
    await api('DELETE', `/api/luminaires/${l.luminaire_id}`); closeDrawer();
  };
  $('#dSens').onclick = async e => {
    const b = e.target.closest('button'); if (!b) return;
    const sid = +b.dataset.sid;
    if (b.dataset.a === 'trig') { await api('POST', `/api/sensors/${sid}/trigger`); }
    else if (b.dataset.a === 'set') {
      const v = parseFloat(b.parentElement.querySelector('input').value); if (isNaN(v) || v < 0) return toast('Вкажіть люкси ≥ 0', 'warn');
      S.sens[sid] = await api('PATCH', `/api/sensors/${sid}`, {reading_value: v}); updateSensorsBox();
    } else if (b.dataset.a === 'auto') { S.sens[sid] = await api('PATCH', `/api/sensors/${sid}`, {manual_override: false}); updateSensorsBox(); }
    else if (b.dataset.a === 'act') { S.sens[sid] = await api('PATCH', `/api/sensors/${sid}`, {is_active: !S.sens[sid].is_active}); updateSensorsBox(); }
  };
  updateDrawer(); updateSensorsBox(); drawSparks();
}
function updateDrawer() {
  const l = S.lums[S.sel]; if (!l || $('#drawer').hidden || !$('#dMetrics')) return;
  const e = eff(l);
  const tag = $('#dTag'); tag.className = 'tag st-' + e; tag.textContent = FMETA[e][1] + ' ' + FMETA[e][0];
  const silent = e === 'offline' || e === 'no_link';
  const vb = l.voltage_v < 207 || l.voltage_v > 253;
  $('#dMetrics').innerHTML = [
    ['Напруга', num(l.voltage_v) + ' В', !silent && vb], ['Струм', num(l.current_a, 3) + ' А', e === 'short_circuit'],
    ['Потужність', num(l.power_w) + ' Вт', e === 'led_failure'], ['Темп.', num(l.temperature_c) + ' °C', l.temperature_c > 75],
    ['cos φ', l.cos_phi == null ? '—' : num(l.cos_phi, 2), false], ['Яскравість', l.current_brightness_pct + '%', false],
    ['Енергія', num(l.energy_wh / 1000, 3) + ' кВт·год', false], ['Оновлено', l.last_update ? timeHM(l.last_update) : '—', silent],
  ].map(([k, v, bad]) => `<div class="m${bad ? ' bad' : ''}"><small>${k}</small><b>${v}</b></div>`).join('');
  $$('#dFaults button').forEach(b => b.classList.toggle('on', b.dataset.f === l.fault));
  const c = S.ctrls[l.controller_serial] || {};
  const notes = [];
  if (l.fault_until) notes.push(`⏱ Авторемонт о ${new Date(l.fault_until * 1000).toLocaleTimeString('uk-UA')}`);
  if (e === 'phase_loss') notes.push(`🔌 Фаза L${l.phase} обірвана на ШУВО${c.phase_until ? ' до ' + new Date(c.phase_until * 1000).toLocaleTimeString('uk-UA') : ''}`);
  if (e === 'offline') notes.push('⛔ Контролер вимкнений — телеметрія не надсилається');
  $('#dTimer').textContent = notes.join(' · ');
  const br = $('#dBright');
  if (document.activeElement !== br) { br.value = l.target_brightness_pct; $('#dBrightV').textContent = l.target_brightness_pct + '%'; }
}
function updateSensorsBox() {
  const l = S.lums[S.sel]; const box = $('#dSens'); if (!l || !box) return;
  const list = sensorsOf(l.luminaire_id);
  if (!list.length) { box.innerHTML = '<span class="mut">Немає датчиків (меню ☰ → «Датчики всім світильникам»)</span>'; return; }
  const focused = document.activeElement && box.contains(document.activeElement);
  if (focused) return;
  box.innerHTML = list.map(s => s.sensor_type === 'motion'
    ? `<div class="sen"><span>🚶</span><span class="v${s.reading_value >= 1 ? ' on' : ''}">${s.reading_value >= 1 ? 'є рух' : 'немає руху'}</span>
        <span style="flex:1"></span>${s.is_active ? '' : '<small>вимкнено</small>'}
        <button class="btn sm" data-a="trig" data-sid="${s.sensor_id}">Спрацювати</button>
        <button class="btn sm" data-a="act" data-sid="${s.sensor_id}" title="Увімкнути/вимкнути датчик">${s.is_active ? '⏻' : '▶'}</button></div>`
    : `<div class="sen"><span>🔆</span><span class="v">${num(s.reading_value)} лк</span>${s.manual_override ? '<small>вручну</small>' : ''}
        <span style="flex:1"></span><input type="number" min="0" step="any" placeholder="лк">
        <button class="btn sm" data-a="set" data-sid="${s.sensor_id}">Задати</button>
        <button class="btn sm" data-a="auto" data-sid="${s.sensor_id}" title="Знову за часом доби">Авто</button></div>`).join('');
}
function drawSparks() {
  const h = S.hist[S.sel] || [];
  $$('#drawer canvas').forEach(cv => {
    const k = +cv.dataset.k, col = cv.dataset.c;
    const w = cv.clientWidth, ht = cv.clientHeight; if (!w) return;
    const dpr = window.devicePixelRatio || 1;
    cv.width = w * dpr; cv.height = ht * dpr;
    const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, w, ht);
    const vals = h.map(r => r[k]).filter(v => v != null);
    const lab = {3: '#spP', 1: '#spV', 4: '#spT'}[k];
    $(lab).textContent = vals.length ? `${num(Math.min(...vals))} … ${num(Math.max(...vals))}` : 'немає даних';
    if (vals.length < 2) return;
    let lo = Math.min(...vals), hi = Math.max(...vals);
    if (cv.dataset.band) { const [a, b] = cv.dataset.band.split(',').map(Number); lo = Math.min(lo, a - 5); hi = Math.max(hi, b + 5); }
    if (hi - lo < 1) { hi += .5; lo -= .5; }
    const y = v => ht - 3 - (v - lo) / (hi - lo) * (ht - 6);
    if (cv.dataset.band) {
      const [a, b] = cv.dataset.band.split(',').map(Number);
      g.fillStyle = 'rgba(54,199,159,.08)'; g.fillRect(0, y(b), w, y(a) - y(b));
    }
    g.strokeStyle = col; g.lineWidth = 1.6; g.beginPath();
    vals.forEach((v, i) => { const x = i / (vals.length - 1) * (w - 2) + 1; i ? g.lineTo(x, y(v)) : g.moveTo(x, y(v)); });
    g.stroke();
    g.lineTo(w - 1, ht); g.lineTo(1, ht); g.closePath(); g.globalAlpha = .12; g.fillStyle = col; g.fill(); g.globalAlpha = 1;
  });
}

let pickCb = null;
function pickPoint(text, cb) {
  pickCb = cb; $('#pickText').textContent = text; $('#pickbar').hidden = false; document.body.classList.add('picking');
  $('#modalBack').classList.add('peek');
}
function endPick() { pickCb = null; $('#pickbar').hidden = true; document.body.classList.remove('picking'); $('#modalBack').classList.remove('peek'); }
$('#pickCancel').onclick = endPick;
map.on('click', e => { if (pickCb) { const cb = pickCb; endPick(); cb(e.latlng); } });

function modal(title, inner, onSubmit, submitText = 'Створити') {
  const back = $('#modalBack'), m = $('#modal');
  m.innerHTML = `<h3>${title}</h3><form novalidate>${inner}<div class="acts"><button type="button" class="btn" data-x>Скасувати</button><button class="btn primary">${submitText}</button></div></form>`;
  back.hidden = false;
  const f = m.querySelector('form');
  const close = () => { back.hidden = true; m.innerHTML = ''; endPick(); };
  f.querySelector('[data-x]').onclick = close;
  back.onclick = e => { if (e.target === back) close(); };
  f.onsubmit = async e => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(f).entries());
    const btn = f.querySelector('.btn.primary'); btn.disabled = true;
    try { if (await onSubmit(data, f) !== false) close(); } catch {  } finally { btn.disabled = false; }
  };
  $$('[data-pick]', f).forEach(b => b.onclick = () => pickPoint('Клацніть на карті', p => {
    f.elements.latitude.value = p.lat.toFixed(6); f.elements.longitude.value = p.lng.toFixed(6);
  }));
  setTimeout(() => { const i = f.querySelector('input'); i && i.focus(); }, 30);
  return f;
}
const coordField = (lat, lon) => `<label class="full">Координати (lat, lon)<div class="coord">
  <input name="latitude" type="number" step="any" value="${lat.toFixed(6)}" required><input name="longitude" type="number" step="any" value="${lon.toFixed(6)}" required>
  <button type="button" class="btn" data-pick title="Вказати на карті">📍 На карті</button></div></label>`;

function genStreet() {
  const c = map.getCenter();
  modal('＋ Згенерувати вулицю', `
    <label class="full">Назва вулиці<input name="name" value="вул. Тестова" required></label>
    <label>Зона (район)<input name="zone" placeholder="як назва вулиці"></label>
    <label>Серійний № ШУВО<input name="serial_number" placeholder="автоматично"></label>
    <label>Світильників<input name="count" type="number" min="1" max="200" value="12"></label>
    <label>Крок між опорами, м<input name="spacing_m" type="number" min="10" max="500" value="35"></label>
    <label>Напрямок вулиці<select name="bearing_deg"><option value="0">↑ Пн</option><option value="45">↗ Пн-Сх</option><option value="90" selected>→ Сх</option>
      <option value="135">↘ Пд-Сх</option><option value="180">↓ Пд</option><option value="225">↙ Пд-Зх</option><option value="270">← Зх</option><option value="315">↖ Пн-Зх</option></select></label>
    <label>Потужність, Вт<input name="rated_power_w" type="number" min="1" value="100"></label>
    ${coordField(c.lat, c.lng)}
    <p class="help">Перша опора — у вказаній точці, далі вздовж напрямку (опори по обидва боки дороги). Кожен світильник отримує датчики руху й освітленості, ШУВО одразу реєструється на сервері.</p>`,
  async d => {
    const r = await api('POST', '/api/generate', {...d, count: +d.count, spacing_m: +d.spacing_m, bearing_deg: +d.bearing_deg,
      rated_power_w: +d.rated_power_w, latitude: +d.latitude, longitude: +d.longitude});
    toast(`Створено ${r.serial_number}: ${r.luminaires_created} світильників, ${r.sensors_created} датчиків`, 'ok');
    S.open.add(r.serial_number); saveOpen(); setTimeout(() => fitAll(r.serial_number), 300);
  });
}
function addCtrl() {
  const c = map.getCenter();
  modal('＋ Новий ШУВО', `
    <label>Серійний №<input name="serial_number" placeholder="SIM-001" required></label>
    <label>Зона<input name="zone" value="Зона"></label>
    <label class="full">Назва<input name="name" placeholder="Контролер …"></label>
    ${coordField(c.lat, c.lng)}
    <p class="help">Контролер з’явиться на сервері після додавання першого світильника (реєстрація вимагає хоча б один світильник).</p>`,
  async d => {
    const r = await api('POST', '/api/controllers', {...d, name: d.name || 'Контролер ' + d.serial_number, latitude: +d.latitude, longitude: +d.longitude});
    S.open.add(r.serial_number); saveOpen(); toast('ШУВО додано', 'ok');
  });
}
function editCtrl(c) {
  modal('✎ ' + esc(c.serial_number), `
    <label class="full">Назва<input name="name" value="${esc(c.name)}"></label>
    <label class="full">Зона<input name="zone" value="${esc(c.zone)}"></label>
    ${coordField(c.latitude, c.longitude)}`,
  async d => { await api('PATCH', `/api/controllers/${encodeURIComponent(c.serial_number)}`, {...d, latitude: +d.latitude, longitude: +d.longitude}); }, 'Зберегти');
}
function addLamp(c) {
  const lamps = lampsOf(c.serial_number);
  const last = lamps[lamps.length - 1];
  let lat = c.latitude, lon = c.longitude;
  if (last) {
    const prev = lamps[lamps.length - 2];
    const dl = prev ? last.latitude - prev.latitude : 0, dn = prev ? last.longitude - prev.longitude : 0.0004;
    lat = last.latitude + dl; lon = last.longitude + dn;
  }
  const pos = last ? Math.max(...lamps.map(l => l.position)) + 1 : 1;
  modal('＋ Світильник · ' + esc(c.serial_number), `
    <label>Позиція<input name="position" type="number" min="1" value="${pos}"></label>
    <label>Потужність, Вт<input name="rated_power_w" type="number" min="1" value="${last ? last.rated_power_w : 100}"></label>
    <label class="full">Назва<input name="name" value="${esc((c.name || '').replace(/^ШУВО\s+/, ''))}, опора ${pos}"></label>
    ${coordField(lat, lon)}`,
  async d => {
    const r = await api('POST', '/api/luminaires', {...d, controller_serial: c.serial_number, position: +d.position,
      rated_power_w: +d.rated_power_w, latitude: +d.latitude, longitude: +d.longitude});
    toast(`Світильник #${r.luminaire_id} додано (${r.sensors_created} датчики)`, 'ok');
  });
}
function osmCreate() {
  modal('🗺 Світильники вздовж доріг (OpenStreetMap)', `
    <label class="full">Район або місто<input name="district" placeholder="Печерськ, Київ" required></label>
    <label>Крок, м<input name="interval_m" type="number" min="20" max="500" value="60"></label>
    <p class="help">Потрібен доступ до nominatim.openstreetmap.org та Overpass API. Для кожної дороги створюється окремий ШУВО. Великий район = сотні світильників.</p>`,
  async d => {
    toast('Запит до OpenStreetMap…', 'info', 2500);
    const r = await api('POST', '/api/auto-create', {district: d.district, interval_m: +d.interval_m});
    if (!r.ok) { toast(r.error || 'Не вдалося', 'bad', 6000); return false; }
    toast(`«${r.district}»: ${r.controllers_created} ШУВО, ${r.luminaires_created} світильників`, 'ok', 6000);
    S.fitted = false;
  }, 'Створити');
}
$('#btnGen').onclick = genStreet;
$('#btnAddCtrl').onclick = addCtrl;
$('#btnOsm').onclick = osmCreate;

function fillScTargets() {
  const sel = $('#scSerial'), cur = sel.value;
  sel.innerHTML = '<option value="">🎲 Випадковий ШУВО</option>' + Object.values(S.ctrls).sort((a, b) => a.name.localeCompare(b.name, 'uk'))
    .map(c => `<option value="${esc(c.serial_number)}">${esc(c.name)} (${esc(c.serial_number)})</option>`).join('');
  sel.value = S.ctrls[cur] ? cur : '';
}
$('#scGrid').innerHTML = SCENARIOS.map(s => `<button class="sc" data-sc="${s.id}"><span class="ic">${s.ic}</span><b>${s.t}</b><small>${s.d}</small><span class="exp">→ ${s.exp}</span></button>`).join('')
  + `<button class="sc wide" data-sc="walk_stop"><span class="ic">✋</span><small><b>Зупинити пішоходів</b></small></button>`
  + `<button class="sc wide" data-sc="repair_all"><span class="ic">🔧</span><small><b>Усе відремонтувати</b><br>Скинути несправності, відновити фази й зв’язок (для вибраного ШУВО або всіх)</small></button>`;
$('#scGrid').onclick = async e => {
  const b = e.target.closest('[data-sc]'); if (!b) return;
  const dur = $('#scDur').value;
  const r = await api('POST', '/api/scenario', {name: b.dataset.sc, serial: $('#scSerial').value || null,
    duration_s: dur ? +dur : null, count: +$('#scCount').value || 3});
  toast(r.text, b.dataset.sc === 'repair_all' || b.dataset.sc === 'walk_stop' ? 'ok' : 'warn', 5000);
  const first = r.affected && r.affected[0];
  if (first && S.lums[first]) map.flyTo([S.lums[first].latitude, S.lums[first].longitude], Math.max(map.getZoom(), 16));
};

$('#logKinds').innerHTML = Object.entries(LOG_KINDS).map(([k, [ic, t]]) => `<button data-k="${k}" class="${S.logOff.has(k) ? '' : 'on'}" title="${t}">${ic} ${t}</button>`).join('');
$('#logKinds').onclick = e => {
  const b = e.target.closest('button'); if (!b) return;
  const k = b.dataset.k; S.logOff.has(k) ? S.logOff.delete(k) : S.logOff.add(k);
  b.classList.toggle('on', !S.logOff.has(k)); localStorage.setItem('sim.logOff', JSON.stringify([...S.logOff])); renderLog();
};
$('#logSearch').oninput = renderLog;
$('#btnLogClear').onclick = async () => { await api('DELETE', '/api/log'); S.log = []; renderLog(); };
$('#log').onclick = e => { const r = e.target.closest('[data-lid]'); if (r && S.lums[r.dataset.lid]) selectLamp(+r.dataset.lid, true); };
const logLine = i => `<div class="li ${i.level}"${i.lid ? ` data-lid="${i.lid}"` : ''}><time>${timeHM(i.ts)}</time><span>${(LOG_KINDS[i.kind] || ['•'])[0]}</span><span>${esc(i.text)}</span></div>`;
function logVisible(i) {
  const q = $('#logSearch').value.trim().toLowerCase();
  return !S.logOff.has(i.kind) && (!q || i.text.toLowerCase().includes(q));
}
function renderLog() {
  const box = $('#log');
  const items = S.log.filter(logVisible).slice(-400);
  box.innerHTML = items.length ? items.map(logLine).join('') : '<div class="mut" style="padding:10px">Порожньо</div>';
  if ($('#logFollow').checked) box.scrollTop = box.scrollHeight;
}
function applyLog(m) {
  if (m.reset) S.log = [];
  S.log.push(...m.items); if (S.log.length > 800) S.log.splice(0, S.log.length - 800);
  if (S.tab !== 'log') {
    S.unread += m.items.filter(i => i.kind === 'fault' || i.level === 'bad').length;
    const b = $('#logBadge'); b.hidden = !S.unread; b.textContent = S.unread;
  }
  if (S.tab === 'log') {
    const box = $('#log');
    if (m.reset) return renderLog();
    const add = m.items.filter(logVisible);
    if (!add.length) return;
    if (box.firstElementChild && box.firstElementChild.classList.contains('mut')) box.innerHTML = '';
    box.insertAdjacentHTML('beforeend', add.map(logLine).join(''));
    while (box.children.length > 400) box.firstElementChild.remove();
    if ($('#logFollow').checked) box.scrollTop = box.scrollHeight;
  }
}

function switchTab(t) {
  S.tab = t;
  $$('.tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  $$('.tab').forEach(s => s.hidden = s.id !== 'tab-' + t);
  if (t === 'log') { S.unread = 0; $('#logBadge').hidden = true; renderLog(); }
}
$('.tabs').onclick = e => { const b = e.target.closest('button'); if (b) switchTab(b.dataset.tab); };
$('#lightSeg').onclick = async e => { const b = e.target.closest('button'); if (b) applyStatus(await api('PATCH', '/api/sim', {light_mode: b.dataset.m})); };
$('#interval').onchange = async e => applyStatus(await api('PATCH', '/api/sim', {interval: +e.target.value}));
$('#btnPause').onclick = async () => applyStatus(await api('PATCH', '/api/sim', {paused: !S.status.paused}));
$('#btnTick').onclick = () => api('POST', '/api/sim/tick');
$('#btnMenu').onclick = e => { e.stopPropagation(); $('#menuPop').hidden = !$('#menuPop').hidden; };
document.addEventListener('click', e => { if (!e.target.closest('.menu')) $('#menuPop').hidden = true; });
$('#menuPop').onclick = async e => {
  const b = e.target.closest('button[data-act]'); if (!b) return;
  $('#menuPop').hidden = true;
  const a = b.dataset.act;
  if (a === 'save') { const r = await api('POST', '/api/save'); toast(`Збережено: ${r.controllers} ШУВО, ${r.saved} світильників → ${r.file}`, 'ok'); }
  else if (a === 'load') { if (!confirm('Замінити поточний стан збереженим у файлі?')) return; const r = await api('POST', '/api/load'); toast(`Завантажено: ${r.controllers} ШУВО, ${r.luminaires} світильників`, 'ok'); S.fitted = false; }
  else if (a === 'sensors') { const r = await api('POST', '/api/sensors/auto'); toast(r.created ? `Додано датчиків: ${r.created}` : 'Усі світильники вже мають датчики', 'ok'); }
  else if (a === 'registerAll') {
    let n = 0; for (const s of Object.keys(S.ctrls)) { try { await api('POST', `/api/controllers/${encodeURIComponent(s)}/register`); n++; } catch {  } }
    toast(`Реєстрацію надіслано: ${n}`, 'ok');
  } else if (a === 'reset') {
    if (!confirm('Видалити з симулятора всі ШУВО, світильники й датчики?\nФайл збереження не зміниться, доки не спрацює автозбереження.')) return;
    await api('POST', '/api/reset'); closeDrawer();
  }
};
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (pickCb) return endPick();
  if (!$('#modalBack').hidden) { $('#modalBack').hidden = true; return; }
  if (S.sel) closeDrawer();
});

function connect() {
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
  ws.onopen = () => { $('#pWs').className = 'pill ok'; };
  ws.onclose = () => { $('#pWs').className = 'pill bad'; $('#pMqtt').className = 'pill'; setTimeout(connect, 1500); };
  ws.onerror = () => ws.close();
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.type === 'init') applyInit(m);
    else if (m.type === 'telemetry') applyTelemetry(m);
    else if (m.type === 'luminaires') { const s = new Set(); m.luminaires.forEach(l => s.add(mergeLum(l) || l.controller_serial)); s.forEach(updateCtrlHead); }
    else if (m.type === 'sensors') applySensors(m);
    else if (m.type === 'status') applyStatus(m);
    else if (m.type === 'log') applyLog(m);
  };
}
renderLegend();
connect();
})();
