// 확인 16 A 2차: 지도 위 코스 꼬리표. 코스마다 "번호 + 귀가 시각" 한 개, 고른 코스는 파랑, 나머지는 흰 바탕.
// 선 위에서 서로 겹치지 않는 자리를 골라 선 위쪽에 놓고, 누르면 그 코스를 고른다.
// 선을 가져오거나 그리는 일은 routes-map.js 가 하고, 여기서는 꼬리표만 다룬다.
import { esc } from './format.js';

const flatPath = (route) => route.legs.flatMap((l) => l.line);

/** 선 위에서 길이의 f 지점. */
function along(path, f) {
  if (path.length < 2) return path[0] || null;
  const seg = [];
  let total = 0;
  for (let i = 1; i < path.length; i += 1) { const d = Math.hypot(path[i][0] - path[i - 1][0], (path[i][1] - path[i - 1][1]) * 0.8); seg.push(d); total += d; }
  let want = total * f;
  for (let i = 0; i < seg.length; i += 1) {
    if (want <= seg[i] || i === seg.length - 1) { const k = seg[i] ? Math.min(1, want / seg[i]) : 0; return [path[i][0] + (path[i + 1][0] - path[i][0]) * k, path[i][1] + (path[i + 1][1] - path[i][1]) * k]; }
    want -= seg[i];
  }
  return path[path.length - 1];
}

/**
 * routes[i] 위에 labels[i]("귀가 00:26")를 번호 i+1과 함께 띄운다. 돌려주는 것: select(i), layout(), remove().
 * onPick(i): 꼬리표를 눌렀을 때.
 */
export function routeTags(map, routes, labels, { selected = 0, onPick } = {}) {
  const L = window.L;
  let cur = selected;
  const tags = routes.map((r, i) => {
    const m = L.marker([0, 0], {
      icon: L.divIcon({ className: 'rtag-wrap', iconSize: [0, 0], html: `<button type="button" class="rtag" tabindex="-1" aria-hidden="true"><b>${i + 1}</b><span>${esc(labels[i] || '')}</span><i></i></button>` }),
      interactive: true, keyboard: false, zIndexOffset: 900,
    }).addTo(map);
    m.on('click', () => { if (onPick) onPick(i); });
    return { m, r, i };
  });
  function paint() {
    tags.forEach((t) => {
      const el = t.m.getElement();
      if (!el) return;
      el.firstElementChild.classList.toggle('on', t.i === cur);
      t.m.setZIndexOffset(t.i === cur ? 1100 : 900);
    });
  }
  function layout() {
    if (!map._loaded) return;
    const size = map.getSize();
    const taken = [];
    // 핀 자리(고른 코스 먼저)도 피한다
    routes.forEach((r) => (r.pins || []).forEach((p) => { const c = map.latLngToContainerPoint([p.lat, p.lng]); taken.push({ x: c.x - 20, y: c.y - 20, w: 40, h: 40 }); }));
    const hit = (a, b) => a.x < b.x + b.w + 6 && a.x + a.w + 6 > b.x && a.y < b.y + b.h + 6 && a.y + a.h + 6 > b.y;
    const order = [...tags].sort((a, b) => (a.i === cur ? -1 : b.i === cur ? 1 : a.i - b.i));
    order.forEach((t) => {
      const path = flatPath(t.r);
      const el = t.m.getElement();
      if (!path.length || !el) return;
      const box = el.firstElementChild;
      const w = box.offsetWidth || 130;
      const h = box.offsetHeight || 34;
      let best = null;
      for (const f of [0.5, 0.35, 0.65, 0.25, 0.75, 0.15, 0.85, 0.05, 0.95]) {
        const ll = along(path, f);
        const c = map.latLngToContainerPoint(ll);
        for (const pos of ['a', 'b', 'r', 'l']) {
          const rect = pos === 'a' ? { x: c.x - w / 2, y: c.y - h - 10, w, h } : pos === 'b' ? { x: c.x - w / 2, y: c.y + 10, w, h }
            : pos === 'r' ? { x: c.x + 12, y: c.y - h / 2, w, h } : { x: c.x - w - 12, y: c.y - h / 2, w, h };
          const out = rect.x < 4 || rect.x + w > size.x - 56 || rect.y < 4 || rect.y + h > size.y - 4;
          const score = (out ? 1e6 : 0) + taken.reduce((n, q) => n + (hit(rect, q) ? Math.max(1, Math.min(rect.x + w, q.x + q.w) - Math.max(rect.x, q.x)) * Math.max(1, Math.min(rect.y + h, q.y + q.h) - Math.max(rect.y, q.y)) : 0), 0);
          if (!best || score < best.score) best = { ll, pos, rect, score };
          if (score === 0) break;
        }
        if (best && best.score === 0) break;
      }
      t.m.setLatLng(best.ll);
      box.classList.remove('below', 'l', 'r');
      if (best.pos !== 'a') box.classList.add(best.pos === 'b' ? 'below' : best.pos);
      taken.push(best.rect);
    });
    paint();
  }
  map.on('moveend zoomend', layout);
  requestAnimationFrame(layout);
  return {
    select(i) { cur = i; layout(); },
    layout,
    remove() { map.off('moveend zoomend', layout); tags.forEach((t) => t.m.remove()); },
  };
}
