// 이동수단 표시(확인 23 A, Figma 332:209): 경로가 탈것을 바꾸는 자리마다 작은 흰 원 표지를 놓는다.
// 걷기(파랑 점선 둘레) · 지하철(노선 색 + 노선 번호) · 버스(버스 색 + 번호) · 택시(#111827 바탕 흰 그림) · 따릉이 · 집.
// 줌 14~15는 원과 번호만, 16부터 "혜화역 4호선" 이름표가 붙는다. 13 이하는 택시·지하철 타는 곳만 남긴다.
// 가게 핀 아래에 깔리고(z-index 낮음), 가게 위에서 출발하면 옆으로 비껴 놓는다.
import { ICON } from './ui.js';
import { tt } from './i18n.js';
import { esc, fmtDur } from './format.js';
import { WALK_BLUE, INK, GRAY, lineColor } from './line-color.js';

const TAXI = ICON.car.replace('</svg>', '<path d="M9.5 7V4.5h5V7"/></svg>');
export const GLYPH = { walk: ICON.walk, subway: ICON.train, train: ICON.train, bus: ICON.bus, taxi: TAXI, bike: ICON.bike, home: ICON.home };
const BIKE_GREEN = '#16935A';
const stn = (s) => { const t = String(s || '').replace(/\s*\(.*\)\s*$/, '').trim(); return t && !/역$/.test(t) ? `${t}역` : t; }; // '몽촌토성(평화의문)' → '몽촌토성역'

/** 표지 하나의 값. kind: walk|subway|bus|taxi|bike|train|home. */
export function mark(kind, ll, o = {}) {
  const color = o.color || ({ walk: WALK_BLUE, taxi: INK, bike: BIKE_GREEN, home: INK, train: '#0B3C80' }[kind]) || GRAY;
  return { kind, ll, color, tag: o.tag || '', cap: o.cap || '', key: o.key != null ? o.key : (kind === 'taxi' || kind === 'subway'), off: o.off || null };
}

/** 이동 구간 목록(귀가 경로의 sections) -> 표지들. 환승 걷기는 다음 탈것 표지가 대신한다. */
export function sectionMarks(secs, { to = null, home = true } = {}) {
  const out = [];
  secs.forEach((s, i) => {
    const path = Array.isArray(s.path) ? s.path : [];
    if (s.mode === 'walk') {
      const prev = secs[i - 1];
      const isLast = !secs.slice(i + 1).some((x) => x.mode !== 'walk');
      const a = prev && prev.path && prev.path.length ? prev.path[prev.path.length - 1] : null;
      if (a && isLast && Number(s.distance_m) !== 0 && !(Number(s.distance_m) < 80)) out.push(mark('walk', a, { cap: tt(`도보 ${fmtDur(Math.max(1, Math.round(s.minutes || 0)))}`, `Walk ${fmtDur(Math.max(1, Math.round(s.minutes || 0)))}`) }));
      return;
    }
    if (!path.length) return;
    const a = path[0];
    if (s.mode === 'subway') {
      const n = (/^(\d)호선/.exec(s.line || '') || [])[1] || '';
      out.push(mark('subway', a, { color: lineColor(s), tag: n, cap: `${stn(s.start)} ${String(s.line || '').replace(/\((급행|일반|직행)\)/, ' $1')}`.trim() }));
    } else if (s.mode === 'bus') {
      const no = String(s.bus_no || s.line || (s.lines || [])[0] || '').replace(/번$/, '');
      out.push(mark('bus', a, { color: lineColor(s), tag: no, cap: `${s.start || ''} ${no}`.trim(), key: false }));
    } else if (s.mode === 'taxi') {
      out.push(mark('taxi', a, { cap: tt('택시 타는 곳', 'Taxi pickup') }));
    } else if (/train|ktx|rail/i.test(s.mode)) {
      out.push(mark('train', a, { cap: s.start ? `${stn(s.start)} ${s.line || ''}`.trim() : tt('기차 타는 곳', 'Train') }));
    }
  });
  if (home && to) out.push(mark('home', to, { cap: tt('집', 'Home'), key: false }));
  return out;
}

function html(m) {
  const cls = `mm mm-${m.kind}${m.key ? ' mm-key' : ''}`;
  const cap = m.cap ? `<span class="mm-cap"><i></i>${esc(m.cap)}</span>` : '';
  const tag = m.tag ? `<b class="mm-tag">${esc(m.tag)}</b>` : '';
  return `<div class="${cls}" data-ll="${m.ll[0]},${m.ll[1]}" style="--c:${m.color}"><span class="mm-dot">${GLYPH[m.kind] || ''}</span>${tag}${cap}</div>`;
}

/** 줌 단계를 지도 틀의 글자로 알려 CSS가 가린다(<=13 mm-lo, >=16 mm-hi). 이름표가 오른쪽 끝에 닿으면 왼쪽으로 뒤집고,
 *  가게 핀과 화면에서 34px 안으로 겹치면 표지를 36px 아래로 비껴 놓는다(핀을 가리지 않게, 줌마다 다시 잰다). */
function watch(map, recs, avoid) {
  const c = map.getContainer();
  const sync = () => {
    try {
      const z = map.getZoom();
      c.classList.toggle('mm-lo', z <= 13);
      c.classList.toggle('mm-hi', z >= 16);
      const w = map.getSize().x;
      const pins = avoid.map((a) => map.latLngToContainerPoint(a));
      recs.forEach((r) => {
        if (!r.el) return;
        const p = map.latLngToContainerPoint(r.ll);
        r.el.classList.toggle('mm-flip', p.x > w * 0.6);
        const hit = r.nudge !== false && pins.some((q) => Math.hypot(p.x - q.x, p.y - q.y) < 34);
        // 같은 역에 다른 코드가 이미 검은 이름표(.rlbl)를 놓았으면 흰 이름표는 뺀다(한 자리 한 이름표)
        const cap = r.el.querySelector('.mm-cap');
        const stn = cap ? cap.textContent.trim().split(/\s+/)[0] : '';
        const dup = r.kind === 'subway' && !!stn && [...c.querySelectorAll('.rlbl')].some((l) => {
          if (!l.textContent.includes(stn)) return false;
          const q = l.getBoundingClientRect();
          const b = c.getBoundingClientRect();
          return p.x > q.left - b.left - 40 && p.x < q.right - b.left + 40 && p.y > q.top - b.top - 40 && p.y < q.bottom - b.top + 40;
        });
        r.el.classList.toggle('mm-dup', dup);
        r.el.style.marginLeft = '-15px';
        r.el.style.marginTop = hit ? '21px' : '-15px';
        // 이름표("혜화역 4호선", "택시 타는 곳")가 가게 핀을 덮으면 반대쪽으로 뒤집고, 그래도 덮으면 이름표만 숨긴다(표지 원은 남는다)
        if (cap) {
          cap.style.visibility = '';
          const box = c.getBoundingClientRect();
          const covers = () => {
            const q = cap.getBoundingClientRect();
            if (!q.width) return false;
            const x0 = q.left - box.left; const x1 = q.right - box.left; const y0 = q.top - box.top; const y1 = q.bottom - box.top;
            return pins.some((v) => v.x + 18 > x0 - 2 && v.x - 18 < x1 + 2 && v.y + 18 > y0 - 2 && v.y - 18 < y1 + 2);
          };
          if (covers()) {
            r.el.classList.toggle('mm-flip');
            if (covers()) { r.el.classList.toggle('mm-flip'); cap.style.visibility = 'hidden'; }
          }
        }
      });
    } catch (_) { /* 지도 틀이 아직 없다 */ }
  };
  const later = () => { sync(); setTimeout(sync, 250); }; // 다른 이름표가 이동 뒤에 자리를 잡으므로 한 번 더
  map.on('zoomend moveend', later);
  setTimeout(sync, 800); // 다른 이름표가 늦게 놓여도 한 번 더 맞춘다
  sync();
  sync.off = () => map.off('zoomend moveend', later);
  return sync;
}

/** marks 를 layer 에 놓는다. avoid: 가게 좌표들. 반환 { stop() }: 지도 이벤트 해제. */
export function addMarks(L, map, layer, marks, { avoid = [] } = {}) {
  const recs = [];
  let resync = () => {};
  marks.forEach((m) => {
    const mk = L.marker(m.ll, {
      interactive: false, keyboard: false, zIndexOffset: m.kind === 'subway' ? 1500 : -3000, // 역 이름표는 가게 이름표보다 위
      icon: L.divIcon({ className: 'mm-wrap', html: html(m), iconSize: [30, 30], iconAnchor: [15, 15] }),
    });
    layer.addLayer(mk);
    const rec = { el: null, ll: m.ll, kind: m.kind, nudge: m.kind !== 'home' };
    mk.on('add', () => { rec.el = mk.getElement(); resync(); });
    rec.el = mk.getElement && mk.getElement();
    recs.push(rec);
  });
  let off = () => {};
  if (map && marks.length) {
    resync = watch(map, recs, avoid);
    off = resync.off;
    if (layer.on) layer.on('remove', off);
  }
  return { stop: off };
}
