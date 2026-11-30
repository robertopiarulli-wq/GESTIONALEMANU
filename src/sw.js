const CACHE='manu-shell-r43-commerciale';
const SHELL=['/workspace','/workspace.mjs','/local-core.mjs','/local-store.mjs','/agenda.mjs','/insert.mjs','/manifest.webmanifest','/icon.svg'];
self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL)).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('manu-shell-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);if(e.request.method!=='GET'||u.origin!==self.location.origin||!SHELL.includes(u.pathname))return;e.respondWith(caches.open(CACHE).then(async c=>{const cached=await c.match(u.pathname);return cached||fetch(e.request);}));});
