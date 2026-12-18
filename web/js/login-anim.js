// 로그인 화면 왼쪽 잠실 지도 위를 실제 도로 따라 돌아다니는 "지렁이" 동선 애니메이션.
// 오프라인 생성 데이터(assets/login-snakes.json)를 읽어 SVG 실선 조각과 가게 아이콘 핀을 60fps로 갱신한다.
// 탭이 숨으면 멈추고, prefers-reduced-motion이거나 지도가 숨은 화면(모바일 <900px)에서는 아무것도 하지 않는다.
import { loadStyle } from './ui.js';
import { reduced } from './motion.js';
import { WALK_BLUE } from './line-color.js';

const SVG_NS = 'http://www.w3.org/2000/svg';
const DATA_URL = 'assets/login-snakes.json';

// 브랜드 파랑 + 지하철 노선 공식 색(2호선 초록, 8호선 분홍, 5호선 보라) — 배경에서 차분하게 보이도록 투명도로 조절
const PALETTE = [
  WALK_BLUE,  // 브랜드 파랑 (#1F5BFF)
  '#00A84D',  // 2호선 초록
  '#E6186C',  // 8호선 분홍
  '#996CAC',  // 5호선 보라
  '#00A84D',  // 2호선 초록 (5번째 지렁이)
];

const BODY_OPACITY = 0.52;
const HEAD_OPACITY = 0.88;
const PIN_OPACITY = 0.90;
const PIN_LIFE_S = 1.55;
const PIN_IN_S = 0.22;
const PIN_OUT_S = 0.38;

let cachedData = null;

/** 위경도를 Web Mercator 투영 설정(proj)의 viewBox 픽셀 좌표 [x, y]로 변환한다. */
export function projectPoint(lat, lng, proj) {
  const mx0 = (proj.lng0 + 180) / 360;
  const s0 = Math.sin((proj.lat0 * Math.PI) / 180);
  const my0 = 0.5 - Math.log((1 + s0) / (1 - s0)) / (4 * Math.PI);
  const mx = (lng + 180) / 360;
  const s = Math.sin((lat * Math.PI) / 180);
  const my = 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
  const scale = 512 * (2 ** proj.z);
  return [(mx - mx0) * scale + proj.w * 0.5, (my - my0) * scale + proj.h * 0.5];
}

/** 2차원 점 배열의 누적 거리 배열과 총 길이를 계산한다. */
export function measurePath(pts) {
  const cum = new Float64Array(pts.length);
  for (let i = 1; i < pts.length; i += 1) {
    cum[i] = cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
  }
  return { cum, total: pts.length ? cum[pts.length - 1] : 0 };
}

function pointAt(pts, cum, dist) {
  const n = pts.length;
  if (!n) return [0, 0];
  if (dist <= 0) return pts[0];
  if (dist >= cum[n - 1]) return pts[n - 1];
  let lo = 0;
  let hi = n - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (cum[mid] <= dist) lo = mid; else hi = mid;
  }
  const seg = cum[hi] - cum[lo];
  const u = seg > 1e-6 ? (dist - cum[lo]) / seg : 0;
  return [
    pts[lo][0] + (pts[hi][0] - pts[lo][0]) * u,
    pts[lo][1] + (pts[hi][1] - pts[lo][1]) * u,
  ];
}

/**
 * 경로의 [d0, d1] 구간만 잘라 실선 SVG path 문자열과 머리 좌표를 돌려준다.
 * stroke-dasharray를 쓰지 않으므로 점선·파선이 생길 수 없다.
 */
export function slicePolyline(pts, cum, d0, d1) {
  const total = cum.length ? cum[cum.length - 1] : 0;
  const a = Math.max(0, Math.min(total, d0));
  const b = Math.max(0, Math.min(total, d1));
  if (b - a < 1.5 || pts.length < 2) return null;

  const start = pointAt(pts, cum, a);
  const end = pointAt(pts, cum, b);
  let d = `M${start[0].toFixed(1)},${start[1].toFixed(1)}`;
  for (let i = 1; i < pts.length - 1; i += 1) {
    const c = cum[i];
    if (c > a + 0.5 && c < b - 0.5) {
      d += `L${pts[i][0].toFixed(1)},${pts[i][1].toFixed(1)}`;
    }
  }
  d += `L${end[0].toFixed(1)},${end[1].toFixed(1)}`;
  return { d, head: end };
}

/** 다른 지렁이가 쓰고 있지 않은 다음 경로 인덱스를 고른다. */
export function nextRouteIndex(routeCount, currentIdx, busySet, cursor) {
  if (routeCount <= 0) return 0;
  for (let step = 0; step < routeCount; step += 1) {
    const idx = (cursor + step) % routeCount;
    if (idx !== currentIdx && !busySet.has(idx)) return idx;
  }
  return (currentIdx + 1) % routeCount;
}

function el(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
}

async function fetchData(signal) {
  if (cachedData) return cachedData;
  const res = await fetch(DATA_URL, { signal });
  if (!res.ok) throw new Error(`login-snakes HTTP ${res.status}`);
  const json = await res.json();
  cachedData = json;
  return json;
}

function projectDataset(raw, mode) {
  const proj = raw.proj[mode] || raw.proj.wide;
  const scaleRatio = proj.w / 1600;
  const routes = raw.routes.map((r) => {
    const pts = r.pts.map(([lat, lng]) => projectPoint(lat, lng, proj));
    const { cum, total } = measurePath(pts);
    const stops = (r.stops || []).map((s) => {
      const [x, y] = projectPoint(s.lat, s.lng, proj);
      return { x, y, dist: s.t * total, icon: s.icon };
    });
    return { id: r.id, pts, cum, total, stops };
  });
  const mainPts = ((raw.main && raw.main.pts) || []).map(([lat, lng]) => projectPoint(lat, lng, proj));
  const mainPins = ((raw.main && raw.main.pins) || []).map((p) => {
    const [x, y] = projectPoint(p.lat, p.lng, proj);
    return { x, y, r: (p.r || 34) * (mode === 'narrow' ? 0.88 : 1) };
  });
  return { proj, scaleRatio, routes, mainPts, mainPins };
}

/**
 * 로그인 왼쪽 지도 컨테이너(.lg-art)에 도로 동선 애니메이션을 붙인다.
 * 돌려주는 cleanup 함수를 부르면 RAF·이벤트·DOM을 모두 정리한다.
 */
export function mountLoginAnim(artEl) {
  if (!artEl || typeof window === 'undefined') return () => {};

  const mqDesktop = window.matchMedia('(min-width: 900px)');
  const mqWide = window.matchMedia('(min-width: 1200px)');
  const mqReduce = window.matchMedia('(prefers-reduced-motion: reduce)');

  let disposed = false;
  let rafId = 0;
  let lastTs = 0;
  let svg = null;
  let snakesG = null;
  let pinsG = null;
  let maskId = '';
  let rawData = null;
  let geom = null;
  let snakes = [];
  let activePins = [];
  let routeCursor = 0;
  let abortCtl = null;

  const isVisibleLayout = () => mqDesktop.matches && getComputedStyle(artEl).display !== 'none';
  const shouldRun = () => !disposed && !reduced() && isVisibleLayout();

  function stopLoop() {
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    lastTs = 0;
  }

  function clearDom() {
    if (svg && svg.parentNode) svg.parentNode.removeChild(svg);
    svg = null;
    snakesG = null;
    pinsG = null;
    snakes = [];
    activePins = [];
  }

  function buildScene() {
    clearDom();
    if (!rawData || !shouldRun()) return;
    const mode = mqWide.matches ? 'wide' : 'narrow';
    geom = projectDataset(rawData, mode);
    const { proj, routes, mainPts, mainPins } = geom;
    if (!routes.length) return;

    const narrow = mode === 'narrow';
    const strokeW = narrow ? 10 : 12;
    const headR = narrow ? 8 : 9.5;
    const snakeCount = narrow ? 4 : 5;
    const segBase = narrow ? 195 : 290;
    const speedBase = narrow ? 125 : 170;

    maskId = `lga-mask-${Math.random().toString(36).slice(2, 8)}`;
    svg = el('svg', {
      class: 'lga-svg',
      viewBox: `0 0 ${proj.w} ${proj.h}`,
      preserveAspectRatio: 'xMidYMid slice',
      'aria-hidden': 'true',
      focusable: 'false',
    });

    // 기존 메인 파란 동선과 핀 영역은 마스크로 비워 지렁이가 자연스럽게 그 뒤로 지나가게 한다
    const defs = el('defs');
    const mask = el('mask', { id: maskId, maskUnits: 'userSpaceOnUse', x: 0, y: 0, width: proj.w, height: proj.h });
    mask.appendChild(el('rect', { x: 0, y: 0, width: proj.w, height: proj.h, fill: '#ffffff' }));
    if (mainPts.length >= 2) {
      const md = mainPts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('');
      mask.appendChild(el('path', {
        d: md,
        fill: 'none',
        stroke: '#000000',
        'stroke-width': narrow ? 22 : 26,
        'stroke-linecap': 'round',
        'stroke-linejoin': 'round',
      }));
    }
    for (const mp of mainPins) {
      mask.appendChild(el('circle', { cx: mp.x.toFixed(1), cy: mp.y.toFixed(1), r: mp.r.toFixed(1), fill: '#000000' }));
    }
    defs.appendChild(mask);
    svg.appendChild(defs);

    snakesG = el('g', { class: 'lga-snakes', mask: `url(#${maskId})` });
    pinsG = el('g', { class: 'lga-pins', mask: `url(#${maskId})` });
    svg.appendChild(snakesG);
    svg.appendChild(pinsG);

    // <picture> 바로 뒤에 끼워 라벨(.lg-cap)·탑승권(.lg-tk) 아래층에 놓는다
    const pic = artEl.querySelector('.lg-map-pic');
    if (pic && pic.nextSibling) artEl.insertBefore(svg, pic.nextSibling);
    else artEl.prepend(svg);

    const phases = [0.16, 0.28, 0.46, 0.22, 0.58];
    const initRoutes = [0, 1, 3, 5, 7];
    const speeds = [1.0, 0.90, 1.10, 0.95, 1.05];
    const segMult = [1.0, 0.92, 1.06, 0.96, 1.02];

    routeCursor = 2;
    snakes = [];
    for (let i = 0; i < snakeCount; i += 1) {
      const rIdx = initRoutes[i] % routes.length;
      const route = routes[rIdx];
      const color = PALETTE[i % PALETTE.length];
      const segLen = Math.min(segBase * segMult[i], Math.max(90, route.total * 0.34));
      const body = el('path', { class: 'lga-body', stroke: color, 'stroke-width': strokeW, opacity: 0 });
      const head = el('circle', { class: 'lga-head', r: headR, fill: color, opacity: 0 });
      snakesG.appendChild(body);
      snakesG.appendChild(head);

      const startDist = (route.total + segLen) * phases[i];
      const triggered = new Set();
      // 초기 배치 시 이미 지나친 가게는 바로 띄우지 않는다
      route.stops.forEach((st, si) => { if (st.dist <= startDist) triggered.add(si); });

      snakes.push({
        routeIdx: rIdx,
        color,
        segLen,
        speed: speedBase * speeds[i],
        dist: startDist,
        wait: 0,
        body,
        head,
        triggered,
      });
    }
    activePins = [];
  }

  function spawnPin(stop, color) {
    if (!pinsG || !geom) return;
    // 같은 지점에 이미 떠 있으면 중복 생성하지 않는다
    if (activePins.some((p) => Math.hypot(p.x - stop.x, p.y - stop.y) < 30)) return;
    const narrow = geom.proj.w < 1200;
    const r = narrow ? 18 : 22;
    const ico = narrow ? 18 : 22;
    const g = el('g', {
      class: 'lga-pin',
      transform: `translate(${stop.x.toFixed(1)},${stop.y.toFixed(1)}) scale(0.5)`,
      opacity: 0,
    });
    g.appendChild(el('circle', { class: 'lga-pin-bg', cx: 0, cy: 0, r, fill: color }));
    g.appendChild(el('image', {
      href: `assets/icons/pin-${stop.icon}.svg`,
      x: (-ico / 2).toFixed(1),
      y: (-ico / 2).toFixed(1),
      width: ico,
      height: ico,
    }));
    pinsG.appendChild(g);
    activePins.push({ x: stop.x, y: stop.y, age: 0, el: g });
  }

  function step(ts) {
    rafId = 0;
    if (!shouldRun() || document.hidden || !geom) return;

    const dt = lastTs ? Math.min(0.05, Math.max(0, (ts - lastTs) / 1000)) : 0.016;
    lastTs = ts;

    const routes = geom.routes;
    const busy = new Set(snakes.map((s) => s.routeIdx));

    for (let i = 0; i < snakes.length; i += 1) {
      const s = snakes[i];
      if (s.wait > 0) {
        s.wait -= dt;
        if (s.wait <= 0) {
          busy.delete(s.routeIdx);
          routeCursor = (routeCursor + 1) % routes.length;
          const nextIdx = nextRouteIndex(routes.length, s.routeIdx, busy, routeCursor);
          s.routeIdx = nextIdx;
          busy.add(nextIdx);
          const nr = routes[nextIdx];
          const base = geom.proj.w < 1200 ? 185 : 275;
          s.segLen = Math.min(base, Math.max(90, nr.total * 0.34));
          s.dist = 0;
          s.triggered.clear();
        }
        continue;
      }

      const route = routes[s.routeIdx];
      s.dist += s.speed * dt;
      const endDist = route.total + s.segLen;

      // 가게 지점을 머리가 지나칠 때 아이콘 핀을 짧게 띄운다
      for (let si = 0; si < route.stops.length; si += 1) {
        if (!s.triggered.has(si) && s.dist >= route.stops[si].dist) {
          s.triggered.add(si);
          spawnPin(route.stops[si], s.color);
        }
      }

      if (s.dist >= endDist) {
        s.body.setAttribute('opacity', '0');
        s.head.setAttribute('opacity', '0');
        s.wait = 0.45 + (i % 3) * 0.25;
        continue;
      }

      const slice = slicePolyline(route.pts, route.cum, s.dist - s.segLen, s.dist);
      if (!slice) {
        s.body.setAttribute('opacity', '0');
        s.head.setAttribute('opacity', '0');
        continue;
      }

      const fadeIn = Math.min(1, s.dist / 55);
      const fadeOut = Math.min(1, (endDist - s.dist) / 65);
      const k = Math.max(0, Math.min(fadeIn, fadeOut));
      const headVis = s.dist <= route.total ? fadeIn : Math.max(0, 1 - (s.dist - route.total) / 55);

      s.body.setAttribute('d', slice.d);
      s.body.setAttribute('opacity', (BODY_OPACITY * k).toFixed(3));
      s.head.setAttribute('cx', slice.head[0].toFixed(1));
      s.head.setAttribute('cy', slice.head[1].toFixed(1));
      s.head.setAttribute('opacity', (HEAD_OPACITY * headVis).toFixed(3));
    }

    // 가게 아이콘 핀 수명 갱신(톡 나타나고 잠깐 머문 뒤 부드럽게 사라짐)
    for (let i = activePins.length - 1; i >= 0; i -= 1) {
      const p = activePins[i];
      p.age += dt;
      if (p.age >= PIN_LIFE_S) {
        if (p.el.parentNode) p.el.parentNode.removeChild(p.el);
        activePins.splice(i, 1);
        continue;
      }
      let scale = 1;
      let op = PIN_OPACITY;
      if (p.age < PIN_IN_S) {
        const u = p.age / PIN_IN_S;
        const ease = 1 - (1 - u) ** 3;
        scale = 0.55 + 0.45 * ease;
        op = PIN_OPACITY * ease;
      } else if (p.age > PIN_LIFE_S - PIN_OUT_S) {
        const u = (PIN_LIFE_S - p.age) / PIN_OUT_S;
        const ease = u * u;
        scale = 0.72 + 0.28 * ease;
        op = PIN_OPACITY * ease;
      }
      p.el.setAttribute('transform', `translate(${p.x.toFixed(1)},${p.y.toFixed(1)}) scale(${scale.toFixed(3)})`);
      p.el.setAttribute('opacity', op.toFixed(3));
    }

    rafId = requestAnimationFrame(step);
  }

  function startLoop() {
    if (rafId || document.hidden || !shouldRun() || !svg) return;
    lastTs = 0;
    rafId = requestAnimationFrame(step);
  }

  async function sync() {
    stopLoop();
    if (!shouldRun()) {
      clearDom();
      return;
    }
    loadStyle('css/login-anim.css');
    if (!rawData) {
      if (abortCtl) abortCtl.abort();
      abortCtl = new AbortController();
      try {
        rawData = await fetchData(abortCtl.signal);
      } catch (_) {
        return;
      }
      if (disposed || !shouldRun()) return;
    }
    buildScene();
    startLoop();
  }

  const onVis = () => {
    if (document.hidden) stopLoop();
    else startLoop();
  };
  const onMq = () => { sync(); };

  document.addEventListener('visibilitychange', onVis);
  mqDesktop.addEventListener('change', onMq);
  mqWide.addEventListener('change', onMq);
  mqReduce.addEventListener('change', onMq);

  sync();

  return () => {
    disposed = true;
    stopLoop();
    if (abortCtl) abortCtl.abort();
    document.removeEventListener('visibilitychange', onVis);
    mqDesktop.removeEventListener('change', onMq);
    mqWide.removeEventListener('change', onMq);
    mqReduce.removeEventListener('change', onMq);
    clearDom();
  };
}
