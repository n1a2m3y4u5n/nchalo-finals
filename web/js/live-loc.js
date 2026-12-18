// 내 실시간 위치: "내 위치 보기"를 누른 뒤에만 권한을 묻고 watchPosition(고정밀)으로 따라간다.
// 위치는 이 기기 메모리에만 있다. 서버로 보내지 않고 저장소에도 남기지 않는다(이 탭에서 켰다는 표시만 sessionStorage에).
// 화면을 떠나면(locStop) 끄고, 탭이 숨으면 잠시 멈췄다가 돌아오면 다시 따라간다.
// 지도 점은 L.marker(divIcon)로 그린다: Leaflet이면 그대로, 카카오 호환 층(kakao-leaflet.js)이면 CustomOverlay가 된다.
import { tt } from './i18n.js';
import { esc } from './format.js';
import { distM } from './stage.js';

const FLAG = 'nchalo.loc.on';
const S = { on: false, id: null, fix: null, err: null };
const subs = new Set();
const emit = () => subs.forEach((f) => { try { f(S); } catch (_) { /* 구독자 오류는 다른 구독자를 막지 않는다 */ } });
const flag = (v) => { try { if (v) sessionStorage.setItem(FLAG, '1'); else sessionStorage.removeItem(FLAG); } catch (_) { /* 저장소가 막혀도 위치는 따라간다 */ } };

function watch() {
  if (S.id != null || !navigator.geolocation) return;
  S.id = navigator.geolocation.watchPosition((p) => {
    S.fix = { lat: p.coords.latitude, lng: p.coords.longitude, acc: Math.max(0, p.coords.accuracy || 0), at: p.timestamp || Date.now() };
    S.err = null;
    emit();
  }, (e) => {
    if (e && e.code === 1) { unwatch(); S.on = false; S.fix = null; S.err = 'denied'; flag(false); emit(); return; }
    if (!S.fix && e && e.code === 2) { S.err = 'unavailable'; emit(); } // 시간 초과(3)는 계속 기다린다
  }, { enableHighAccuracy: true, maximumAge: 5000, timeout: 20000 });
}
function unwatch() { if (S.id != null && navigator.geolocation) navigator.geolocation.clearWatch(S.id); S.id = null; }

/** 누른 뒤에만 부른다(권한 창이 여기서 뜬다). */
export function locStart() {
  if (!navigator.geolocation) { S.err = 'unavailable'; emit(); return; }
  S.on = true; S.err = null; flag(true);
  if (!document.hidden) watch();
  emit();
}
/** 화면을 떠날 때. 이 탭에서 켰다는 표시는 남겨 다음에 들어올 때 묻지 않고 다시 켠다(권한이 허용일 때만). */
export function locStop() { S.on = false; S.fix = null; unwatch(); emit(); }
export async function locResume() {
  if (S.on) return;
  let was = false;
  try { was = sessionStorage.getItem(FLAG) === '1'; } catch (_) { /* 없음 */ }
  if (!was || !navigator.permissions || !navigator.geolocation) return;
  try { const p = await navigator.permissions.query({ name: 'geolocation' }); if (p.state === 'granted') locStart(); } catch (_) { /* 물어볼 수 없으면 다시 누르게 둔다 */ }
}
export const locFix = () => (S.on ? S.fix : null);
export function onLoc(fn) { subs.add(fn); return () => subs.delete(fn); }

document.addEventListener('visibilitychange', () => { if (document.hidden) unwatch(); else if (S.on) watch(); });

/** 지금 위치에서 그곳까지 m. 위치가 없으면 NaN. */
export const metersTo = (p) => { const f = locFix(); return f && p && typeof p.lat === 'number' ? distM(f, p) : NaN; };
/** "근처" 판정: 80m 안(정확도가 너무 나쁘면 판정하지 않는다). */
export const NEAR_M = 80;
export const isNear = (p) => { const f = locFix(); const d = metersTo(p); return Number.isFinite(d) && f.acc <= 150 && d <= NEAR_M; };

/**
 * 지도에 파란 점(흰 테두리) + 옅은 정확도 원. 반환: 떼는 함수.
 * opts.pin = () => HTML: 점 바로 위에 작은 말풍선(제휴 광고, #645)을 함께 띄운다. '' 이면 띄우지 않는다.
 * 말풍선 안의 [data-pin-x] 를 누르면 opts.onPinClose() 를 부르고 말풍선만 지운다.
 */
export function attachDot(map, opts = {}) {
  const L = window.L;
  if (!map || !L) return () => {};
  let mk = null;
  let pin = null;
  let pinGone = false;
  const dropPin = () => { if (pin) { try { pin.remove(); } catch (_) { /* 이미 지워짐 */ } pin = null; } };
  const updPin = (f) => {
    if (!f || pinGone || typeof opts.pin !== 'function') { dropPin(); return; }
    if (pin) { pin.setLatLng([f.lat, f.lng]); return; }
    const html = opts.pin();
    if (!html) return;
    pin = L.marker([f.lat, f.lng], { icon: L.divIcon({ className: 'me-pin', html, iconSize: [0, 0], iconAnchor: [0, 0] }), interactive: true, keyboard: false, zIndexOffset: 3100 }).addTo(map);
    const el = pin.getElement ? pin.getElement() : null;
    if (el) {
      if (L.DomEvent && L.DomEvent.disableClickPropagation) L.DomEvent.disableClickPropagation(el);
      el.addEventListener('click', (e) => {
        if (!e.target.closest('[data-pin-x]')) return;
        e.preventDefault();
        pinGone = true;
        dropPin();
        if (typeof opts.onPinClose === 'function') opts.onPinClose();
      });
    }
  };
  const size = () => {
    const f = S.fix;
    const el = mk && mk.getElement ? mk.getElement() : null;
    if (!el || !f) return;
    try {
      const a = map.latLngToContainerPoint([f.lat, f.lng]);
      const b = map.latLngToContainerPoint([f.lat + f.acc / 111320, f.lng]);
      el.style.setProperty('--acc', `${Math.min(600, Math.round(Math.abs(a.y - b.y) * 2))}px`);
    } catch (_) { /* 지도가 아직 크기를 모르면 다음 확대 때 */ }
  };
  const upd = () => {
    const f = S.on ? S.fix : null;
    updPin(f);
    if (!f) { if (mk) { try { mk.remove(); } catch (_) { /* 이미 지워짐 */ } mk = null; } return; }
    if (!mk) {
      mk = L.marker([f.lat, f.lng], { icon: L.divIcon({ className: 'me-loc', html: '<i class="me-acc"></i><span class="me-dot"></span>', iconSize: [0, 0], iconAnchor: [0, 0] }), interactive: false, keyboard: false, zIndexOffset: 3000 }).addTo(map);
    } else mk.setLatLng([f.lat, f.lng]);
    size();
  };
  map.on('zoomend', size);
  const off = onLoc(upd);
  upd();
  return () => { off(); try { map.off('zoomend', size); } catch (_) { /* 지도 없음 */ } dropPin(); if (mk) { try { mk.remove(); } catch (_) { /* 이미 지워짐 */ } } mk = null; };
}

/** 지도 옆 글자 단추: 꺼짐 "내 위치 보기" → 켜짐 "내 위치로"(가운데로). 거절·불가면 한 줄 안내만. 반환: 떼는 함수. */
export function mountLocCtl(box, map) {
  if (!box) return () => {};
  let key = '';
  let panned = false;
  const paint = () => {
    const k = S.err && !S.fix ? 'err' : !S.on ? 'off' : S.fix ? 'on' : 'wait';
    if (k === key) return;
    key = k;
    box.dataset.loc = k;
    if (k === 'err') box.innerHTML = `<p class="loc-note">${esc(tt('위치를 켜면 지도에 지금 위치가 나와요', 'Turn on location to see where you are on the map'))}</p>`;
    else if (k === 'off') box.innerHTML = `<button type="button" class="loc-btn" data-loc-on>${esc(tt('내 위치 보기', 'Show my location'))}</button>`;
    else box.innerHTML = `<button type="button" class="loc-btn" data-loc-center${k === 'wait' ? ' disabled' : ''}>${esc(k === 'wait' ? tt('위치 찾는 중', 'Finding you') : tt('내 위치로', 'Go to my location'))}</button>`;
  };
  const center = () => { const f = locFix(); if (f && map) { try { map.panTo([f.lat, f.lng], window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches ? { animate: false } : undefined); } catch (_) { /* 지도 없음 */ } } };
  const onClick = (e) => {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.hasAttribute('data-loc-on')) { panned = false; locStart(); }
    else if (t.hasAttribute('data-loc-center')) center();
  };
  box.addEventListener('click', onClick);
  const off = onLoc(() => { paint(); if (S.fix && !panned) { panned = true; center(); } });
  if (S.fix) panned = true; // 이미 켜져 있으면 들어올 때 지도를 옮기지 않는다
  paint();
  return () => { off(); box.removeEventListener('click', onClick); };
}
