// 설치형 웹 서비스 워커(#334). 네트워크 우선: 늘 서버의 최신 화면을 쓰고, 연결이 끊겼을 때만 마지막으로 받은 화면 파일을 쓴다.
// 캐시하지 않는 것: /api(예약·QR·막차·좌석은 늘 서버에서 다시 확인), 다른 출처(지도 타일·글꼴 — 타일 일괄 저장 금지 정책), GET 이 아닌 요청.
// 배포 뒤에도 옛 화면이 남지 않게 매번 네트워크를 먼저 부른다. 끄기: 주소에 ?nosw=1 (js/pwa.js 가 등록을 지운다).
const CACHE = 'nchalo-shell-v1';

self.addEventListener('install', () => self.skipWaiting());

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys()
    .then((ks) => Promise.all(ks.filter((k) => k.startsWith('nchalo-shell-') && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/') || url.pathname === '/openapi.json' || url.pathname.startsWith('/docs')) return;
  e.respondWith(fetch(req).then((res) => {
    if (res.ok && res.type === 'basic') {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
    }
    return res;
  }).catch(() => caches.match(req).then((hit) => hit || (req.mode === 'navigate' ? caches.match('./') : Response.error()))));
});
