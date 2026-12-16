let setupInfo=null;

const STREET_SVG=`<svg class="street" viewBox="0 0 520 300" fill="none" aria-hidden="true">
  <defs><radialGradient id="lg" cx="50%" cy="0%" r="70%"><stop offset="0" stop-color="#ffd85a" stop-opacity=".55"/><stop offset="1" stop-color="#ffd85a" stop-opacity="0"/></radialGradient></defs>
  ${[60,180,300,420].map((x,i)=>`<g><path class="glow" d="M${x+40} 62 L${x-10} 300 L${x+130} 300 Z" fill="url(#lg)"/>
    <path d="M${x} 300 V60 q0-16 16-16 h30" stroke="#3a4660" stroke-width="5" stroke-linecap="round"/>
    <rect x="${x+38}" y="38" width="22" height="10" rx="4" fill="#4b5878"/><circle class="glow" cx="${x+49}" cy="52" r="6" fill="#ffd34d"/></g>`).join('')}
  <path d="M0 296 H520" stroke="#2b3550" stroke-width="6"/>
</svg>`;

function authLayout(inner){
  return `<div class="auth">
    <section class="auth-hero">
      <div class="brand"><div class="brand-dot">${icon('lamp')}</div><div>Вуличне освітлення<small>Інформаційна система інтелектуального керування</small></div></div>
      <div>
        <h1>Світло там, де воно потрібне — і тоді, коли потрібне.</h1>
        <p>Диспетчерська мережі вуличного освітлення: моніторинг світильників у реальному часі, адаптивне димування, діагностика аварій та облік економії енергії.</p>
        <div class="auth-feats" style="margin-top:28px">
          <div class="auth-feat">${icon('map')}<span>ГІС-карта зі станом кожного світильника та керуванням яскравістю</span></div>
          <div class="auth-feat">${icon('wave')}<span>Сценарії димування, «світлова хвиля» за датчиками руху</span></div>
          <div class="auth-feat">${icon('alert')}<span>Автоматичне виявлення аварій і наряди для інженерів</span></div>
          <div class="auth-feat">${icon('leaf')}<span>Звіти про економію електроенергії та скорочення CO₂</span></div>
        </div>
      </div>
      ${STREET_SVG}
    </section>
    <section class="auth-side"><div class="auth-card">${inner}</div></section>
  </div>
  <button type="button" class="btn ghost icon theme-toggle" onclick="toggleTheme()" title="Перемкнути тему">${icon(document.documentElement.dataset.theme==='dark'?'sun':'moon')}</button>`;
}

const needsBaseField=()=>!/^https?:$/.test(location.protocol);
function baseField(){
  if(!needsBaseField())return '';
  return `<label class="field"><span class="field-label">Адреса сервера API</span><input name="base" value="${esc(LS.getItem('base')||'http://localhost:8000')}" required></label>`;
}
function applyBaseFrom(form){
  if(form.base){base=form.base.value.trim().replace(/\/+$/,'');LS.setItem('base',base)}
}

async function loadSetupInfo(){
  try{setupInfo=await api('/auth/setup-status')}catch{setupInfo=null}
  return setupInfo;
}

async function showAuth(view='login',arg=''){
  stopAuto();
  closeModal();
  $('#app').hidden=true;
  const host=$('#auth');host.hidden=false;
  document.title='Вхід — Вуличне освітлення';
  if(view==='login'&&!needsBaseField()){
    if(!setupInfo)await loadSetupInfo();
    if(setupInfo?.needs_first_admin)view='setup';
  }
  const views={login:viewLogin,setup:viewSetup,forgot:viewForgot,reset:viewReset,activate:viewActivate,resend:viewResend};
  await (views[view]||viewLogin)(host,arg);
}

function mount(host,html,onMount){
  host.innerHTML=authLayout(html);
  bindPasswordFields(host);
  if(onMount)onMount(host);
  const f=host.querySelector('input:not([type=hidden]):not([type=checkbox])');
  if(f&&window.innerWidth>640)setTimeout(()=>f.focus(),30);
}

function formError(host,msg,kind='bad',extra=''){
  const box=host.querySelector('.form-msg');
  if(!box)return toast(msg);
  if(!msg){box.innerHTML='';return}
  box.innerHTML=`<div class="callout ${kind}">${icon(kind==='ok'?'check':kind==='warn'?'info':'alert')}<div>${esc(msg)}${extra}</div></div>`;
}

function viewLogin(host){
  const remembered=LS.getItem('lastLogin')||'';
  mount(host,`
    <h2>Вхід до системи</h2>
    <p class="lead">Увійдіть, щоб керувати мережею освітлення</p>
    <form id="loginForm" novalidate>
      <div class="form-msg"></div>
      ${baseField()}
      <label class="field"><span class="field-label">Логін або email</span><input name="login" autocomplete="username" required value="${esc(remembered)}"></label>
      ${passwordField({name:'password',label:'Пароль',autocomplete:'current-password'})}
      <div class="auth-row">
        <label class="check"><input type="checkbox" name="remember" ${prefs.get('remember',true)?'checked':''}> Запам’ятати мене</label>
        <a class="link-btn" href="#/forgot">Забули пароль?</a>
      </div>
      <button class="btn primary lg block" type="submit">Увійти</button>
    </form>
    <div class="auth-foot">Обліковий запис не активовано? <a class="link-btn" href="#/resend">Надіслати лист ще раз</a></div>
  `,h=>{
    if(remembered)setTimeout(()=>h.querySelector('[name=password]').focus(),40);
    const f=h.querySelector('#loginForm');
    f.onsubmit=async e=>{
      e.preventDefault();
      const btn=f.querySelector('[type=submit]');
      const login=f.login.value.trim(),password=f.password.value;
      if(!login||!password)return formError(h,'Введіть логін і пароль');
      applyBaseFrom(f);
      await busy(btn,async()=>{
        try{
          const t=await api('/auth/login',{method:'POST',body:{login,password}});
          prefs.set('remember',f.remember.checked);
          LS.setItem('lastLogin',f.remember.checked?login:'');
          setTok(t,f.remember.checked);
          formError(h,'');
          await start();
        }catch(err){
          if(err.status===403){
            formError(h,err.message,'warn',`<div style="margin-top:8px"><button type="button" class="btn sm" id="resendNow">${icon('mail')}Надіслати лист активації</button></div>`);
            h.querySelector('#resendNow').onclick=ev=>busy(ev.currentTarget,async()=>{
              try{const r=await api('/auth/activation/resend',{method:'POST',body:{login_or_email:login}});formError(h,r.message,'ok')}
              catch(e2){formError(h,e2.message)}
            });
          }else{
            formError(h,err.message);
            f.password.select();
          }
        }
      });
    };
  });
}

function viewSetup(host){
  mount(host,`
    <div class="auth-icon">${icon('shield')}</div>
    <h2>Початкове налаштування</h2>
    <p class="lead">У системі ще немає користувачів. Створіть обліковий запис адміністратора.</p>
    <form id="setupForm" novalidate>
      <div class="form-msg"></div>
      <label class="field"><span class="field-label">Повне ім’я</span><input name="full_name" required minlength="2" autocomplete="name"></label>
      <label class="field"><span class="field-label">Логін</span><input name="login" required minlength="3" autocomplete="username"></label>
      <label class="field"><span class="field-label">Email <span class="mut">(для відновлення пароля)</span></span><input name="email" type="email" autocomplete="email"></label>
      ${passwordField({name:'password',label:'Пароль',strength:true})}
      ${passwordField({name:'password2',label:'Повторіть пароль'})}
      <button class="btn primary lg block" type="submit">Створити адміністратора</button>
    </form>
  `,h=>{
    const f=h.querySelector('#setupForm');
    f.onsubmit=async e=>{
      e.preventDefault();
      const body={full_name:f.full_name.value.trim(),login:f.login.value.trim(),email:f.email.value.trim()||null,password:f.password.value};
      if(body.full_name.length<2)return formError(h,'Вкажіть повне ім’я');
      if(body.login.length<3)return formError(h,'Логін має містити щонайменше 3 символи');
      if(passwordScore(body.password)<2)return formError(h,'Пароль занадто простий: щонайменше 8 символів, літери й цифри');
      if(body.password!==f.password2.value)return formError(h,'Паролі не збігаються');
      await busy(f.querySelector('[type=submit]'),async()=>{
        try{
          await api('/auth/register',{method:'POST',body});
          const t=await api('/auth/login',{method:'POST',body:{login:body.login,password:body.password}});
          setupInfo=null;setTok(t,true);
          toast('Адміністратора створено. Ласкаво просимо!','ok');
          await start();
        }catch(err){formError(h,err.message)}
      });
    };
  });
}

function viewForgot(host){
  mount(host,`
    <div class="auth-icon">${icon('key')}</div>
    <h2>Відновлення пароля</h2>
    <p class="lead">Вкажіть логін або email — ми надішлемо посилання для встановлення нового пароля.</p>
    <form id="forgotForm" novalidate>
      <div class="form-msg"></div>
      ${baseField()}
      <label class="field"><span class="field-label">Логін або email</span><input name="who" required autocomplete="username" value="${esc(LS.getItem('lastLogin')||'')}"></label>
      <button class="btn primary lg block" type="submit">${icon('send')}Надіслати посилання</button>
    </form>
    <div class="auth-foot"><a class="link-btn" href="#/login">${icon('chevronLeft')} Повернутися до входу</a></div>
  `,h=>{
    if(setupInfo&&!setupInfo.email_enabled)formError(h,'Надсилання пошти на сервері не налаштовано. Якщо лист не надійде — зверніться до адміністратора, він може скинути пароль вручну.','warn');
    const f=h.querySelector('#forgotForm');
    f.onsubmit=async e=>{
      e.preventDefault();
      const who=f.who.value.trim();
      if(who.length<3)return formError(h,'Введіть логін або email');
      applyBaseFrom(f);
      await busy(f.querySelector('[type=submit]'),async()=>{
        try{
          const r=await api('/auth/password/forgot',{method:'POST',body:{login_or_email:who}});
          sentScreen(h,'Перевірте пошту',r.message,'Посилання дійсне обмежений час. Не отримали лист — перевірте «Спам» або спробуйте ще раз за хвилину.');
        }catch(err){formError(h,err.message)}
      });
    };
  });
}

function sentScreen(host,title,msg,note=''){
  host.querySelector('.auth-card').innerHTML=`
    <div class="auth-icon ok">${icon('mail')}</div>
    <h2>${esc(title)}</h2>
    <p class="lead">${esc(msg)}</p>
    ${note?`<div class="callout">${icon('info')}<div>${esc(note)}</div></div>`:''}
    <div class="auth-foot"><a class="btn block" href="#/login">${icon('chevronLeft')}Повернутися до входу</a></div>`;
}

function doneScreen(host,title,msg,kind='ok'){
  host.querySelector('.auth-card').innerHTML=`
    <div class="auth-icon ${kind}">${icon(kind==='ok'?'check':'alert')}</div>
    <h2>${esc(title)}</h2>
    <p class="lead">${esc(msg)}</p>
    <a class="btn primary lg block" href="#/login">Перейти до входу</a>`;
}

function invalidLinkScreen(host,msg,retryHash,retryLabel){
  mount(host,`
    <div class="auth-icon bad">${icon('alert')}</div>
    <h2>Посилання недійсне</h2>
    <p class="lead">${esc(msg)}</p>
    <div class="stack" style="gap:10px">
      <a class="btn primary lg block" href="${retryHash}">${esc(retryLabel)}</a>
      <a class="btn block" href="#/login">До сторінки входу</a>
    </div>`);
}

async function viewReset(host,token){
  mount(host,`<div class="stack"><span class="skel" style="height:52px;width:52px;border-radius:14px"></span><span class="skel" style="height:24px;width:60%"></span><span class="skel" style="width:90%"></span></div>`);
  let info;
  try{info=await api('/auth/password/reset/'+encodeURIComponent(token))}
  catch(err){return invalidLinkScreen(host,err.message,'#/forgot','Надіслати нове посилання')}
  mount(host,`
    <div class="auth-icon">${icon('lock')}</div>
    <h2>Новий пароль</h2>
    <p class="lead">Обліковий запис <b>${esc(info.login)}</b> · ${esc(info.full_name)}</p>
    <form id="resetForm" novalidate>
      <div class="form-msg"></div>
      ${passwordField({name:'password',label:'Новий пароль',strength:true})}
      ${passwordField({name:'password2',label:'Повторіть пароль'})}
      <div class="field-hint">${icon('clock')} Посилання дійсне до ${esc(fmtDateTime(info.expires_at))}</div>
      <button class="btn primary lg block" type="submit">Зберегти пароль</button>
    </form>`,h=>{
    const f=h.querySelector('#resetForm');
    f.onsubmit=async e=>{
      e.preventDefault();
      const pw=f.password.value;
      if(passwordScore(pw)<2)return formError(h,'Пароль занадто простий: щонайменше 8 символів, літери й цифри');
      if(pw!==f.password2.value)return formError(h,'Паролі не збігаються');
      await busy(f.querySelector('[type=submit]'),async()=>{
        try{
          const r=await api('/auth/password/reset',{method:'POST',body:{token,new_password:pw}});
          clearTok();LS.setItem('lastLogin',info.login);
          doneScreen(h,'Пароль змінено',r.message+' Усі попередні сеанси завершено.');
        }catch(err){formError(h,err.message)}
      });
    };
  });
}

async function viewActivate(host,token){
  mount(host,`<div class="stack"><span class="skel" style="height:52px;width:52px;border-radius:14px"></span><span class="skel" style="height:24px;width:60%"></span><span class="skel" style="width:90%"></span></div>`);
  let info;
  try{info=await api('/auth/activation/'+encodeURIComponent(token))}
  catch(err){return invalidLinkScreen(host,err.message,'#/resend','Надіслати лист ще раз')}
  mount(host,`
    <div class="auth-icon ok">${icon('user')}</div>
    <h2>Активація облікового запису</h2>
    <p class="lead">Вітаємо, <b>${esc(info.full_name)}</b>! Ваш логін: <b>${esc(info.login)}</b>.
    ${info.needs_password?'Придумайте пароль, щоб завершити реєстрацію.':'Підтвердьте активацію, щоб увійти в систему.'}</p>
    <form id="actForm" novalidate>
      <div class="form-msg"></div>
      ${info.needs_password?passwordField({name:'password',label:'Пароль',strength:true})+passwordField({name:'password2',label:'Повторіть пароль'}):''}
      <button class="btn primary lg block" type="submit">${icon('check')}Активувати</button>
    </form>`,h=>{
    const f=h.querySelector('#actForm');
    f.onsubmit=async e=>{
      e.preventDefault();
      const body={token};
      if(info.needs_password){
        if(passwordScore(f.password.value)<2)return formError(h,'Пароль занадто простий: щонайменше 8 символів, літери й цифри');
        if(f.password.value!==f.password2.value)return formError(h,'Паролі не збігаються');
        body.password=f.password.value;
      }
      await busy(f.querySelector('[type=submit]'),async()=>{
        try{
          const r=await api('/auth/activate',{method:'POST',body});
          LS.setItem('lastLogin',info.login);
          doneScreen(h,'Готово!',r.message);
        }catch(err){formError(h,err.message)}
      });
    };
  });
}

function viewResend(host){
  mount(host,`
    <div class="auth-icon">${icon('mail')}</div>
    <h2>Лист активації</h2>
    <p class="lead">Вкажіть логін або email — надішлемо нове посилання для активації облікового запису.</p>
    <form id="resForm" novalidate>
      <div class="form-msg"></div>
      ${baseField()}
      <label class="field"><span class="field-label">Логін або email</span><input name="who" required value="${esc(LS.getItem('lastLogin')||'')}"></label>
      <button class="btn primary lg block" type="submit">${icon('send')}Надіслати</button>
    </form>
    <div class="auth-foot"><a class="link-btn" href="#/login">${icon('chevronLeft')} Повернутися до входу</a></div>
  `,h=>{
    const f=h.querySelector('#resForm');
    f.onsubmit=async e=>{
      e.preventDefault();
      const who=f.who.value.trim();
      if(who.length<3)return formError(h,'Введіть логін або email');
      applyBaseFrom(f);
      await busy(f.querySelector('[type=submit]'),async()=>{
        try{
          const r=await api('/auth/activation/resend',{method:'POST',body:{login_or_email:who}});
          sentScreen(h,'Перевірте пошту',r.message);
        }catch(err){formError(h,err.message)}
      });
    };
  });
}

async function logout(){
  clearTok();me=null;
  stopAuto();
  if(location.hash!=='#/login')location.hash='#/login';else showAuth('login');
}
let expiredShown=false;
function sessionExpired(){
  if(!me&&!tok)return;
  clearTok();me=null;
  if(!expiredShown){expiredShown=true;toast('Сесія завершилась — увійдіть знову','info');setTimeout(()=>expiredShown=false,3000)}
  const h=location.hash;
  if(h&&!h.startsWith('#/'))SS.setItem('afterLogin',h);
  location.hash='#/login';
}
