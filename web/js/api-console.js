// Console data layer (W2). Self-contained on purpose: it does not import W1's api.js, so the console keeps working
// while the consumer app is being rebuilt.
//
// Every call resolves to an envelope instead of bare data:
//   { data, via: 'live' | 'mock' | 'fallback', status, reason, path }
//   live      = the real server answered
//   mock      = ?mock=1 — read from web/mock/console/*.json
//   fallback  = the server had no such route (404), was unreachable or failed (5xx), so the mock was used instead
// The UI turns `via` into a provenance chip, so a mocked number is never shown as a live one.

export const MOCK = new URLSearchParams(location.search).get('mock') === '1';
const MOCK_DIR = 'mock/console/';

export class ConsoleApiError extends Error {
  constructor(message, { status = 0, kind = 'http', path = '' } = {}) {
    super(message);
    this.status = status;
    this.kind = kind;
    this.path = path;
  }
}

const cache = new Map(); // key -> Promise<envelope>
const json = (s) => { try { return JSON.parse(s); } catch (_) { return undefined; } };

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** POST endpoints are rate-limited per IP: on 429 wait (Retry-After or backoff) and try again, twice at most. */
async function http(method, path, body, timeout = 30000, attempt = 0) {
  try {
    return await http1(method, path, body, timeout);
  } catch (e) {
    if (e.status === 429 && attempt < 2) {
      await sleep(e.retryAfter ? Math.min(8000, e.retryAfter * 1000) : 1200 * (attempt + 1));
      return http(method, path, body, timeout, attempt + 1);
    }
    throw e;
  }
}

async function http1(method, path, body, timeout) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeout);
  const init = { method, headers: { Accept: 'application/json' }, signal: ctrl.signal };
  if (body !== undefined) { init.body = JSON.stringify(body); init.headers['Content-Type'] = 'application/json'; }
  let res;
  try {
    res = await fetch(path, init);
  } catch (e) {
    clearTimeout(timer);
    throw new ConsoleApiError(e && e.name === 'AbortError' ? '응답 시간이 지났습니다' : '서버에 연결하지 못했습니다', { kind: e && e.name === 'AbortError' ? 'timeout' : 'network', path });
  }
  clearTimeout(timer);
  const text = await res.text();
  const data = text ? json(text) : null;
  if (!res.ok) {
    const msg = (data && (data.error || (typeof data.detail === 'string' && data.detail))) || `HTTP ${res.status}`;
    const err = new ConsoleApiError(String(msg), { status: res.status, kind: 'http', path });
    const ra = Number(res.headers.get('Retry-After'));
    if (Number.isFinite(ra) && ra > 0) err.retryAfter = ra;
    throw err;
  }
  if (data === undefined) throw new ConsoleApiError('JSON이 아닌 응답입니다', { status: res.status, kind: 'parse', path });
  return data;
}

// ------------------------------------------------------------------ mock routing
// Each rule returns candidate mock file names (first that exists wins).
const RULES = [
  ['GET', /^\/api\/linger$/, () => ['linger']],
  ['GET', /^\/api\/linger\/([^/]+)$/, (m) => [`linger-${m[1]}`, 'linger-POI109']],
  ['GET', /^\/api\/frontier$/, (m, q) => [`frontier-${q.get('area') || 'jamsil'}`, 'frontier-jamsil']],
  ['GET', /^\/api\/alleys$/, (m, q) => [`alleys-${q.get('area') || 'jamsil'}`, 'alleys-jamsil']],
  ['GET', /^\/api\/places$/, (m, q) => [`places-${q.get('area') || 'jamsil'}`, 'places-jamsil']],
  ['GET', /^\/api\/events$/, (m, q) => [`events-${q.get('area') || 'jamsil'}`, 'events-jamsil']],
  ['GET', /^\/api\/trash-hotspots$/, (m, q) => [`trash-${q.get('area') || 'jamsil'}`, 'trash-jamsil']],
  ['GET', /^\/api\/externality$/, (m, q) => [`externality-${q.get('area') || 'jamsil'}`, 'externality-jamsil']],
  ['GET', /^\/api\/external\/buzz$/, (m, q) => [`buzz-${q.get('area') || 'jamsil'}`, 'buzz-jamsil']],
  ['GET', /^\/api\/external\/weather$/, (m, q) => [`weather-${q.get('area') || 'jamsil'}`, 'weather-jamsil']],
  ['GET', /^\/api\/external\/crowd$/, (m, q) => [`crowd-${q.get('area') || 'jamsil'}`, 'crowd-jamsil']],
  ['GET', /^\/api\/external\/subway$/, () => ['subway']],
  ['GET', /^\/api\/external\/status$/, () => ['external-status']],
  ['GET', /^\/api\/realtime\/([^/]+)$/, (m) => [`realtime-${m[1]}`, 'realtime-default']],
  ['GET', /^\/api\/models$/, () => ['models']],
  ['GET', /^\/api\/dissolve-sim$/, () => ['dissolve-sim']],
  ['GET', /^\/api\/sources$/, () => ['sources']],
  ['POST', /^\/api\/simulate$/, (m, q, b) => [`simulate-${(b && b.event_id) || 'ev-002'}`, 'simulate-ev-002']],
  ['POST', /^\/api\/bench$/, (m, q, b) => [`bench-${(b && b.area) || 'jamsil'}`, 'bench-jamsil']],
  ['GET', /^\/fixture\/adoption$/, (m, q) => [`adoption-${q.get('event_id') || 'ev-002'}`, 'adoption-ev-002']],
  ['POST', /^\/api\/exit-waves$/, (m, q, b) => [`exit-waves-${(b && b.venue_code) || 'POI109'}`, 'exit-waves-POI109']],
];

function mockNames(method, path, body) {
  const url = new URL(path, location.origin);
  for (const [m, re, fn] of RULES) {
    if (m !== method) continue;
    const hit = url.pathname.match(re);
    if (hit) return fn(hit, url.searchParams, body);
  }
  return [];
}

const mockFile = new Map();
function loadMockFile(name) {
  if (!mockFile.has(name)) {
    const p = http('GET', `${MOCK_DIR}${name}.json`, undefined, 15000);
    mockFile.set(name, p);
    p.catch(() => mockFile.delete(name));
  }
  return mockFile.get(name);
}

// index.json lists the mock files, so a missing one is skipped instead of producing a 404 in the console.
let mockIndex = null;
function loadIndex() {
  if (!mockIndex) mockIndex = http('GET', `${MOCK_DIR}index.json`, undefined, 8000).then((d) => new Set((d && d.files) || [])).catch(() => null);
  return mockIndex;
}

async function fromMock(method, path, body) {
  const idx = await loadIndex();
  const all = mockNames(method, path, body);
  const names = idx ? all.filter((n) => idx.has(n)) : all;
  let last = null;
  for (const n of names) {
    try {
      const data = await loadMockFile(n);
      return { data: structuredCloneSafe(data), file: n, exact: n === all[0] };
    } catch (e) { last = e; }
  }
  throw new ConsoleApiError(`목 데이터가 없는 경로입니다: ${method} ${new URL(path, location.origin).pathname}`, { status: 404, kind: 'mock', path: last ? last.path : path });
}

function structuredCloneSafe(v) {
  try { return typeof structuredClone === 'function' ? structuredClone(v) : JSON.parse(JSON.stringify(v)); } catch (_) { return v; }
}

const FALLBACK_STATUS = new Set([404, 405, 501, 502, 503, 504]);

async function call(method, path, body, { fresh = false } = {}) {
  const key = `${MOCK ? 'm' : 'l'}|${method}|${path}|${body === undefined ? '' : JSON.stringify(body)}`;
  if (!fresh && cache.has(key)) return cache.get(key);
  const p = (async () => {
    if (MOCK) {
      const m = await fromMock(method, path, body);
      return { data: m.data, via: 'mock', status: 200, reason: m.exact ? null : '요청 조건과 다른 목 파일', file: m.file, path };
    }
    try {
      const data = await http(method, path, body);
      return { data, via: 'live', status: 200, reason: null, path };
    } catch (err) {
      const canFallback = err.kind === 'network' || err.kind === 'timeout' || FALLBACK_STATUS.has(err.status);
      if (!canFallback) throw err;
      try {
        const m = await fromMock(method, path, body);
        const reason = err.status === 404 ? '서버에 아직 없는 경로' : err.kind === 'network' ? '서버 연결 안 됨' : err.kind === 'timeout' ? '서버 응답 지연' : `서버 오류 ${err.status}`;
        return { data: m.data, via: 'fallback', status: err.status, reason, file: m.file, path };
      } catch (_) {
        throw err;
      }
    }
  })();
  cache.set(key, p);
  p.catch(() => cache.delete(key));
  return p;
}

export const capi = {
  get: (path, opts) => call('GET', path, undefined, opts),
  post: (path, body, opts) => call('POST', path, body, opts),
  /** Precomputed engine output with no server route yet: always read from mock/console, labelled as such. */
  fixture: (path, reason) => {
    const key = `f|GET|${path}`;
    if (!cache.has(key)) {
      const p = fromMock('GET', path).then((m) => ({ data: m.data, via: MOCK ? 'mock' : 'fallback', status: 200, reason: reason || '서버 경로 없음', file: m.file, path }));
      cache.set(key, p);
      p.catch(() => cache.delete(key));
    }
    return cache.get(key);
  },
};

/** Everything fetched so far, for the "데이터 연결 상태" table in 모델·데이터. */
export async function ledger() {
  const out = [];
  for (const [key, p] of cache) {
    const [, method, path] = key.split('|');
    try {
      const env = await p;
      out.push({ method, path, via: env.via, reason: env.reason, file: env.file || null });
    } catch (e) {
      out.push({ method, path, via: 'error', reason: e.message, file: null });
    }
  }
  return out;
}

/** The URL of this page with mock mode on/off, keeping the hash. */
export function mockHref(on) {
  const u = new URL(location.href);
  if (on) u.searchParams.set('mock', '1'); else u.searchParams.delete('mock');
  return `${u.pathname}${u.search}${u.hash}`;
}
