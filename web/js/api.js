// Same-origin API client. `?mock=1` swaps every call for web/mock/*.json (SPEC §6).
// Optional endpoints (/api/route, /api/concierge, /api/plogging/verify-ai, /api/external/*) are detected
// once from /openapi.json so a missing one is skipped quietly instead of logging 404s.
import { t } from './i18n.js';
import { recentViews } from './recent.js';
import { noteLearned } from './taste.js';

const params = new URLSearchParams(location.search);
export const MOCK = params.get('mock') === '1';

export class ApiError extends Error {
  constructor(message, { status = 0, detail = null, kind = 'http', code = null } = {}) {
    super(message);
    this.status = status;
    this.code = code; // contracts/api.md error code (no_session, not_found, plan_expired, ...)
    this.detail = detail;
    this.kind = kind; // http | network | timeout | parse | missing
  }
}

const CACHEABLE = new Set(['/api/external/events', '/api/areas', '/api/alleys', '/api/events', '/api/models', '/api/sources', '/api/places', '/api/trash-hotspots', '/api/external/weather', '/api/external/subway']);
const cache = new Map();

async function http(method, path, { body, form, headers, timeout = 30000 } = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeout);
  const init = { method, headers: { Accept: 'application/json', ...(headers || {}) }, signal: ctrl.signal };
  if (form) init.body = form;
  else if (body !== undefined) { init.body = JSON.stringify(body); init.headers['Content-Type'] = 'application/json'; }
  let res;
  try {
    res = await fetch(path, init);
  } catch (e) {
    clearTimeout(timer);
    if (e.name === 'AbortError') throw new ApiError(t('common.timeout'), { kind: 'timeout' });
    throw new ApiError(t('common.netError'), { kind: 'network', detail: String(e.message || e) });
  }
  clearTimeout(timer);
  let data = null;
  const text = await res.text();
  if (text) {
    try { data = JSON.parse(text); } catch (_) {
      if (res.ok) throw new ApiError(t('common.error'), { status: res.status, kind: 'parse', detail: '응답이 JSON이 아닙니다.' });
    }
  }
  if (!res.ok) {
    // contracts/api.md: {"error": "<한국어>", "detail": {"code": "<영문 코드>", ...}}; older routes may send {"detail": "..."}
    const msg = (data && (data.error || (typeof data.detail === 'string' && data.detail))) || `${t('common.error')} (HTTP ${res.status})`;
    const code = data && data.detail && typeof data.detail === 'object' && typeof data.detail.code === 'string' ? data.detail.code : null;
    throw new ApiError(msg, { status: res.status, detail: data && data.detail, kind: 'http', code });
  }
  return data;
}

// ------------------------------------------------------------------ capability detection
let capsPromise = null;
/** Set of API paths the server exposes (from /openapi.json), or null when unknown. */
export function capabilities() {
  if (MOCK) return Promise.resolve(new Set(['/api/concierge', '/api/plogging/verify-ai', '/api/external/weather', '/api/external/subway', '/api/external/events']));
  if (!capsPromise) {
    capsPromise = fetch('/openapi.json', { headers: { Accept: 'application/json' } })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => (d && d.paths ? new Set(Object.keys(d.paths)) : null))
      .catch(() => null);
  }
  return capsPromise;
}
/** true / false, or `fallback` when the server does not publish its paths. */
export async function hasEndpoint(path, fallback = true) {
  const caps = await capabilities();
  return caps ? caps.has(path) : fallback;
}

// ------------------------------------------------------------------ mock layer
const MOCK_FILES = [
  ['GET', /^\/api\/health$/, 'health.json'],
  ['GET', /^\/api\/areas$/, 'areas.json'],
  ['GET', /^\/api\/places$/, 'places.json'],
  ['GET', /^\/api\/alleys$/, 'alleys.json'],
  ['GET', /^\/api\/events$/, 'events.json'],
  ['GET', /^\/api\/trash-hotspots$/, 'trash-hotspots.json'],
  ['GET', /^\/api\/realtime\/[^/]+$/, 'realtime.json'],
  ['GET', /^\/api\/models$/, 'models.json'],
  ['GET', /^\/api\/sources$/, 'sources.json'],
  ['GET', /^\/api\/external\/weather$/, 'weather.json'],
  ['GET', /^\/api\/external\/subway$/, 'subway.json'],
  ['GET', /^\/api\/external\/events$/, 'events-external.json'],
  ['POST', /^\/api\/parse$/, 'parse-examples.json'],
  ['POST', /^\/api\/plan$/, 'plan'],
  ['POST', /^\/api\/simulate$/, 'simulate.json'],
  ['POST', /^\/api\/run-course$/, 'run-course.json'],
  ['POST', /^\/api\/plogging\/verify$/, 'plogging-verify.json'],
  ['POST', /^\/api\/plogging\/verify-ai$/, 'plogging-verify.json'],
  ['POST', /^\/api\/concierge$/, 'concierge.json'],
];

const delay = (ms) => new Promise((r) => setTimeout(r, ms));
const getMock = (file) => http('GET', `mock/${file}`);

/** Booking API answered in the browser (fake-server.js). Resolves to undefined for paths it does not own. */
async function fakeCall(method, fullPath, body) {
  const { fakeServer } = await import('./fake-server.js');
  try {
    return await fakeServer(method, fullPath, body);
  } catch (e) {
    if (e instanceof Error) throw e;
    const { status, code, message, ...rest } = e;
    throw new ApiError(message, { status, code, detail: { code, ...rest } });
  }
}

async function mockCall(method, fullPath, body) {
  const faked = await fakeCall(method, fullPath, body);
  if (faked !== undefined) return faked;
  const url = new URL(fullPath, location.origin);
  const path = url.pathname;
  const hit = MOCK_FILES.find(([m, re]) => m === method && re.test(path));
  await delay(200 + Math.random() * 250);
  if (!hit) throw new ApiError(`목 데이터에 없는 경로예요: ${method} ${path}`, { status: 404, kind: 'missing' });
  const file = hit[2];
  const area = url.searchParams.get('area');
  const byArea = (rows) => (area ? rows.filter((r) => !r.area || r.area === area) : rows);

  switch (file) {
    case 'places.json':
    case 'alleys.json':
    case 'events.json':
      return byArea(await getMock(file));
    case 'realtime.json': {
      const data = await getMock(file);
      const code = decodeURIComponent(path.split('/').pop());
      if (data[code]) return data[code];
      return { code, level: '보통', index: 0.5, simulated: true, forecast: [], message: '목 데이터에 없는 거점이라 기본값을 보여 줘요.' };
    }
    case 'subway.json': {
      const data = await getMock(file);
      const st = String(url.searchParams.get('station') || '').replace(/역$/, '');
      if (data[st]) return data[st];
      throw new ApiError('목 데이터에 없는 역이에요.', { status: 404 });
    }
    case 'parse-examples.json':
      return mockParse(body && body.text, await getMock(file));
    case 'plan':
      return mockPlan(body);
    case 'concierge.json':
      return mockConcierge(body, await getMock(file));
    case 'simulate.json':
      return mockSimulate(body, await getMock(file));
    case 'plogging-verify.json': {
      const data = await getMock(file);
      return path.endsWith('verify-ai') ? { ...data, fallback: true, fallback_reason: 'no_key', agreement: 'rule_only' } : data;
    }
    default:
      return getMock(file);
  }
}

/** Exact sentences come from live /api/parse captures; anything else gets a rough keyword parse. */
function mockParse(text, examples) {
  const s = String(text || '').trim();
  if (examples[s]) return JSON.parse(JSON.stringify(examples[s]));
  const base = JSON.parse(JSON.stringify(Object.values(examples)[0]));
  const req = { ...base, parsed: { parser: 'mock-keywords', llm: false } };
  if (/플로깅|러닝|달리|조깅|\brun/i.test(s)) req.mode = 'running';
  else if (/외국인|foreign|tourist|visitor/i.test(s)) req.mode = 'foreign';
  else if (/콘서트|공연|경기|야구|축구|concert|game/i.test(s)) req.mode = 'event';
  else req.mode = 'daily';
  const words = { 혼자: 1, 둘이: 2, 셋이: 3, 넷이: 4 };
  for (const [w, n] of Object.entries(words)) if (s.includes(w)) req.party_size = n;
  const pm = s.match(/(\d+)\s*명/);
  if (pm) req.party_size = Number(pm[1]);
  const bm = s.match(/(\d+(?:\.\d+)?)\s*만\s*원/);
  if (bm) req.budget_per_person = Math.round(Number(bm[1]) * 10000);
  const hm = s.match(/(\d+(?:\.\d+)?)\s*시간/);
  if (hm) req.duration_min = Math.round(Number(hm[1]) * 60);
  if (req.mode !== 'event') req.event_id = null;
  if (!/마곡|강서/.test(s)) { req.home = null; req.home_name = null; }
  req.lang = req.mode === 'foreign' ? 'en' : 'ko';
  return req;
}

async function mockPlan(body) {
  const req = body || {};
  const mode = ['event', 'running', 'foreign', 'daily'].includes(req.mode) ? req.mode : 'event';
  const g = req.gender === 'F' ? '-f' : req.gender === 'M' ? '-m' : '';
  const hasGender = mode === 'event' || mode === 'running';
  let data;
  try { data = await getMock(`plan-${mode}${hasGender ? g : ''}.json`); } catch (_) { data = await getMock(`plan-${mode}.json`); }
  return { plan_id: 'p_mock', request: { ...data.request, ...req }, packages: data.packages };
}

async function mockConcierge(body, data) {
  const msgs = (body && body.messages) || [];
  const last = msgs.length ? String(msgs[msgs.length - 1].content || '') : '';
  const turn = msgs.filter((m) => m.role === 'user').length;
  if (turn <= 1 && /콘서트|공연|마곡|잠실/.test(last)) return data;
  const req = mockParse(last, await getMock('parse-examples.json'));
  const plan = await mockPlan(req);
  const en = body && body.lang === 'en';
  const lines = plan.packages.slice(0, 3).map((p, i) => `${i + 1}) ${p.title} — ${en ? 'per person' : '1인'} ${p.price.package_total.toLocaleString('ko-KR')}${en ? ' KRW' : '원'} (${en ? 'list' : '단품 합계'} ${p.price.list_total.toLocaleString('ko-KR')}${en ? ' KRW' : '원'})`);
  return {
    ...data,
    reply: `${en ? 'Here is what I found for that request.' : '말씀하신 조건으로 찾아봤어요.'}\n${lines.join('\n')}`,
    packages: plan.packages,
    request: plan.request,
    tool_calls: [
      { name: 'parse_request', input_summary: `text=${last.slice(0, 60)}`, ok: true, ms: 0 },
      { name: 'plan_packages', input_summary: `area=jamsil, mode=${plan.request.mode}, party_size=${plan.request.party_size}`, ok: true, ms: 96 },
    ],
  };
}

function mockSimulate(body, data) {
  const n = Number(body && body.n_users) || data.n_users || 500;
  const f = n / (data.n_users || 500);
  if (f === 1) return { ...data, event_id: (body && body.event_id) || data.event_id };
  const scale = (m) => ({
    ...m,
    anchor_peak: Math.round(m.anchor_peak * f),
    station_peak_15min: Math.round(m.station_peak_15min * f),
    alley_visits: Object.fromEntries(Object.entries(m.alley_visits).map(([k, v]) => [k, Math.round(v * f)])),
    timeline: m.timeline.map((p) => ({ t: p.t, anchor: Math.round(p.anchor * f), alleys: Math.round(p.alleys * f), station: Math.round(p.station * f) })),
  });
  return { ...data, n_users: n, event_id: (body && body.event_id) || data.event_id, baseline: scale(data.baseline), nchalo: scale(data.nchalo) };
}

// ------------------------------------------------------------------ public
async function call(method, path, opts = {}) {
  const key = path.split('?')[0];
  const cacheKey = `${MOCK ? 'm' : 'r'}:${path}`;
  if (method === 'GET' && CACHEABLE.has(key) && cache.has(cacheKey)) return cache.get(cacheKey);
  if (method === 'POST' && key === '/api/plan' && opts.body && !opts.body.recent_views) {
    const rv = recentViews(); // 최근 본 코스(#354): 서버 취향 순위가 쓰면 비슷한 코스가 앞으로 온다
    if (rv) opts = { ...opts, body: { ...opts.body, recent_views: rv } };
  }
  let p = MOCK ? mockCall(method, path, opts.body) : http(method, path, opts);
  // a booking needs the plan a package came from, so each package carries its plan_id (and the learned-preference note, #164) wherever it is kept
  if (method === 'POST' && key === '/api/plan') p = p.then((res) => { if (res && res.plan_id) (res.packages || []).forEach((x) => { x.plan_id = res.plan_id; x.preference = res.preference || null; }); return res; });
  // 배운 기록이 있는 일행인지 기억해 둔다: 다음 파도 로딩의 "취향으로 순서 정하는 중" 줄은 이때만(#368)
  if (method === 'POST' && (key === '/api/plan' || key === '/api/concierge')) p = p.then((res) => { if (res && res.preference) noteLearned(res.preference); return res; });
  if (method === 'GET' && CACHEABLE.has(key)) {
    cache.set(cacheKey, p);
    p.catch(() => cache.delete(cacheKey));
  }
  return p;
}

/** Call an optional endpoint only if the server has it; otherwise resolve to null. */
async function optional(method, path, body) {
  const key = path.split('?')[0];
  if (!(await hasEndpoint(key, true))) return null;
  return call(method, path, { body });
}

/** A demo event made by the organizer's 시연 초기화 (id demo-MMDD). Only /api/events lists it, at the top. */
export const isDemoEvent = (e) => !!e && (e.is_demo === true || e.source === 'demo');

/**
 * Events for the pickers: the KOPIS / Seoul-culture list when the server has it (else /api/events), with the
 * demo event(s) from /api/events put first, since the external list never has them (#54).
 * No area = all of Seoul (#308): the server returns every area it knows; sample events from areas the external
 * list did not cover are kept, so Mapo·Yeouido shows stay pickable even while the external list is one area.
 */
async function events(area) {
  const q = area ? `?area=${encodeURIComponent(area)}` : '';
  const [ext, own] = await Promise.all([
    optional('GET', `/api/external/events${q}`).catch(() => null),
    call('GET', `/api/events${q}`).catch(() => null),
  ]);
  const local = Array.isArray(own) ? own : [];
  const extList = ext && Array.isArray(ext.events) && ext.events.length ? ext.events : null;
  const extAreas = new Set((extList || []).map((e) => e.area));
  const base = extList ? [...extList, ...local.filter((e) => !isDemoEvent(e) && !extAreas.has(e.area))] : local;
  const demos = local.filter(isDemoEvent);
  return [...demos, ...base.filter((e) => !demos.some((d) => d.id === e.id))];
}

const routeCache = new Map();
/** 길 따라 받은 진짜 선인가(서버가 직선 근사 fallback·approximate 로 답한 것은 아니다). */
export const goodRoute = (r) => !!r && Array.isArray(r.line) && r.line.length > 1 && r.fallback !== true && r.approximate !== true;
/**
 * Real walking/bike/car route between two points via POST /api/route {area, a, b, mode} -> {line, distance_km, minutes, ...}.
 * mode: walk|night_safe|run, car(택시, #404). Resolves to null when the endpoint does not exist or fails, so the map can draw a straight line.
 * 못 받은 것·서버가 직선 근사로 답한 것은 기억하지 않는다(외부 라우터가 잠깐 실패해도 다음 요청에서 다시 받는다, #404).
 */
function route(area, a, b, mode = 'walk') {
  const k = `${area}|${a.lat.toFixed(5)},${a.lng.toFixed(5)}|${b.lat.toFixed(5)},${b.lng.toFixed(5)}|${mode}`;
  if (routeCache.has(k)) return routeCache.get(k);
  // 임시 지역(g_…)도 그대로 묻는다: 서버가 그 지역의 로컬 보행망(없으면 외부 라우터)으로 길을 찾는다(서버 #377·#404)
  const p = (MOCK ? Promise.resolve(null) : optional('POST', '/api/route', { area, a: { lat: a.lat, lng: a.lng }, b: { lat: b.lat, lng: b.lng }, mode }))
    .then((r) => (r && Array.isArray(r.line) && r.line.length > 1 ? r : null))
    .catch(() => null)
    .then((r) => { if (!goodRoute(r)) routeCache.delete(k); return r; });
  routeCache.set(k, p);
  return p;
}

/** 외부 라우터가 잠깐 실패했을 때 물러서며(4초, 12초, 30초 뒤) 다시 묻는다. 서버 캐시를 거치므로 공개 서버에는 부담이 없다. 진짜 선이 오면 그것, 끝내 못 받으면 null. alive()가 false 면 그만둔다. */
const RETRY_MS = [4000, 12000, 30000];
async function routeRetry(area, a, b, mode = 'walk', { alive = () => true, delays = RETRY_MS } = {}) {
  if (MOCK) return null;
  for (const ms of delays) {
    await new Promise((ok) => setTimeout(ok, ms));
    if (!alive()) return null;
    const r = await route(area, a, b, mode);
    if (goodRoute(r)) return r;
  }
  return null;
}

export const api = {
  get: (path) => call('GET', path),
  post: (path, body, headers) => call('POST', path, { body, headers }),
  upload: (path, form) => (MOCK ? mockCall('POST', path, null) : http('POST', path, { form, timeout: 45000 })),
  optional,
  events,
  route,
  routeRetry,
  /** The in-browser booking API, for a live server that has no booking routes yet. */
  fake: async (method, path, body) => {
    const r = await fakeCall(method, path, body);
    if (r === undefined) throw new ApiError(`${t('common.error')} (${method} ${path})`, { status: 404, kind: 'missing' });
    return r;
  },
};

/** URL of this page with mock mode switched on or off, keeping the current hash. */
export function mockHref(on) {
  const u = new URL(location.href);
  if (on) u.searchParams.set('mock', '1'); else u.searchParams.delete('mock');
  return `${u.pathname}${u.search}${u.hash}`;
}
