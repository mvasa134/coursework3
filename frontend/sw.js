self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));

self.addEventListener('push',e=>{
  let d={};
  try{d=e.data?e.data.json():{}}catch(_){d={body:e.data?e.data.text():''}}
  const title=d.title||'Вуличне освітлення';
  e.waitUntil((async()=>{
    await self.registration.showNotification(title,{
      body:d.body||'',icon:d.icon||'/img/icon-192.png',badge:d.badge||'/img/badge-72.png',
      tag:d.tag||undefined,renotify:!!d.tag,requireInteraction:!!d.requireInteraction,
      lang:'uk',timestamp:Date.now(),data:{url:d.url||'/',route:d.route||null},
      actions:d.route?[{action:'route',title:'🧭 Маршрут'},{action:'open',title:'Відкрити'}]:(d.url?[{action:'open',title:'Відкрити'}]:[])
    });
    const wins=await self.clients.matchAll({type:'window',includeUncontrolled:true});
    wins.forEach(c=>c.postMessage({type:'push',payload:d}));
  })());
});

self.addEventListener('notificationclick',e=>{
  e.notification.close();
  const route=e.notification.data&&e.notification.data.route;
  if(e.action==='route'&&route){e.waitUntil(self.clients.openWindow(route));return}
  const u=new URL((e.notification.data&&e.notification.data.url)||'/',self.location.origin);
  const target=self.location.origin+u.pathname+u.search+u.hash;
  e.waitUntil((async()=>{
    const wins=await self.clients.matchAll({type:'window',includeUncontrolled:true});
    for(const c of wins){
      if(new URL(c.url).origin===self.location.origin){
        await c.focus();
        c.postMessage({type:'navigate',hash:u.hash});
        return;
      }
    }
    await self.clients.openWindow(target);
  })());
});
