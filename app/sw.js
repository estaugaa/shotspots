const V="ss2-v89";
const SHELL=["./","index.html","style.css","app.js","live.js","sky.js","stars.js","now.js","extras.js","hours.js","terrainsun.js","modelpick.js","nowcast.js","score2.js","phototime.js","boatonly.js","moments.js","mapmoments.js","rateout.js","tune.js","glossary.js","confidence.js","ensemble.js","depth.js","sure.js","field.js","ux.js","debug.js","review.js","perf.js","feed.js","shots.js","season.js","research.js","alerts.js","access.js","desktop.js","photolog.js","forms.js","nearby.js","camera.js","photos.js","seed.js","kit.js","prefs.js","astro.js","data.js","manifest.webmanifest","icon-180.png","icon-192.png",
"https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js","https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css"];
self.addEventListener("install",e=>{e.waitUntil(caches.open(V).then(c=>Promise.all(SHELL.map(u=>c.add(new Request(u,{cache:"reload"})).catch(()=>{})))).then(()=>self.skipWaiting()));});
self.addEventListener("activate",e=>{e.waitUntil(caches.keys().then(ks=>{const old=ks.filter(k=>k!==V&&k!=="ss2-tiles"&&k!=="ss2-feed");return Promise.all(old.map(k=>caches.delete(k))).then(()=>self.clients.claim()).then(()=>old.some(k=>k.startsWith("ss2-v"))?self.clients.matchAll({type:"window"}).then(cs=>Promise.all(cs.map(c=>c.navigate(c.url).catch(()=>{})))):null);}));});
// ^ a new version replacing an old one reloads open ShotSpots windows, so no one keeps running old files (first visits aren't reloaded)
self.addEventListener("fetch",e=>{
  const u=new URL(e.request.url); if(e.request.method!=="GET")return;
  // live data: always network (the app keeps its own cached copy)
  if(/open-meteo|weather\.gov|swpc|osrm|nominatim|inaturalist|ebird|tidesandcurrents|usgs|7timer/.test(u.host))return;
  // pipeline feed: network first; on a slow connection the cached copy after 3 s (the fresh one still lands in the
  // cache when it arrives, for the next read), and the cached copy when offline
  if(u.origin===location.origin&&u.pathname.includes("/feed/")){
    const net=fetch(e.request).then(n=>{if(n.ok){const c2=n.clone();caches.open("ss2-feed").then(c=>c.put(e.request,c2));}return n;});
    e.respondWith(caches.open("ss2-feed").then(c=>c.match(e.request,{ignoreSearch:true})).then(hit=>{
      if(!hit) return net;
      return Promise.race([net.then(n=>n.ok?n:hit).catch(()=>hit),new Promise(r=>setTimeout(()=>r(hit),3000))]);}));
    return;}
  // map tiles: cache as you browse so the map works offline where you've looked
  if(/tile\.openstreetmap\.org/.test(u.host)){e.respondWith(caches.open("ss2-tiles").then(c=>c.match(e.request).then(r=>r||fetch(e.request).then(n=>{c.put(e.request,n.clone());return n;}))));return;}
  // the app's own files (SHELL): cache first. The cache is named after the build (V = hash of the app files), so a
  // phone always runs one complete version; a new build installs in the background and reloads open windows
  // (activate above). Was network first, which made every return visit wait on ~35 requests before showing anything.
  const own=u.origin===location.origin, rel=own?u.pathname.slice(self.registration.scope.length-location.origin.length):"";
  if(own&&(SHELL.includes(rel||"./")||e.request.mode==="navigate")){
    e.respondWith(caches.open(V).then(c=>c.match(e.request,{ignoreSearch:true}).then(hit=>hit||fetch(e.request,{cache:"no-cache"}).then(n=>{if(n.ok)c.put(e.request,n.clone());return n;}))));return;}
  // other files of ours (endpoints.json, icons): network first, cached copy when offline
  if(own){e.respondWith(fetch(e.request,{cache:"no-cache"}).then(n=>{if(n.ok){const c2=n.clone();caches.open(V).then(c=>c.put(e.request,c2));}return n;}).catch(()=>caches.open(V).then(c=>c.match(e.request,{ignoreSearch:true}))));return;}
  // fonts and libraries: cache first, update in the background
  e.respondWith(caches.open(V).then(c=>c.match(e.request,{ignoreSearch:u.origin===location.origin}).then(r=>{
    const net=fetch(e.request).then(n=>{if(n.ok||n.type==="opaque")c.put(e.request,n.clone());return n;}).catch(()=>r);
    return r||net;})));
});

// push alerts from the pipeline (alerts.py); clicking one opens the alerts view
self.addEventListener("push",e=>{let d={};try{d=e.data.json();}catch(x){d={title:"ShotSpots",body:e.data?e.data.text():""};}
  e.waitUntil(self.registration.showNotification(d.title||"ShotSpots",{body:d.body||"",tag:d.tag||"ss",icon:"icon-192.png",badge:"icon-192.png",actions:d.actions||[],data:{url:d.url||"./#alerts",key:d.key||d.tag||""}}));});
self.addEventListener("notificationclick",e=>{e.notification.close();const nd=e.notification.data||{};
  if(e.action==="went"||e.action==="missed"){e.waitUntil(fetch("https://shotspots-forms.shotspots-eric.workers.dev/f/outcome",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:new URLSearchParams({alert:nd.key||"",result:e.action,at:new Date().toISOString()}).toString()}).catch(()=>{}));return;}
  const url=nd.url||"./#alerts";
  e.waitUntil(clients.matchAll({type:"window",includeUncontrolled:true}).then(ws=>{for(const w of ws){if("focus"in w){w.postMessage({open:"alerts",url});return w.focus();}}return clients.openWindow(url);}));});
