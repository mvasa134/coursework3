
const EV={
  incident_new:['alert','bad','Нова аварія'],
  wo_assigned:['wrench','info','Призначено наряд'],
  wo_incident_added:['plus','warn','Аварію додано до наряду'],
  closure_confirmed:['check','ok','Закриття підтверджено'],
  closure_rejected:['history','warn','Запит на закриття відхилено'],
  closure_expired:['clock','warn','Закриття не підтверджено'],
  incident_auto_resolved:['check','ok','Усунено автоматично'],
  link_lost:['radar','bad','ШУВО без зв’язку'],
  link_restored:['radar','ok','Зв’язок відновлено'],
  test:['bell','info','Тестове']
};
const evMeta=k=>EV[k]||['bell','mute','Сповіщення'];

const pushSupported=()=>'serviceWorker' in navigator&&'PushManager' in window&&'Notification' in window;
const swAllowed=()=>/^https?:$/.test(location.protocol)&&(!base||base===location.origin);
let swReg=null;
async function swReady(){
  if(!pushSupported()||!swAllowed())return null;
  if(!swReg)swReg=await navigator.serviceWorker.register('/sw.js',{scope:'/'});
  return navigator.serviceWorker.ready;
}
function b64ToBytes(s){
  const pad='='.repeat((4-s.length%4)%4);
  const raw=atob((s+pad).replace(/-/g,'+').replace(/_/g,'/'));
  return Uint8Array.from(raw,c=>c.charCodeAt(0));
}
function sameKey(a,b){if(!a||!b)return false;a=new Uint8Array(a);if(a.length!==b.length)return false;return a.every((x,i)=>x===b[i])}
function pushBlocker(caps){
  if(!pushSupported())return 'Цей браузер не підтримує push-сповіщення.';
  if(!swAllowed()||!window.isSecureContext)return 'Потрібне HTTPS-з’єднання (або http://localhost). Відкрийте систему за захищеною адресою.';
  if(!caps.webpush.configured)return 'Web Push не налаштовано на сервері: адміністратору треба згенерувати VAPID-ключі (python scripts/gen_vapid.py --write).';
  if(Notification.permission==='denied')return 'Сповіщення для цього сайту заблоковано в налаштуваннях браузера. Дозвольте їх (значок замка в адресному рядку) й оновіть сторінку.';
  return null;
}
async function enablePush(caps){
  const why=pushBlocker(caps);if(why)throw new Error(why);
  const perm=await Notification.requestPermission();
  if(perm!=='granted')throw new Error('Ви не дозволили сповіщення. Натисніть «Дозволити» у запиті браузера.');
  const reg=await swReady();
  const key=b64ToBytes(caps.webpush.public_key);
  let sub=await reg.pushManager.getSubscription();
  if(sub&&!sameKey(sub.options&&sub.options.applicationServerKey,key)){await sub.unsubscribe();sub=null}
  sub=sub||await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
  await api('/notifications/my-channels/webpush',{method:'PUT',body:sub.toJSON()});
}
async function disablePushLocal(){
  try{const reg=await swReady();const sub=reg&&await reg.pushManager.getSubscription();if(sub)await sub.unsubscribe()}catch(e){}
}
if('serviceWorker' in navigator){
  navigator.serviceWorker.addEventListener('message',e=>{
    const d=e.data||{};
    if(d.type==='navigate'&&d.hash){if(location.hash===d.hash)route();else location.hash=d.hash}
    if(d.type==='push'&&document.visibilityState==='visible'){
      const p=d.payload||{};const [,tone]=evMeta(p.kind);
      toast(p.title||'Нове сповіщення',tone==='bad'?'bad':tone==='ok'?'ok':'info');
      try{updateNavBadges()}catch(_){}
    }
  });
  if(swAllowed())window.addEventListener('load',()=>{if(Notification.permission==='granted')swReady().catch(()=>{})});
}

const CH_META={
  telegram:{name:'Telegram',ic:'send',cls:'tg',desc:'Миттєві повідомлення в месенджер із кнопкою переходу до аварії'},
  email:{name:'Email',ic:'mail',cls:'em',desc:'Лист із деталями аварії — зручно для журналу та звітності'},
  webpush:{name:'Браузер',ic:'bell',cls:'wp',desc:'Системні сповіщення на цьому комп’ютері, навіть коли вкладку згорнуто'}
};
function subscriptionsText(){
  const r=roleName();
  const rows=[];
  if(isDispatcher())rows.push(['alert','Нові аварії та втрата зв’язку з ШУВО'],['check','Автоматичне усунення аварій мережі']);
  if(r==='Інженер')rows.push(['wrench','Наряди, призначені вам']);
  rows.push(['activity','Результат перевірки закриття телеметрією (для ваших запитів і нарядів)']);
  return `<div class="notif-legend">${rows.map(([i,t])=>`<div>${icon(i)}<span>${esc(t)}</span></div>`).join('')}</div>`;
}
function chTile(kind,c){
  const m=CH_META[kind];
  const serverOff=kind==='telegram'?!c.configured:kind==='email'?!c.configured:!c.configured;
  let status,actions='';
  if(c.connected){
    const addr=kind==='telegram'?`chat ${c.address}`:kind==='webpush'?`браузер · ${c.address||''}`:c.address;
    status=`<span class="badge ok">Підключено</span><small title="${esc(addr||'')}">${esc(addr||'')}</small>`;
    actions=`<button class="btn sm" data-nt="test" data-k="${kind}" data-ch="${c.channel_id}">${icon('send')}Надіслати тест</button>
      ${kind==='email'?`<button class="btn sm ghost" data-nt="email" title="Змінити адресу">${icon('edit')}Змінити</button>`:''}
      ${kind==='telegram'?`<button class="btn sm ghost" data-nt="tg" title="Прив’язати інший чат">${icon('refresh')}Інший чат</button>`:''}
      ${kind==='webpush'?`<button class="btn sm ghost" data-nt="wp" title="Отримувати в цьому браузері">${icon('refresh')}Цей браузер</button>`:''}
      <button class="btn sm ghost icon danger-ghost" data-nt="off" data-k="${kind}" data-ch="${c.channel_id}" title="Вимкнути">${icon('x')}</button>`;
  }else if(!c.channel_id||!c.enabled){
    status=`<span class="badge mute">Вимкнено адміністратором</span>`;
  }else if(serverOff){
    const hint={telegram:'Бот не налаштовано на сервері (TELEGRAM_BOT_TOKEN)',email:'Пошту не налаштовано на сервері (SMTP)',webpush:'Не задано VAPID-ключі на сервері'}[kind];
    status=`<span class="badge warn">Недоступно</span><small>${esc(hint)}</small>`;
    if(kind==='telegram')actions=`<button class="btn sm ghost" data-nt="tgmanual">${icon('edit')}Вказати chat_id вручну</button>`;
  }else{
    status=`<span class="badge mute">Не підключено</span>`;
    const blk=kind==='webpush'?pushBlocker(window.__caps):null;
    if(blk)status+=`<small>${esc(blk)}</small>`;
    actions={
      telegram:`<button class="btn sm primary" data-nt="tg">${icon('send')}Підключити Telegram</button><button class="btn sm ghost" data-nt="tgmanual">chat_id вручну</button>`,
      email:`<button class="btn sm primary" data-nt="email">${icon('mail')}${c.profile_email?'Увімкнути на '+esc(c.profile_email):'Вказати адресу'}</button>`,
      webpush:blk?'':`<button class="btn sm primary" data-nt="wp">${icon('bell')}Увімкнути в цьому браузері</button>`
    }[kind];
  }
  return `<div class="ch-tile ${c.connected?'on':''}">
    <div class="ch-ic ${m.cls}">${icon(m.ic)}</div>
    <div class="ch-body"><div class="ch-head"><b>${m.name}</b>${status}</div><p>${esc(m.desc)}</p>
      ${actions?`<div class="ch-acts">${actions}</div>`:''}</div></div>`;
}

async function renderNotifCard(host){
  host.innerHTML=`<div class="card-head"><h3>${icon('bell')}Сповіщення</h3></div><span class="skel" style="height:260px"></span>`;
  let caps;
  try{caps=await api('/notifications/capabilities')}
  catch(e){host.innerHTML=emptyState('alert','Не вдалося завантажити канали',e.message);return}
  window.__caps=caps;
  const connected=['telegram','email','webpush'].filter(k=>caps[k]&&caps[k].connected).length;
  host.innerHTML=`
    <div class="card-head"><h3>${icon('bell')}Сповіщення</h3><span class="badge ${connected?'ok':'warn'} plain">${connected?`${connected} з 3 каналів`:'жодного каналу'}</span></div>
    ${connected?'':`<div class="callout warn" style="margin-bottom:14px">${icon('alert')}<div>Ви не отримаєте повідомлень про аварії, доки не підключите хоча б один канал.</div></div>`}
    <div class="ch-list">${['telegram','webpush','email'].map(k=>chTile(k,caps[k])).join('')}</div>
    <div class="small mut" style="margin:16px 0 8px;font-weight:600;text-transform:uppercase;letter-spacing:.03em">Що надходить</div>
    ${subscriptionsText()}
    ${isAdmin()?`<details class="sys-ch"><summary>${icon('sliders')}Довідник каналів (адміністратор)</summary>
      <form id="sysChForm" class="toolbar" style="margin:10px 0 0"><input name="channel_name" placeholder="Назва нового каналу" required style="flex:1"><button class="btn" type="submit">${icon('plus')}Створити</button></form></details>`:''}`;
  host.querySelectorAll('[data-nt]').forEach(b=>b.onclick=()=>notifAction(b,caps,host));
  const sf=host.querySelector('#sysChForm');
  if(sf)sf.onsubmit=e=>{e.preventDefault();busy(sf.querySelector('[type=submit]'),async()=>{
    try{await api('/notifications/channels',{method:'POST',q:{channel_name:sf.channel_name.value.trim()}});toast('Канал створено','ok');renderNotifCard(host)}catch(err){toast(err.message)}
  })};
}

async function notifAction(btn,caps,host){
  const a=btn.dataset.nt,refresh=()=>renderNotifCard(host);
  try{
    if(a==='test')return busy(btn,async()=>{
      const r=await api('/notifications/test',{method:'POST',body:{channel_id:+btn.dataset.ch}});
      if(r.ok)toast(`Тест надіслано в ${CH_META[btn.dataset.k].name} — перевірте`,'ok');
      else toast(`Не доставлено: ${r.error||'невідома помилка'}`);
    });
    if(a==='off'){
      if(!await confirmDialog({title:`Вимкнути ${CH_META[btn.dataset.k].name}?`,message:'Ви перестанете отримувати сповіщення через цей канал.',confirmText:'Вимкнути',danger:true}))return;
      if(btn.dataset.k==='webpush')await disablePushLocal();
      await api(`/notifications/my-channels/${btn.dataset.ch}`,{method:'DELETE'});
      toast('Канал вимкнено','ok');return refresh();
    }
    if(a==='wp')return busy(btn,async()=>{await enablePush(caps);toast('Сповіщення в браузері увімкнено','ok');refresh()});
    if(a==='email')return openEmailChannel(caps,refresh);
    if(a==='tg')return openTelegramConnect(refresh);
    if(a==='tgmanual')return openTelegramManual(caps,refresh);
  }catch(e){toast(e.message||String(e))}
}

function openEmailChannel(caps,refresh){
  const cur=caps.email.address||caps.email.profile_email||'';
  openModal('Сповіщення на email',`
    <form id="emForm" class="form-grid">
      <label class="field full"><span class="field-label">Адреса</span><input name="address" type="email" required value="${esc(cur)}" placeholder="name@example.com" autocomplete="email"></label>
      <div class="full small mut">Листи надходять від «${esc('Вуличне освітлення')}». Якщо їх немає у «Вхідних», перевірте «Спам».</div>
      ${formActions('Зберегти')}
    </form>`,box=>{
    const f=box.querySelector('#emForm');f.address.focus();
    f.onsubmit=e=>{e.preventDefault();busy(f.querySelector('[type=submit]'),async()=>{
      try{await api('/notifications/my-channels/email',{method:'PUT',body:{address:f.address.value.trim()}});toast('Email для сповіщень збережено','ok');closeModal();refresh()}
      catch(err){toast(err.message)}
    })};
  },{size:'sm'});
}

function openTelegramManual(caps,refresh){
  openModal('Telegram: chat_id вручну',`
    <form id="tgmForm" class="form-grid">
      <div class="full callout">${icon('info')}<div>Напишіть боту${caps.telegram.bot_username?` <b>@${esc(caps.telegram.bot_username)}</b>`:''} команду <code>/id</code> — він відповість вашим chat_id. Для групового чату додайте бота в групу.</div></div>
      <label class="field full"><span class="field-label">chat_id</span><input name="address" required pattern="-?[0-9]{3,20}" inputmode="numeric" placeholder="123456789" value="${esc(caps.telegram.connected?caps.telegram.address:'')}"></label>
      ${formActions('Зберегти')}
    </form>`,box=>{
    const f=box.querySelector('#tgmForm');
    f.onsubmit=e=>{e.preventDefault();busy(f.querySelector('[type=submit]'),async()=>{
      try{
        if(caps.telegram.connected)await api(`/notifications/my-channels/${caps.telegram.channel_id}`,{method:'DELETE'});
        await api('/notifications/my-channels',{method:'POST',body:{channel_id:caps.telegram.channel_id,address:f.address.value.trim()}});
        toast('Telegram підключено','ok');closeModal();refresh();
      }catch(err){toast(err.message)}
    })};
  },{size:'sm'});
}

async function openTelegramConnect(refresh){
  const link=await api('/notifications/telegram/link',{method:'POST'});
  const before=(window.__caps&&window.__caps.telegram.address)||null;
  let alive=true,timer=null;
  openModal('Підключення Telegram',`
    <div class="tg-connect">
      ${link.qr_svg?`<div class="tg-qr" aria-label="QR-код для підключення">${link.qr_svg}</div>`:''}
      <div class="tg-steps">
        <ol>
          <li>Відкрийте бота <b>@${esc(link.bot_username)}</b>${link.qr_svg?' — кнопкою або скануйте QR-код телефоном':''}.</li>
          <li>Натисніть <b>«Start» / «Почати»</b>.</li>
          <li>Готово — бот підтвердить підключення.</li>
        </ol>
        <a class="btn primary tg-btn" href="${esc(link.url)}" target="_blank" rel="noopener">${icon('send')}Відкрити Telegram</a>
        <div class="tg-wait" id="tgWait"><span class="spin"></span>Очікуємо підтвердження від бота…</div>
        <div class="small mut">Посилання одноразове й діє ${Math.round(link.expires_in/60)} хв.</div>
        ${link.polling===false?'<div class="callout warn">'+icon('alert')+'<div>На сервері вимкнено прийом команд бота (TELEGRAM_POLLING=false) — підключення не завершиться автоматично. Скористайтесь «chat_id вручну».</div></div>':''}
      </div>
    </div>`,null,{size:'md',onClose:()=>{alive=false;clearTimeout(timer)}});
  const started=Date.now();
  const poll=async()=>{
    if(!alive)return;
    try{
      const c=await api('/notifications/capabilities');
      if(c.telegram.connected&&c.telegram.address!==before){
        alive=false;window.__caps=c;
        const w=$('#tgWait');
        if(w){w.classList.add('ok');w.innerHTML=`${icon('check')}Telegram підключено! Перевірте повідомлення від бота.`}
        toast('Telegram підключено','ok');refresh();setTimeout(()=>{if($('#tgWait.ok'))closeModal()},2200);return;
      }
    }catch(e){}
    if(Date.now()-started<link.expires_in*1000)timer=setTimeout(poll,2500);
    else{const w=$('#tgWait');if(w)w.innerHTML='Час очікування минув. Спробуйте ще раз.'}
  };
  timer=setTimeout(poll,2500);
}

function notifCell(r){
  const [ic,tone,lab]=evMeta(r.event_type);
  const title=(r.title||lab).replace(/^[^\p{L}\p{N}#]+\s+/u,'');
  const lines=String(r.message||'').split('\n').filter(Boolean);
  const body=lines.slice(0,3).map(x=>`<div>${esc(x)}</div>`).join('')+(lines.length>3?`<div class="mut">… ще ${lines.length-3}</div>`:'');
  return `<div class="notif-cell"><div class="ev-ic ${tone}">${icon(ic)}</div><div style="min-width:0">
    <b>${esc(title)}</b><div class="notif-body">${body}</div>
    ${r.error?`<div class="notif-err">${icon('alert')}${esc(r.error)}</div>`:''}</div></div>`;
}
function channelChip(name){
  const k=/telegram/i.test(name||'')?'telegram':/push/i.test(name||'')?'webpush':/mail/i.test(name||'')?'email':null;
  const m=k?CH_META[k]:null;
  return m?`<span class="chip ch-chip ${m.cls}">${icon(m.ic)}${m.name}</span>`:`<span class="chip">${esc(name||'—')}</span>`;
}

async function openIncidentCard(id){
  let r;
  try{r=await api(`/incidents/${id}`)}catch(e){return toast(e.message)}
  const sev=badge('severity',r.severity);
  const rows=[
    ['Тип',esc(tr('incident_type',r.incident_type))],
    ['Критичність',sev],
    ['Виміряне значення',r.measured_value==null?'—':esc(num(r.measured_value))],
    ['Виявлено',esc(fmtDateTime(r.detected_at))],
    r.resolved_at?['Закрито',esc(fmtDateTime(r.resolved_at))]:null,
    ['Наряд',woBadge(r)]
  ].filter(Boolean);
  const notes=[
    r.closure_note?['wrench','Виконані роботи',r.closure_note,'']:null,
    r.verification_note?['activity','Перевірка телеметрією',r.verification_note,r.status==='resolved'?'':' warn']:null
  ].filter(Boolean);
  const acts=[];
  if(isDispatcher()&&['open','in_progress'].includes(r.status))acts.push(`<button class="btn primary" data-ic="req">${icon('check')}Запит на закриття</button>`);
  if(isDispatcher()&&r.status==='verifying')acts.push(`<button class="btn" data-ic="back">${icon('history')}Повернути в роботу</button>`);
  if(isAdmin()&&r.status!=='resolved')acts.push(`<button class="btn danger-ghost" data-ic="force">${icon('lock')}Закрити примусово</button>`);
  const lm=(CTX.luminaires||{})[r.luminaire_id]||{};
  if(r.status!=='resolved'&&lm.latitude!=null)acts.push(`<a class="btn" href="${esc(mapsRouteUrl([{lat:+lm.latitude,lng:+lm.longitude}]))}" target="_blank" rel="noopener">${icon('nav')}Маршрут</a>`);
  acts.push(`<button class="btn" data-ic="map">${icon('map')}На карті</button>`);
  openModal(`Аварія #${r.incident_id}`,`
    <div class="stack" style="gap:14px">
      <div style="display:flex;justify-content:space-between;gap:12px;align-items:flex-start;flex-wrap:wrap">${renderLuminaireRef(r.luminaire_id,r)}<div>${incStatusCell(r)}</div></div>
      <div class="kv">${rows.map(([k,v])=>`<div><span>${esc(k)}</span><b>${v}</b></div>`).join('')}</div>
      ${notes.map(([ic,t,v,cls])=>`<div class="callout${cls}">${icon(ic)}<div><b>${esc(t)}</b><br>${esc(v)}</div></div>`).join('')}
      <div class="form-actions" style="margin:0">${acts.join('')}</div>
    </div>`,box=>{
    const reload=()=>{if(typeof currentRefresh==='function')currentRefresh();updateNavBadges()};
    box.querySelectorAll('[data-ic]').forEach(b=>b.onclick=()=>{
      const a=b.dataset.ic;
      if(a==='req')openClosureModal('request',r.incident_id,r,reload);
      else if(a==='back')openClosureModal('back',r.incident_id,r,reload);
      else if(a==='force')openClosureModal('force',r.incident_id,r,reload);
      else if(a==='map'){closeModal();goMapLuminaire(r.luminaire_id)}
    });
  });
}
