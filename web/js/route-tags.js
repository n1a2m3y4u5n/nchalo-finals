// 확인 16 A 2차: 지도 위 코스 꼬리표. 코스마다 "번호 + 귀가 시각" 한 개, 고른 코스는 파랑, 나머지는 흰 바탕.
// 선 위에서 서로 겹치지 않는 자리를 골라 선 위쪽에 놓고, 누르면 그 코스를 고른다.
// 선을 가져오거나 그리는 일은 routes-map.js 가 하고, 여기서는 꼬리표만 다룬다.
import { displayName, pillText } from './display-name.js';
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
export function routeTags(map, routes, labels, { selected = 0, onPick, avoid = null, bottom = 4 } = {}) {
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
    const taken = avoid ? [...avoid()] : []; // 가게 라벨 자리도 비켜 간다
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
          const out = rect.x < 4 || rect.x + w > size.x - 56 || rect.y < 4 || rect.y + h > size.y - bottom;
          const score = (out ? 1e6 : 0) + taken.reduce((n, q) => n + (hit(rect, q) ? Math.max(1, Math.min(rect.x + w, q.x + q.w) - Math.max(rect.x, q.x)) * Math.max(1, Math.min(rect.y + h, q.y + q.h) - Math.max(rect.y, q.y)) : 0), 0);
          if (!best || score < best.score) best = { ll, pos, rect, score };
          if (score === 0) break;
        }
        if (best && best.score === 0) break;
      }
      t.m.setLatLng(best.ll);
      box.classList.remove('below', 'l', 'r');
      box.classList.toggle('is-hide', best.score > 0); // 자리가 없으면 숨긴다(이름표·핀을 덮지 않게)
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

/**
 * 지도 위 이름표(확인 25 B · 348:1925): 고른 코스의 가게마다 "이름 · 종류" 흰 이름표를 핀 옆에 놓는다. 누르면 onPick(order), 눌린 것은 파랑(setActive).
 * fixed 항목(출발 · 공연장, 첫 승차역 · 막차)은 누를 수 없는 이름표다. pre 가 있으면 "출발 · 이름"처럼 앞에 붙는다.
 * 자리는 오른쪽 → 왼쪽 → 위 → 아래 순으로 핀·다른 이름표·지도 가장자리를 피해 고르고, 어디에도 못 놓으면 숨긴다(핀만 남는다).
 * stops: [{ order, name, kind?, pre?, fixed?, lat, lng }]. 돌려주는 것: setActive(order|null), layout(), rects(), remove().
 */
export function placeLabels(map, stops, { onPick, pins = [], bottom = 30 } = {}) {
  const L = window.L;
  let active = null;
  let hover = null;
  const items = stops.filter((s) => typeof s.lat === 'number' && typeof s.lng === 'number' && s.name).map((s) => {
    const pt = s.fixed || s.pre ? null : pillText(s.name, s.kind || '');
    const text = s.pre ? `${esc(s.pre)} · <b>${esc(displayName(s.name, 14))}</b>` : pt ? `<b>${esc(pt.name)}</b>${pt.kind ? ` · ${esc(pt.kind)}` : ''}` : `<b>${esc(s.name)}</b>${s.kind ? ` · ${esc(s.kind)}` : ''}`;
    const tag = s.fixed ? 'span' : 'button';
    const no = s.no != null ? `<b class="plab-no" aria-hidden="true">${esc(String(s.no))}</b>` : '';
    const m = L.marker([s.lat, s.lng], {
      icon: L.divIcon({ className: 'plab-wrap', iconSize: [0, 0], html: `<${tag}${s.fixed ? '' : ` type="button" aria-haspopup="dialog" aria-label="${esc(s.no != null ? `${s.no}. ` : '')}${esc(s.name)}"`} class="plab${s.fixed ? ' is-fixed' : ''}"><span class="plab-t">${text}</span>${no}</${tag}>` }),
      interactive: !s.fixed, keyboard: false, zIndexOffset: s.fixed ? 900 : 950,
    }).addTo(map);
    const btn = m.getElement() && m.getElement().firstElementChild;
    if (btn && !s.fixed) {
      btn.addEventListener('click', (e) => { e.stopPropagation(); if (onPick) onPick(s.order); });
      btn.addEventListener('mouseenter', () => { hover = s.order; layout(); });
      btn.addEventListener('mouseleave', () => { if (hover === s.order) { hover = null; layout(); } });
      btn.addEventListener('focus', () => { hover = s.order; layout(); });
      btn.addEventListener('blur', () => { if (hover === s.order) { hover = null; layout(); } });
    }
    return { m, s, btn, rect: null };
  });
  const placed = [];
  function paint() {
    items.forEach((it) => {
      if (it.s.fixed) return;
      if (it.btn) { it.btn.classList.toggle('on', it.s.order === active); it.btn.setAttribute('aria-expanded', String(it.s.order === active)); }
      it.m.setZIndexOffset(it.s.order === active ? 1150 : 950);
    });
  }
  function layout() {
    if (!map._loaded) return;
    placed.length = 0;
    const size = map.getSize();
    const own = new Set(items.map((it) => `${it.s.lat},${it.s.lng}`));
    const taken = pins.filter((p) => !own.has(`${p.lat},${p.lng}`) && !p.hidden).map((p) => { const c = map.latLngToContainerPoint([p.lat, p.lng]); return { x: c.x - 20, y: c.y - 20, w: 40, h: 40 }; });
    // 지도가 따로 그린 출발·도착 이름표(.rlbl)도 피한다
    const box = map.getContainer().getBoundingClientRect();
    map.getContainer().querySelectorAll('.rlbl').forEach((el) => { const r = el.getBoundingClientRect(); if (r.width) taken.push({ x: r.left - box.left, y: r.top - box.top, w: r.width, h: r.height }); });
    // 이름표 주인 핀 자리도 다른 이름표가 덮지 않게
    items.forEach((it) => { const c = map.latLngToContainerPoint([it.s.lat, it.s.lng]); taken.push({ x: c.x - 18, y: c.y - 18, w: 36, h: 36 }); });
    const hit = (a, b) => a.x < b.x + b.w + 4 && a.x + a.w + 4 > b.x && a.y < b.y + b.h + 4 && a.y + a.h + 4 > b.y;
    // 348:1925: 가게 핀끼리 화면에서 64px 안으로 붙으면 핀마다 번호(1~4)만 보이고, 이름은 고른·가리킨 가게에만 붙인다.
    const shops = items.filter((it) => !it.s.fixed && it.btn && it.s.no != null);
    const pts = shops.map((it) => map.latLngToContainerPoint([it.s.lat, it.s.lng]));
    const crowded = pts.some((a, i) => pts.some((b, j) => j > i && Math.hypot(a.x - b.x, a.y - b.y) < 64));
    const nums = [];
    shops.forEach((it, i) => {
      const num = crowded && it.s.order !== active && it.s.order !== hover;
      it.num = num;
      it.dx = 0;
      if (!num) return;
      // 거의 같은 자리의 가게(30m 안 등)는 번호 원이 겹치지 않게 옆으로 비켜 놓는다
      while (nums.some((q) => Math.hypot(q.x - (pts[i].x + it.dx), q.y - pts[i].y) < 30)) it.dx += 30;
      nums.push({ x: pts[i].x + it.dx, y: pts[i].y });
      placed.push({ x: pts[i].x + it.dx - 16, y: pts[i].y - 16, w: 32, h: 32 });
    });
    items.forEach((it) => {
      if (!it.btn) return;
      if (it.num) { it.btn.className = `plab is-num${it.s.order === active ? ' on' : ''}`; it.btn.style.marginLeft = it.dx ? `${it.dx}px` : ''; return; }
      it.btn.style.marginLeft = '';
      it.btn.classList.remove('is-hide', 'is-num');
      const c = map.latLngToContainerPoint([it.s.lat, it.s.lng]);
      const w = it.btn.offsetWidth || 120;
      const h = it.btn.offsetHeight || 32;
      const cand = { r: { x: c.x + 22, y: c.y - h / 2 }, l: { x: c.x - w - 22, y: c.y - h / 2 }, a: { x: c.x - w / 2, y: c.y - h - 22 }, b: { x: c.x - w / 2, y: c.y + 22 } };
      const mine = { x: c.x - 18, y: c.y - 18, w: 36, h: 36 };
      let best = null;
      for (const pos of ['r', 'l', 'a', 'b']) {
        const rect = { ...cand[pos], w, h };
        const out = rect.x < 4 || rect.x + w > size.x - 60 || rect.y < 4 || rect.y + h > size.y - bottom;
        const score = (out ? 1e6 : 0) + [...taken, ...placed].filter((q) => !(q.x === mine.x && q.y === mine.y)).reduce((n, q) => n + (hit(rect, q) ? Math.max(1, Math.min(rect.x + w, q.x + q.w) - Math.max(rect.x, q.x)) * Math.max(1, Math.min(rect.y + h, q.y + q.h) - Math.max(rect.y, q.y)) : 0), 0);
        if (!best || score < best.score) best = { pos, rect, score };
        if (score === 0) break;
      }
      const hide = best.score > 0 && it.s.order !== active && it.s.order !== hover;
      it.btn.className = `plab p-${best.pos}${it.s.fixed ? ' is-fixed' : ''}${it.s.order === active ? ' on' : ''}${hide ? ' is-hide' : ''}`;
      if (!hide) placed.push(best.rect);
    });
    paint();
  }
  map.on('moveend zoomend', layout);
  requestAnimationFrame(layout);
  return {
    setActive(order) { active = order; paint(); },
    layout,
    rects: () => [...placed],
    remove() { map.off('moveend zoomend', layout); items.forEach((it) => it.m.remove()); },
  };
}
