// Shape normalisers: one place that knows how each endpoint may answer, so sections tolerate missing or renamed
// fields (missing -> null, the section hides that element). Also per-area defaults for the sample events.
import { capi, MOCK } from '../../api-console.js';
import { isNum } from './shared.js';

export const AREA_DEFAULTS = {
  jamsil: { event: 'ev-002', venue: 'POI109', station: '종합운동장' },
  mapo: { event: 'ev-101', venue: 'POI106', station: '월드컵경기장' },
  yeouido: { event: 'ev-201', venue: 'POI105', station: '여의나루' },
};
export const LINGER_VENUES = ['POI109', 'POI106', 'POI127', 'POI105'];

// ------------------------------------------------------------------ fetchers (cached in api-console)
export const getLinger = () => capi.get('/api/linger');
export const getVenue = (code, year) => capi.get(`/api/linger/${encodeURIComponent(code)}${year ? `?year=${encodeURIComponent(year)}` : ''}`);
export const getFrontier = (area) => capi.get(`/api/frontier?area=${encodeURIComponent(area)}`);
export const getAlleys = (area) => capi.get(`/api/alleys?area=${encodeURIComponent(area)}`);
export const getHiddenShare = (area) => capi.get(`/api/console/hidden-share?area=${encodeURIComponent(area)}`);   // 숨은 핫플 비중(추정, #651)
export const getBuzz = (area) => capi.get(`/api/external/buzz?area=${encodeURIComponent(area)}&limit=30`);
export const getEvents = (area) => capi.get(`/api/events?area=${encodeURIComponent(area)}`);
export const getSim = (area, eventId, n = 500, extra = {}) => capi.post('/api/simulate', { area, event_id: eventId, n_users: n, ...extra });
export const getBench = (area, eventId, n = 500) => capi.post('/api/bench', { area, event_id: eventId, n_users: n });
export const getExternality = (area, eventId) => capi.get(`/api/externality?area=${encodeURIComponent(area)}${eventId ? `&event_id=${encodeURIComponent(eventId)}` : ''}`);
export const getExitWaves = (body) => capi.post('/api/exit-waves', body);
// scale: 'area_night' 이면 지수가 '같은 지역 그날 밤 최대 예상 인원' 대비 비율(콘솔 실시간 현황, #550). 없으면 기존 지수.
export const getPlaces = (area, scale) => capi.get(`/api/places?area=${encodeURIComponent(area)}${scale ? `&scale=${scale}` : ''}`);
// source: 'model' 이면 실시간 키가 있어도 예측 모델 값(거점 목록과 같은 기준)
export const getRealtime = (code, scale, source) => capi.get(`/api/realtime/${encodeURIComponent(code)}${scale || source ? `?${[scale && `scale=${scale}`, source && `source=${source}`].filter(Boolean).join('&')}` : ''}`);
export const getWeather = (area) => capi.get(`/api/external/weather?area=${encodeURIComponent(area)}`);
export const getCrowd = (area) => capi.get(`/api/external/crowd?area=${encodeURIComponent(area)}`);
export const getSubway = (station) => capi.get(`/api/external/subway?station=${encodeURIComponent(station)}`);
export const getTrash = (area) => capi.get(`/api/trash-hotspots?area=${encodeURIComponent(area)}`);
export const getModels = () => capi.get('/api/models');

/**
 * Adoption sensitivity (이용률 1~30%). POST /api/simulate accepts `adoption` (0.005–1.0) and returns people-scale
 * fields. Probe once with adoption 0.05 (the probe doubles as the 5% row); if params.adoption echoes 0.05 the curve is
 * live (one seed per level, cached per area/event); an older server falls back to the curve precomputed from the engine.
 */
const LEVELS = [0.01, 0.03, 0.05, 0.1, 0.2, 0.3];
let adoptionLive = null;
let adoptionProbe = null;
const adoptionCache = new Map(); // one curve per area/event per page load: 6 POSTs cost 18 of the 30-token rate bucket
export function getAdoption(area, eventId) {
  const key = `${area}|${eventId}`;
  if (!adoptionCache.has(key)) {
    const p = loadAdoption(area, eventId);
    adoptionCache.set(key, p);
    p.catch(() => adoptionCache.delete(key));
  }
  return adoptionCache.get(key);
}
async function loadAdoption(area, eventId) {
  if (adoptionLive === null && !MOCK) {
    try {
      const probe = await capi.post('/api/simulate', { area, event_id: eventId, n_users: 500, seed: 1, adoption: 0.05 });
      adoptionLive = !!(probe.data && probe.data.params && Math.abs((probe.data.params.adoption ?? -1) - 0.05) < 1e-9);
      if (adoptionLive) adoptionProbe = { key: `${area}|${eventId}`, env: probe };
    } catch (_) { adoptionLive = false; }
  }
  if (adoptionLive) {
    const rows = [];
    for (const a of LEVELS) {
      const reuse = a === 0.05 && adoptionProbe && adoptionProbe.key === `${area}|${eventId}`;
      const env = reuse ? adoptionProbe.env : await capi.post('/api/simulate', { area, event_id: eventId, n_users: 500, seed: 1, adoption: a });
      const d = env.data || {};
      const n = d.nchalo || {};
      const nad = Math.max(1, n.n_adopters || 1);
      const one = (v) => ({ mean: v, min: v, max: v });
      const sc = (d.people_scale && d.people_scale.per_agent) || (d.params && d.params.scale_people_per_agent) || 1;
      rows.push({ adoption: a, buyers_people: Math.round(nad * sc), station_peak_pct: one((d.delta || {}).station_peak_15min_pct),
        anchor_peak_pct: one((d.delta || {}).anchor_peak_pct), match_rate_all: one(n.ride_match_rate), match_rate_buyers: one((n.ride_match_rate || 0) * 500 / nad), avg_saving_won: one(n.avg_saving_won) });
      if (!reuse) await new Promise((r) => setTimeout(r, 120));
    }
    return { data: { area, event_id: eventId, rows, seeds: [1], simulated: true }, via: 'live', reason: null, path: '/api/simulate' };
  }
  return capi.fixture(`/fixture/adoption?event_id=${encodeURIComponent(eventId)}`, '/api/simulate 가 adoption 을 아직 받지 않아 엔진으로 미리 계산한 값');
}
export const getSources = () => capi.get('/api/sources');
export const getExtStatus = () => capi.get('/api/external/status');

/** Settle several envelopes; failures become {error}. */
export async function settle(obj) {
  const keys = Object.keys(obj);
  const res = await Promise.allSettled(keys.map((k) => obj[k]));
  const out = {};
  keys.forEach((k, i) => { out[k] = res[i].status === 'fulfilled' ? res[i].value : { error: res[i].reason, data: null }; });
  return out;
}

const arr = (x) => (Array.isArray(x) ? x : []);

// ------------------------------------------------------------------ O1·O2 linger
export function lingerParts(d) {
  if (!d) return { rows: [], model: null, venues: [] };
  const rows = Array.isArray(d) ? d : arr(d.table || d.rows || d.eli_table || d.eli);
  const model = Array.isArray(d) ? null : (d.model || d.model_card || null);
  const venues = Array.isArray(d) ? [] : arr(d.venues);
  return { rows, model, venues };
}
export function eliHeadline(parts) {
  const h = parts.model && parts.model.eli && arr(parts.model.eli.headline);
  if (h && h.length) return h;
  return parts.rows.filter((r) => r.period_type === 'all').map((r) => ({ venue_code: r.venue_code, venue: r.venue, eli: r.eli, ci: r.ci, n_nights: r.n_nights }));
}
export function venueReport(d) {
  if (!d) return null;
  return {
    venue: d.venue || null,
    eli: d.eli || null,
    byMonth: arr(d.eli_by_month),
    byWeekday: arr(d.eli_by_weekday),
    byYear: arr(d.eli_by_year),
    events: arr(d.events || d.detected_events || d.nights),
    sources: arr(d.data_sources),
    dest: d.eli_dest || null, // pilot metric: stays measured at the stations N차로 routes people home from
    returnBoarding: d.return_boarding || null,
  };
}

// ------------------------------------------------------------------ O3 frontier
export function frontierParts(d) {
  if (!d) return { alleys: [], model: null, sources: [] };
  const alleys = Array.isArray(d) ? d : arr(d.alleys || d.rows);
  return { alleys, model: Array.isArray(d) ? null : d.model || null, sources: Array.isArray(d) ? [] : arr(d.data_sources) };
}

// ------------------------------------------------------------------ buzz / momentum
export function buzzParts(d) {
  if (!d) return { alleys: [], quarter: null, compare: null, definition: '', source: '' };
  return { alleys: arr(d.alleys || d.rows), quarter: d.quarter || null, compare: d.compare_quarter || null, definition: d.definition || '', source: d.source || '' };
}

// ------------------------------------------------------------------ simulate
export function simParts(d) {
  if (!d || !d.baseline || !d.nchalo) return null;
  return { base: d.baseline, nch: d.nchalo, delta: d.delta || {}, params: d.params || {}, names: d.alley_names || {}, notes: arr(d.notes) };
}

// ------------------------------------------------------------------ bench
export const STRATS = [
  { id: 'independent_posthoc', label: '독립 경로 + 사후 동승', short: '사후 매칭' },
  { id: 'realtime_pooling', label: '실시간 동승 호출', short: '실시간 동승' },
  { id: 'gfbr', label: 'GFBR (N차로)', short: 'GFBR' },
];
export function benchParts(d) {
  if (!d) return null;
  const summary = d.summary || d.results || null;
  if (!summary) return null;
  const get = (s, m) => {
    const x = summary[s] && summary[s][m];
    if (x === undefined || x === null) return null;
    if (isNum(x)) return { mean: x, sd: null };
    return { mean: isNum(x.mean) ? x.mean : null, sd: isNum(x.sd) ? x.sd : null, min: x.min, max: x.max };
  };
  return {
    get,
    has: (s) => !!summary[s],
    perSeed: arr(d.per_seed),
    params: d.params || {},
    desc: d.strategies && !Array.isArray(d.strategies) ? d.strategies : {},
    sanity: d.sanity_check || null,
    paired: d.paired || null,
    notes: arr(d.notes),
    title: d.event_title || '',
    attendance: d.attendance,
    cached: d.cached,
  };
}

// ------------------------------------------------------------------ externality
export function extParts(d) {
  if (!d) return null;
  return { table: arr(d.table || d.rows), reference: d.reference || null, budget: d.budget || null, assumptions: arr(d.assumptions), event: d.event_id || null, title: d.event_title || '', sources: arr(d.data_sources) };
}

// ------------------------------------------------------------------ exit waves
export function exitParts(d) {
  if (!d) return null;
  return {
    sections: arr(d.sections), timeline: arr(d.timeline), allAtOnce: d.all_at_once || null, waves: d.waves || null,
    expected: d.waves_expected_compliance || null, reduction: d.reduction || null, station: d.station || null,
    budget: d.coupon_budget_expected_won, queueCost: d.queue_cost_won || null, feas: d.feasibility || null,
    lp: d.lp_bound || null, assumptions: arr(d.assumptions), sources: arr(d.data_sources), venue: d.venue_name || d.venue_code || '',
    attendance: d.attendance, end: d.end_time, params: d.params || {},
  };
}
