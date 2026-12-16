const avatarTone=id=>'c'+((Number(id)||0)%5);
const avatar=(u,cls='')=>`<span class="avatar ${avatarTone(u.user_id)} ${cls}">${esc(initials(u.full_name))}</span>`;
const isLocked=u=>u.lockout_until&&parseUtc(u.lockout_until)>new Date();
function userStatus(u){
  if(!u.is_active)return '<span class="badge mute">Вимкнений</span>';
  if(isLocked(u))return `<span class="badge bad" title="до ${esc(fmtDateTime(u.lockout_until))}">Заблоковано</span>`;
  if(!u.email_verified_at)return '<span class="badge warn">Очікує активації</span>';
  return '<span class="badge ok">Активний</span>';
}

async function profile(){
  const v=$('#view');
  v.innerHTML=`<div class="grid-2"><div class="card"><span class="skel" style="height:200px"></span></div><div class="card"><span class="skel" style="height:200px"></span></div></div>`;
  try{
    me=await api('/auth/me');
    v.innerHTML=`
      <div class="grid-2">
        <div class="stack">
          <div class="card">
            <div style="display:flex;gap:16px;align-items:center;margin-bottom:18px">${avatar(me,'lg')}
              <div><h3 style="font-size:19px">${esc(me.full_name)}</h3><div class="mut">${esc(me.login)} · ${esc(roleName()||'—')}</div></div></div>
            <dl class="dl">
              <dt>Email</dt><dd>${me.email?`${esc(me.email)} ${me.email_verified_at?'<span class="badge ok plain">підтверджено</span>':'<span class="badge warn plain">не підтверджено</span>'}`:'<span class="mut">не вказано — відновлення пароля через пошту недоступне</span>'}</dd>
              <dt>Роль</dt><dd>${esc(roleName()||'—')}</dd>
              <dt>У системі з</dt><dd>${esc(fmtDate(me.created_at))}</dd>
            </dl>
          </div>
          <div class="card">
            <div class="card-head"><h3>${icon('key')}Зміна пароля</h3></div>
            <form id="pwForm" class="stack" style="gap:14px" novalidate>
              ${passwordField({name:'old_password',label:'Поточний пароль',autocomplete:'current-password'})}
              ${passwordField({name:'new_password',label:'Новий пароль',strength:true})}
              ${passwordField({name:'new_password2',label:'Повторіть новий пароль'})}
              <div class="callout">${icon('info')}<div>Після зміни пароля всі інші сеанси буде завершено. На email надійде сповіщення.</div></div>
              <div><button class="btn primary" type="submit">Змінити пароль</button></div>
            </form>
          </div>
        </div>
        <div class="card" id="notifCard"></div>
      </div>`;
    bindPasswordFields(v);

    const pf=$('#pwForm');
    pf.onsubmit=e=>{
      e.preventDefault();
      const o=pf.old_password.value,n=pf.new_password.value;
      if(!o)return toast('Введіть поточний пароль');
      if(passwordScore(n)<2)return toast('Новий пароль занадто простий: щонайменше 8 символів, літери й цифри');
      if(n!==pf.new_password2.value)return toast('Паролі не збігаються');
      busy(pf.querySelector('[type=submit]'),async()=>{
        try{
          const t=await api('/auth/change-password',{method:'POST',body:{old_password:o,new_password:n}});
          if(t&&t.access_token)setTok(t);
          toast('Пароль змінено','ok');pf.reset();
          pf.querySelectorAll('.pw-meter i').forEach(i=>i.style.width=0);
        }catch(err){toast(err.message)}
      });
    };
    renderNotifCard($('#notifCard'));
  }catch(e){v.innerHTML=`<div class="card">${emptyState('alert','Не вдалося завантажити профіль',e.message)}</div>`}
}

async function usersPage(){
  const v=$('#view');
  if(!isAdmin()){location.hash='#dashboard';return}
  if(!$('#uTbl'))v.innerHTML=`
    <div class="page-head"><p>Облікові записи, ролі та доступ. Нові користувачі отримують лист для активації й самі задають пароль.</p>
      <button class="btn primary" id="uNew">${icon('plus')}Запросити користувача</button></div>
    <div id="uMail"></div>
    <div class="toolbar">
      <span class="search-input">${icon('search')}<input id="uQ" type="search" placeholder="Ім’я, логін або email" style="width:240px"></span>
      <select id="uRole"><option value="">Усі ролі</option></select>
      <div class="seg" id="uSt"><button data-v="" class="on">Усі</button><button data-v="pending">Очікують</button><button data-v="locked">Заблоковані</button><button data-v="off">Вимкнені</button></div>
      <span class="grow"></span><button class="btn ghost icon" id="uRef" title="Оновити">${icon('refresh')}</button>
    </div>
    <div id="uTbl">${skeletonRows(6,5)}</div>`;
  let users,roles,setup;
  try{[users,roles,setup]=await Promise.all([api('/auth/users'),api('/auth/roles'),api('/auth/setup-status').catch(()=>null)])}
  catch(e){$('#uTbl').innerHTML=`<div class="card">${emptyState('alert','Не вдалося завантажити користувачів',e.message)}</div>`;return}
  users.forEach(u=>userCache[u.user_id]=u);
  $('#uMail').innerHTML=setup&&!setup.email_enabled?`<div class="callout warn" style="margin-bottom:14px">${icon('mail')}<div><b>Пошта не налаштована.</b> Листи активації й відновлення не надсилатимуться — після запрошення ви отримаєте посилання, яке треба передати користувачу самостійно. Налаштуйте SMTP_HOST у файлі .env.</div></div>`:'';
  const rs=$('#uRole');if(rs.options.length===1)rs.insertAdjacentHTML('beforeend',roles.map(r=>`<option value="${r.role_id}">${esc(r.role_name)}</option>`).join(''));

  let stF=$('#uSt .on')?.dataset.v||'';
  const draw=()=>{
    const q=$('#uQ').value.trim().toLowerCase(),rf=$('#uRole').value;
    const list=users.filter(u=>(!q||[u.full_name,u.login,u.email].some(x=>(x||'').toLowerCase().includes(q)))&&(!rf||String(u.role_id)===rf)
      &&(!stF||(stF==='pending'&&u.is_active&&!u.email_verified_at)||(stF==='locked'&&isLocked(u))||(stF==='off'&&!u.is_active)));
    $('#uTbl').innerHTML=list.length?`<div class="table-wrap"><table><thead><tr><th>Користувач</th><th>Роль</th><th>Статус</th><th>Створено</th><th></th></tr></thead><tbody>${list.map(u=>`<tr>
      <td><div style="display:flex;gap:12px;align-items:center">${avatar(u)}<div class="ref"><div class="ref-main">${esc(u.full_name)}${u.user_id===me.user_id?' <span class="chip">ви</span>':''}</div><div class="ref-sub"><span>${esc(u.login)}</span>${u.email?`<span>${esc(u.email)}</span>`:'<span class="warn-t">без email</span>'}</div></div></div></td>
      <td><select data-urole="${u.user_id}" ${u.user_id===me.user_id?'disabled':''} style="height:32px">${roles.map(r=>`<option value="${r.role_id}" ${r.role_id===u.role_id?'selected':''}>${esc(r.role_name)}</option>`).join('')}</select></td>
      <td>${userStatus(u)}${u.failed_login_attempts&&!isLocked(u)?`<div class="small mut">невдалих спроб: ${u.failed_login_attempts}</div>`:''}</td>
      <td class="small">${esc(fmtDate(u.created_at))}</td>
      <td class="acts"><div class="menu-wrap" style="display:inline-block"><button class="btn sm ghost icon" data-umenu="${u.user_id}" aria-label="Дії">${icon('more')}</button><div class="menu" id="um${u.user_id}">${userMenu(u)}</div></div></td></tr>`).join('')}</tbody></table></div>`
      :`<div class="card">${emptyState('users','Користувачів не знайдено')}</div>`;
    $$('[data-umenu]').forEach(b=>bindMenu(b,$('#um'+b.dataset.umenu)));
    $$('#uTbl [data-ua]').forEach(b=>b.onclick=()=>{$$('.menu.open').forEach(m=>m.classList.remove('open'));userAction(b.dataset.ua,users.find(u=>u.user_id===+b.dataset.id))});
    $$('[data-urole]').forEach(s=>s.onchange=async()=>{
      const u=users.find(x=>x.user_id===+s.dataset.urole),r=roles.find(x=>x.role_id===+s.value);
      if(await confirmDialog({title:'Змінити роль?',message:`${u.full_name}: «${u.role?.role_name||'—'}» → «${r.role_name}». Права доступу зміняться з наступного входу.`,confirmText:'Змінити'}))
        patchUser(u.user_id,{role_id:r.role_id},'Роль змінено');
      else s.value=u.role_id;
    });
  };
  $('#uQ').oninput=debounce(draw,200);
  $('#uRole').onchange=draw;
  $$('#uSt button').forEach(b=>b.onclick=()=>{$$('#uSt button').forEach(x=>x.classList.toggle('on',x===b));stF=b.dataset.v;draw()});
  $('#uRef').onclick=ev=>busy(ev.currentTarget,usersPage);
  $('#uNew').onclick=()=>openInviteModal(roles,setup);
  draw();
  return usersPage;
}

function userMenu(u){
  const self=u.user_id===me.user_id;
  const it=(a,ic,t,cls='')=>`<button data-ua="${a}" data-id="${u.user_id}" class="${cls}">${icon(ic)}${esc(t)}</button>`;
  const out=[it('edit','edit','Редагувати')];
  if(!u.email_verified_at&&u.email)out.push(it('activation','mail','Надіслати лист активації'));
  if(!u.email_verified_at)out.push(it('verify','check','Підтвердити вручну'));
  if(u.email)out.push(it('reset','key','Надіслати посилання для скидання'));
  out.push(it('setpw','lock','Задати пароль вручну'));
  if(isLocked(u)||u.failed_login_attempts)out.push(it('unlock','unlock','Зняти блокування'));
  if(!self)out.push(u.is_active?it('disable','power','Вимкнути обліковий запис','danger'):it('enable','power','Увімкнути обліковий запис'));
  return out.join('');
}

async function patchUser(id,body,msg){
  try{await api(`/auth/users/${id}`,{method:'PATCH',body});toast(msg,'ok')}catch(e){toast(e.message)}
  usersPage();
}

function showLinkResult(title,r){
  if(r.mail_sent||!r.link){toast(r.message,r.mail_sent?'ok':'info');return}
  openModal(title,`
    <div class="callout warn">${icon('mail')}<div>${esc(r.message)}</div></div>
    <div class="copy-box"><input readonly value="${esc(r.link)}" id="lnk"><button class="btn" id="cpL">${icon('copy')}Копіювати</button></div>
    <p class="small mut" style="margin-top:10px">Посилання одноразове та має обмежений термін дії. Передавайте його лише власнику облікового запису.</p>
    <div class="form-actions"><button class="btn primary" onclick="closeModal()">Готово</button></div>`,box=>{
    box.querySelector('#cpL').onclick=()=>copyText(r.link,'Посилання скопійовано');
    box.querySelector('#lnk').onfocus=e=>e.target.select();
  },{size:'md'});
}

async function userAction(act,u){
  if(!u)return;
  try{
    if(act==='edit')return openUserEdit(u);
    if(act==='activation'){const r=await api(`/auth/users/${u.user_id}/send-activation`,{method:'POST'});showLinkResult('Посилання активації',r);return}
    if(act==='reset'){
      if(!await confirmDialog({title:'Надіслати посилання для скидання?',message:`Лист буде надіслано на ${u.email}. Поточний пароль діятиме, доки користувач не задасть новий.`,confirmText:'Надіслати'}))return;
      const r=await api(`/auth/users/${u.user_id}/send-reset`,{method:'POST'});showLinkResult('Посилання для скидання пароля',r);return;
    }
    if(act==='verify'){
      if(await confirmDialog({title:'Підтвердити обліковий запис вручну?',message:`${u.full_name} зможе увійти без підтвердження email${u.email?'':' (email не вказано)'}. Переконайтеся, що пароль задано.`,confirmText:'Підтвердити'}))patchUser(u.user_id,{email_verified:true},'Обліковий запис підтверджено');
      return;
    }
    if(act==='unlock')return patchUser(u.user_id,{unlock:true},'Блокування знято');
    if(act==='disable'){if(await confirmDialog({title:'Вимкнути обліковий запис?',message:`${u.full_name} не зможе увійти в систему.`,confirmText:'Вимкнути',danger:true}))patchUser(u.user_id,{is_active:false},'Обліковий запис вимкнено');return}
    if(act==='enable')return patchUser(u.user_id,{is_active:true},'Обліковий запис увімкнено');
    if(act==='setpw')return openSetPassword(u);
  }catch(e){toast(e.message)}
}

function openSetPassword(u){
  openModal(`Новий пароль · ${u.full_name}`,`
    <form id="spForm" class="stack" style="gap:14px" novalidate>
      ${u.email?`<div class="callout">${icon('info')}<div>Безпечніше надіслати користувачу посилання для скидання — тоді пароль знатиме лише він.</div></div>`:''}
      ${passwordField({name:'pw',label:'Новий пароль',strength:true})}
      <label class="switch"><input type="checkbox" name="verify" ${u.email_verified_at?'checked disabled':''}> Одразу активувати обліковий запис</label>
      <div class="form-actions"><button type="button" class="btn" onclick="closeModal()">Скасувати</button><button class="btn primary" type="submit">Зберегти</button></div>
    </form>`,box=>{
    bindPasswordFields(box);
    const f=box.querySelector('#spForm');
    f.onsubmit=e=>{
      e.preventDefault();
      if(passwordScore(f.pw.value)<2)return toast('Пароль занадто простий: щонайменше 8 символів, літери й цифри');
      const body={password:f.pw.value};
      if(!u.email_verified_at&&f.verify.checked)body.email_verified=true;
      busy(f.querySelector('[type=submit]'),async()=>{closeModal();await patchUser(u.user_id,body,'Пароль змінено, сеанси користувача завершено')});
    };
  },{size:'sm'});
}

function openUserEdit(u){
  openModal(`Редагування · ${u.login}`,`
    <form id="ueForm" class="form-grid" novalidate>
      <label class="field full"><span class="field-label">Повне ім’я</span><input name="full_name" required minlength="2" value="${esc(u.full_name)}"></label>
      <label class="field full"><span class="field-label">Email</span><input name="email" type="email" value="${esc(u.email||'')}"><span class="field-hint">Використовується для активації, відновлення пароля та сповіщень.</span></label>
      ${formActions('Зберегти')}
    </form>`,box=>{
    const f=box.querySelector('#ueForm');
    f.onsubmit=e=>{
      e.preventDefault();
      if(!f.checkValidity())return f.reportValidity();
      const body={};
      if(f.full_name.value.trim()!==u.full_name)body.full_name=f.full_name.value.trim();
      if((f.email.value.trim()||null)!==(u.email||null))body.email=f.email.value.trim()||null;
      if(!Object.keys(body).length){closeModal();return}
      busy(f.querySelector('[type=submit]'),async()=>{closeModal();await patchUser(u.user_id,body,'Дані збережено')});
    };
  },{size:'sm'});
}

function openInviteModal(roles,setup){
  const def=(roles.find(r=>r.role_name==='Диспетчер')||roles[0]||{}).role_id;
  openModal('Запросити користувача',`
    <form id="invForm" class="form-grid" novalidate>
      <label class="field"><span class="field-label">Повне ім’я</span><input name="full_name" required minlength="2" autocomplete="off"></label>
      <label class="field"><span class="field-label">Логін</span><input name="login" required minlength="3" autocomplete="off"></label>
      <label class="field full"><span class="field-label">Email</span><input name="email" type="email" autocomplete="off"><span class="field-hint">На цю адресу надійде лист з посиланням активації.</span></label>
      <div class="field full"><span class="field-label">Роль</span><div class="seg" id="invRole" style="flex-wrap:wrap">${roles.map(r=>`<button type="button" data-v="${r.role_id}" class="${r.role_id===def?'on':''}">${esc(r.role_name)}</button>`).join('')}</div></div>
      <div class="full stack" style="gap:8px">
        <label class="check card-check"><input type="radio" name="pwmode" value="invite" checked><div><b>Користувач задасть пароль сам</b><small>Рекомендовано. Лист з посиланням для активації та встановлення пароля.</small></div></label>
        <label class="check card-check"><input type="radio" name="pwmode" value="set"><div><b>Задати пароль зараз</b><small>${setup?.activation_required?'Користувачу все одно потрібно буде підтвердити email за посиланням з листа.':'Обліковий запис буде активним одразу.'}</small></div></label>
      </div>
      <div class="full" id="invPw" hidden>${passwordField({name:'password',label:'Пароль',strength:true,required:false})}</div>
      ${setup&&!setup.email_enabled?`<div class="full callout warn">${icon('info')}<div>Пошта не налаштована — після створення ви отримаєте посилання активації для передачі користувачу.</div></div>`:''}
      ${formActions(icon('send')+'Запросити')}
    </form>`,box=>{
    bindPasswordFields(box);
    let role=def;
    box.querySelectorAll('#invRole button').forEach(b=>b.onclick=()=>{role=+b.dataset.v;box.querySelectorAll('#invRole button').forEach(x=>x.classList.toggle('on',x===b))});
    const f=box.querySelector('#invForm');
    f.querySelectorAll('[name=pwmode]').forEach(r=>r.onchange=()=>{$('#invPw').hidden=f.pwmode.value!=='set'});
    f.onsubmit=e=>{
      e.preventDefault();
      const body={full_name:f.full_name.value.trim(),login:f.login.value.trim(),email:f.email.value.trim()||null,role_id:role,is_active:true};
      if(body.full_name.length<2)return toast('Вкажіть повне ім’я');
      if(body.login.length<3)return toast('Логін має містити щонайменше 3 символи');
      if(f.pwmode.value==='set'){
        if(passwordScore(f.password.value)<2)return toast('Пароль занадто простий: щонайменше 8 символів, літери й цифри');
        body.password=f.password.value;
      }else if(!body.email)return toast('Щоб користувач задав пароль сам, потрібен email');
      busy(f.querySelector('[type=submit]'),async()=>{
        try{
          const r=await api('/auth/register',{method:'POST',body});
          closeModal();
          if(r.activation_required&&!r.mail_sent&&r.activation_link)showLinkResult('Користувача створено',{message:'Лист не вдалося надіслати (SMTP не налаштовано або недоступний). Передайте посилання активації користувачу.',link:r.activation_link});
          else toast(r.activation_required?`Користувача створено. Лист активації надіслано на ${r.email}`:'Користувача створено','ok');
          usersPage();
        }catch(err){toast(err.message)}
      });
    };
  });
}
