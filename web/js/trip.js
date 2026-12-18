// 한 예약이 화면마다 같은 말을 하게 하는 공용 값: 차수, 출발지 이름, 출발·귀가 시각, 소요 시간, 결제 전 탑승권용 예약 모양.
// 탑승권(결제 전)·결제 완료·내 예약·지난 예약이 모두 이 파일의 값을 쓴다. 화면 파일에서 따로 셈하지 않는다.
import { tt } from './i18n.js';
import { diffMin, fmtDur, dayKey } from './format.js';
import { ACT_KO, actLabel } from './activity-kinds.js';

/**
 * 차수: 공연장(출발지)은 차수가 아니고, 가게를 1차부터 센다. i는 가게 순번(0부터).
 * 예) 공연 끝 → 올림픽공원 공연장(차수 없음) → 비스트로 1차 → 플러디 2차 → 귀가.
 */
export const ordinal = (i) => tt(`${i + 1}차`, `Stop ${i + 1}`);

const NAME_KEY = 'nchalo.start-name.v1';
const AREA = { jamsil: ['잠실', 'Jamsil'], mapo: ['마포', 'Mapo'], yeouido: ['여의도', 'Yeouido'] };
const readNames = () => { try { return JSON.parse(localStorage.getItem(NAME_KEY)) || {}; } catch (_) { return {}; } };

/** 홈(start.js)이 공연마다 한 번 정한 출발지 큰 글씨를 기억해 두면, 탑승권마다 그 이름을 그대로 쓴다. */
export function rememberStartName(eventId, name) {
  if (!eventId || !name) return;
  const all = readNames();
  if (all[eventId] === name) return;
  all[eventId] = name;
  try { localStorage.setItem(NAME_KEY, JSON.stringify(all)); } catch (_) { /* 무시 */ }
}

/** "대학로스타릿홀 5층", "서면역 부산1호선" 같은 이름을 줄인다(괄호·층·노선 꼬리 떼기). start.js와 같은 규칙. */
export function shortPlace(name) {
  const s = String(name || '').replace(/\([^)]*\)/g, ' ').replace(/\s+(?:지하\s*)?\d+층.*$/, '').replace(/\s+\S*\d*호선.*$/, '').replace(/\s+[·,].*$/, '').trim();
  return s || null;
}

/** 탑승권 출발지 이름: 홈에서 정한 이름 → 공연 동네 → 공연장 줄임 이름. 동·골목 이름은 쓰지 않는다. */
export function startNameOf({ event_id: eventId, area, venue } = {}) {
  const saved = eventId ? readNames()[eventId] : null;
  if (saved) return saved;
  if (AREA[area]) return tt(AREA[area][0], AREA[area][1]);
  return shortPlace(venue) || tt('출발', 'Start');
}

const okT = (iso) => !!iso && !Number.isNaN(new Date(iso).getTime());
const isNum = (n) => typeof n === 'number' && Number.isFinite(n);
const RIDE_MODES = new Set(['subway', 'bus', 'train', 'taxi', 'car']);
const trivialWalk = (s) => s && s.mode === 'walk' && !(Number(s.minutes) >= 1) && !(Number(s.distance_m) >= 80);
const fmtDist = (m) => (isNum(m) && m > 0 ? (m < 1000 ? `${Math.round(m / 10) * 10}m` : `${(m / 1000).toFixed(1)}km`) : '');
const stnLabel = (s) => {
  const t = String(s || '').replace(/\s*\(.*\)\s*$/, '').trim();
  return t ? (/역$/.test(t) ? t : tt(`${t}역`, `${t} Stn`)) : '';
};

/** 공연이 있는 코스인지. mode가 있으면 그 값, 없으면 free-가 아닌 event_id로 본다. */
export function isEventTrip(x) {
  if (!x) return false;
  const p = x.package || x;
  const mode = p.mode || (p.meta && p.meta.mode) || '';
  if (mode === 'event') return true;
  if (mode === 'daily') return false;
  const eid = x.event_id || (p.meta && p.meta.event_id) || '';
  return !!eid && !String(eid).startsWith('free-');
}

/** 첫 줄(출발) 표현: 공연이 있는 코스면 "공연 끝 · {공연장}", 아니면 "출발 · {출발지}". */
export function startRowOf(x) {
  const p = (x && x.package) || x || {};
  const label = isEventTrip(x) ? tt('공연 끝', 'Show ends') : tt('출발', 'Start');
  const first = (p.stops || [])[0];
  const raw = (p.origin && p.origin.name)
    || (first && (first.kind === 'anchor' || first.order === 0 || first.order === 1) ? first.name : '')
    || '';
  const place = shortPlace(raw) || '';
  return { label, place, text: place ? `${label} · ${place}` : label };
}

function modeOfOpt(o) {
  const secs = ((o && o.sections) || []).filter(Boolean);
  if (o && (o.kind === 'car' || (secs.length && secs.every((s) => s.mode === 'car')))) return 'car';
  if (o && (o.kind === 'taxi' || (secs.length && secs.every((s) => s.mode === 'taxi')))) return 'taxi';
  return 'transit';
}

function addMinIso(iso0, min) {
  if (!okT(iso0) || !isNum(min)) return null;
  return new Date(new Date(iso0).getTime() + min * 60000).toISOString();
}

function pickHomeOption(p, hp, choice) {
  if (!hp) return null;
  const base = Array.isArray(hp.home_options) ? hp.home_options.filter((o) => o && Array.isArray(o.sections)) : [];
  const have = new Set(base.map(modeOfOpt));
  const opts = [...base];
  const shops = (p.stops || []).filter((s) => s && s.kind !== 'home');
  const last = shops[shops.length - 1];
  const d0 = ((base.find((o) => o.default) || base[0]) || {}).depart_at || (last && (last.depart || last.arrive)) || null;
  if (!have.has('taxi') && hp.taxi && isNum(hp.taxi.minutes) && isNum(hp.taxi.fare_won)) {
    opts.push({ kind: 'taxi', default: false, depart_at: d0, arrive_at: addMinIso(d0, hp.taxi.minutes), total_min: hp.taxi.minutes, sections: [{ mode: 'taxi', minutes: hp.taxi.minutes }] });
  }
  if (!have.has('car') && hp.car && isNum(hp.car.minutes)) {
    opts.push({ kind: 'car', default: false, depart_at: d0, arrive_at: addMinIso(d0, hp.car.minutes), total_min: hp.car.minutes, sections: [{ mode: 'car', minutes: hp.car.minutes }] });
  }
  if (!opts.length) return null;
  if (choice != null && choice >= 0 && choice < opts.length) return opts[choice];
  const ch = p.home_choice;
  if (ch && ch.mode) {
    const def = opts.find((o) => o.default && modeOfOpt(o) === ch.mode);
    if (def) return def;
    if (isNum(ch.index) && opts[ch.index] && modeOfOpt(opts[ch.index]) === ch.mode) return opts[ch.index];
    const byMode = opts.find((o) => modeOfOpt(o) === ch.mode);
    if (byMode) return byMode;
  }
  return opts.find((o) => o.default) || opts[0];
}

/** 마지막 도보 요약: 걷기가 1분 미만이거나 100m 미만이면 "마곡역 바로 앞"처럼 쓰고 0분은 내지 않는다. */
export function walkSummary({ rawMin, rawDistM, alightName }) {
  const minVal = isNum(rawMin) ? rawMin : Number(rawMin);
  const distVal = isNum(rawDistM) ? rawDistM : null;
  const isNear = (Number.isFinite(minVal) && minVal < 1) || (distVal != null && distVal < 100);
  if (isNear) {
    return {
      walkMin: 0,
      walkDistM: distVal != null && distVal > 0 ? Math.round(distVal / 10) * 10 : null,
      walkDistText: '',
      alightName,
      subText: alightName ? tt(`${alightName} 바로 앞`, `Right by ${alightName}`) : '',
    };
  }
  const walkMin = Math.max(1, Math.round(Number.isFinite(minVal) ? minVal : 1));
  const walkDistM = distVal != null && distVal > 0 ? Math.round(distVal / 10) * 10 : null;
  const walkDistText = distVal != null && distVal > 0 ? fmtDist(distVal) : '';
  const base = alightName ? tt(`${alightName}에서 걸어서 ${fmtDur(walkMin)}`, `${fmtDur(walkMin)} walk from ${alightName}`) : tt(`걸어서 ${fmtDur(walkMin)}`, `${fmtDur(walkMin)} walk`);
  return { walkMin, walkDistM, walkDistText, alightName, subText: walkDistText ? `${base} · ${walkDistText}` : base };
}

/**
 * 귀가 요약의 단일 기준값: 고른(또는 기본) 귀가 선택지의 실제 구간(sections)에서 도착 시각과 마지막 도보 분·거리를 뽑는다.
 * 탑승권(결제 전·완료)·내 예약·코스 타임라인·상세가 모두 이 값을 쓴다. 자차·택시를 골랐으면 역 도보를 붙이지 않는다.
 */
export function homeSummaryOf(x, { choice = null, option = null } = {}) {
  const empty = { hasHome: false, mode: null, arriveIso: null, totalMin: null, walkMin: null, walkDistM: null, walkDistText: '', alightName: '', subText: '' };
  if (!x) return empty;
  const p = x.package || x || {};
  const hp = p.home_plan || (p.ride_home && p.ride_home.home_plan) || null;
  const homeObj = p.home || null;
  const homeStop = (p.stops || []).find((s) => s && s.kind === 'home') || null;
  const hasHome = Boolean((homeObj && (homeObj.name || okT(homeObj.arrive_iso) || okT(homeObj.arrive))) || homeStop);
  if (!hasHome) return empty;

  const opt = option || pickHomeOption(p, hp, choice);
  const mode = opt ? modeOfOpt(opt)
    : (p.home_choice && p.home_choice.mode)
      || (hp && hp.mode === 'car' ? 'car' : hp && /taxi/.test(String(hp.mode || '')) ? 'taxi' : 'transit');
  const arriveIso = (opt && okT(opt.arrive_at) ? opt.arrive_at : null)
    || (homeObj && okT(homeObj.arrive_iso) ? homeObj.arrive_iso : null)
    || (homeStop && okT(homeStop.arrive_iso || homeStop.arrive) ? (homeStop.arrive_iso || homeStop.arrive) : null)
    || (homeObj && okT(homeObj.arrive) ? homeObj.arrive : null)
    || (homeObj && okT(homeObj.eta) ? homeObj.eta : null)
    || null;
  const totalMin = opt && isNum(opt.total_min) ? Math.round(opt.total_min)
    : mode === 'car' && hp && hp.car && isNum(hp.car.minutes) ? Math.round(hp.car.minutes)
      : mode === 'taxi' && hp && hp.taxi && isNum(hp.taxi.minutes) ? Math.round(hp.taxi.minutes)
        : null;

  if (mode === 'car') {
    const subText = totalMin > 0 ? tt(`자차 · 약 ${fmtDur(totalMin)}`, `Car · about ${fmtDur(totalMin)}`) : tt('자차로 귀가', 'By car');
    return { hasHome: true, mode, arriveIso, totalMin, walkMin: null, walkDistM: null, walkDistText: '', alightName: '', subText };
  }
  if (mode === 'taxi') {
    const subText = totalMin > 0 ? tt(`택시 · 약 ${fmtDur(totalMin)}`, `Taxi · about ${fmtDur(totalMin)}`) : tt('택시로 귀가', 'By taxi');
    return { hasHome: true, mode, arriveIso, totalMin, walkMin: null, walkDistM: null, walkDistText: '', alightName: '', subText };
  }

  const rawSecs = (opt && Array.isArray(opt.sections) && opt.sections.length) ? opt.sections
    : (hp && hp.route && Array.isArray(hp.route.sections) && hp.route.sections.length ? hp.route.sections : null);
  if (rawSecs) {
    const allSecs = rawSecs.filter(Boolean);
    const rawLast = allSecs[allSecs.length - 1];
    if (rawLast && rawLast.mode === 'walk') {
      const prevRide = [...allSecs.slice(0, -1)].reverse().find((s) => RIDE_MODES.has(s.mode));
      const rawFrom = rawLast.from_name || (prevRide && (prevRide.to_name || prevRide.end)) || '';
      const alightName = rawFrom ? (prevRide && prevRide.mode !== 'subway' ? String(rawFrom).trim() : stnLabel(rawFrom)) : '';
      return { hasHome: true, mode, arriveIso, totalMin, ...walkSummary({ rawMin: Number(rawLast.minutes), rawDistM: isNum(rawLast.distance_m) ? rawLast.distance_m : null, alightName }) };
    }
    const secs = allSecs.filter((s) => !trivialWalk(s));
    const last = secs[secs.length - 1];
    if (last && last.mode === 'taxi') {
      const tm = Math.max(1, Math.round(Number(last.minutes) || 0));
      const prevRide = [...secs.slice(0, -1)].reverse().find((s) => RIDE_MODES.has(s.mode) && s.mode !== 'taxi');
      const rawFrom = last.from_name || last.start || (prevRide && (prevRide.to_name || prevRide.end)) || '';
      const alightName = rawFrom ? (prevRide && prevRide.mode !== 'subway' ? String(rawFrom).trim() : stnLabel(rawFrom)) : '';
      const subText = alightName ? tt(`${alightName}에서 택시 · 약 ${fmtDur(tm)}`, `Taxi ~${fmtDur(tm)} from ${alightName}`) : tt(`택시 · 약 ${fmtDur(tm)}`, `Taxi · about ${fmtDur(tm)}`);
      return { hasHome: true, mode, arriveIso, totalMin, walkMin: null, walkDistM: null, walkDistText: '', alightName, subText };
    }
    if (last && RIDE_MODES.has(last.mode)) {
      const rawFrom = last.to_name || last.end || '';
      const alightName = rawFrom ? (last.mode !== 'subway' ? String(rawFrom).trim() : stnLabel(rawFrom)) : '';
      return { hasHome: true, mode, arriveIso, totalMin, ...walkSummary({ rawMin: 0, rawDistM: 0, alightName }) };
    }
    return { hasHome: true, mode, arriveIso, totalMin, walkMin: 0, walkDistM: null, walkDistText: '', alightName: '', subText: '' };
  }

  // 구간이 없는 예전 예약·근사 계획 대체값
  const lm = hp && hp.last_mile && isNum(hp.last_mile.minutes) ? hp.last_mile : null;
  if (lm && lm.mode === 'walk' && lm.minutes >= 0) {
    const rawDistM = isNum(lm.distance_km) && lm.distance_km >= 0 ? lm.distance_km * 1000 : null;
    const alightName = lm.from ? String(lm.from).trim() : '';
    return { hasHome: true, mode, arriveIso, totalMin, ...walkSummary({ rawMin: lm.minutes, rawDistM, alightName }) };
  }
  if (homeObj && homeObj.station && isNum(homeObj.walk_min) && homeObj.walk_min >= 0) {
    const rawDistM = isNum(homeObj.walk_m) && homeObj.walk_m >= 0 ? homeObj.walk_m : null;
    const alightName = stnLabel(homeObj.station);
    return { hasHome: true, mode, arriveIso, totalMin, ...walkSummary({ rawMin: homeObj.walk_min, rawDistM, alightName }) };
  }
  return { hasHome: true, mode, arriveIso, totalMin, walkMin: null, walkDistM: null, walkDistText: '', alightName: '', subText: '' };
}

/** 출발 시각: 주최 측이 배정한 출발 → 계획한 공연 끝(leave_at) → 첫 가게 도착. 결제 전과 후가 같은 값을 가리킨다. */
export function departOf(b) {
  const p = b.package || {};
  const d = b.departure;
  const first = (p.stops || [])[0];
  if (d && okT(d.depart_at)) return d.depart_at;
  if (okT(p.leave_at)) return p.leave_at;
  return first && okT(first.eta) ? first.eta : null;
}

/** 예약한 코스의 날짜(YYYY-MM-DD, #633): 서버가 남긴 course_date, 없으면(예전·이 기기 예약) 출발 시각의 날짜. */
export function courseDateOf(b) {
  if (b && /^\d{4}-\d{2}-\d{2}$/.test(b.course_date || '')) return b.course_date;
  const d = departOf(b);
  return d ? dayKey(d) : null;
}

/** 집 도착 시각(ISO): 고른 귀가 구간의 도착 시각(없으면 집 정거장 도착). 없으면 null. */
export function homeArriveOf(b, choice = null) {
  return homeSummaryOf(b, { choice }).arriveIso;
}

/** 소요 시간 = 공연 끝(출발)에서 집 도착까지. 분(없으면 null)과 화면 문구. */
export function tripSpan(b) {
  const t0 = departOf(b);
  const t1 = homeArriveOf(b);
  const m = t0 && t1 ? diffMin(t0, t1) : null;
  if (m === null || m <= 0) return { min: null, text: '' };
  const p = (b && b.package) || b || {};
  const daily = p.mode === 'daily' || (p.meta && p.meta.mode === 'daily') || String((b && b.event_id) || '').startsWith('free-');
  return { min: m, text: daily ? tt(`출발에서 집까지 ${fmtDur(m)}`, `Start to home: ${fmtDur(m)}`) : tt(`공연 끝에서 집까지 ${fmtDur(m)}`, `Show end to home: ${fmtDur(m)}`) };
}

const KIND_KO = { restaurant: '식당', bar: '주점', pub: '주점', cafe: '카페', dessert: '디저트 가게', bakery: '빵집', karaoke: '노래방', game: '오락실', culture: '문화 공간', ...ACT_KO };
const VAGUE = new Set(['기타', '기타 휴게음식점', '일반조리판매', '식품소분업', '편의점']);
function categoryOf(s) {
  if (actLabel(s)) return actLabel(s);   // 놀거리: '코인노래방 1시간'(#activities)
  for (const v of [s.biz, (s.real_place || {}).category]) {
    const c = String(v || '').split('>').pop().trim();
    if (c && !VAGUE.has(c)) return c;
  }
  return KIND_KO[s.poi_kind] || null;
}

/**
 * 결제 전 패키지(/api/plan)를 예약(Booking)과 같은 모양으로 바꾼다. 결제 전 탑승권도 결제 후와 같은 ticketHTML 하나로 그린다.
 * 공연장(anchor)은 가게가 아니라 출발지(origin)로, 집 정거장은 home 으로 옮긴다. 가게만 1차부터 센다.
 */
export function bookingFromPackage(pkg, { party = 0, homeName = '', eventId = null, mode = '' } = {}) {
  const raw = pkg.stops || [];
  const anchor = raw.find((s) => s.kind === 'anchor');
  const homeStop = raw.find((s) => s.kind === 'home');
  const shops = raw.filter((s) => s.kind !== 'anchor' && s.kind !== 'home').map((s, i) => ({
    index: i, name: s.name, category: categoryOf(s), tier: s.tier || null,
    ...(s.item && s.item.voucher ? { voucher_face: s.item.list, paid_won: s.item.package } : {}), alley_name: s.alley_name, eta: s.arrive || s.eta, lat: s.lat, lng: s.lng,
  }));
  const generic = /^(집|home)$/i;
  const name = [homeName, homeStop && homeStop.name].find((n) => n && !generic.test(String(n).trim())) || '';
  const home = homeStop || homeName ? { name: name || '집', arrive_iso: homeStop ? (homeStop.arrive_iso || homeStop.arrive) : null } : null;
  return {
    booking_id: 'pre', status: 'pending_payment', party_size: party, code: '', event_id: eventId, checkins: [], departure: null, qr: null,
    package: {
      package_id: pkg.id, area: pkg.area, mode: mode || pkg.mode || (pkg.meta && pkg.meta.mode) || '', stops: shops, legs: pkg.legs || [], home, home_plan: pkg.home_plan || (pkg.ride_home && pkg.ride_home.home_plan) || null, home_choice: pkg.home_choice || null,
      ride_home: pkg.ride_home || null, after_last_train: pkg.after_last_train, exit_wave: pkg.exit_wave || null,
      leave_at: anchor ? (anchor.depart || anchor.arrive) : null,
      origin: anchor ? { name: anchor.name, lat: anchor.lat, lng: anchor.lng } : null,
    },
  };
}

/**
 * 퇴장 순서 줄(#688): 계획·예약에 퇴장 파동(exit_wave)이 있으면 첫 줄을 "퇴장 · 2번째 순서 · 종합운동장역 덜 붐벼요"로 쓴다.
 * 시각은 시각 칸에 따로 나온다(t). more 는 같은 크기로 이어 쓰는 말(다 찬 순서에서 옮겨졌다는 말, 분산 보상). 없으면 null.
 */
export function exitWaveRowOf(x) {
  const p = (x && x.package) || x || {};
  const w = p.exit_wave;
  if (!w || !isNum(w.wave) || !okT(w.leave_at)) return null;
  const order = w.wave === 1 ? tt('첫 번째 순서', '1st wave') : tt(`${w.wave}번째 순서`, `wave ${w.wave}`);
  const calm = w.less_crowded && w.station ? tt(`${stnLabel(w.station)} 덜 붐벼요`, `${stnLabel(w.station)} less crowded`) : '';
  const text = [tt('퇴장', 'Leave'), order, calm].filter(Boolean).join(' · ');
  const more = [];
  if (w.moved_from && w.note) more.push(w.note);
  if (isNum(w.reward_won) && w.reward_won > 0) {
    more.push(tt(`늦게 나가는 대신 분산 보상 ${w.reward_won.toLocaleString('ko-KR')}원`, `Reward for leaving later: ${w.reward_won.toLocaleString('en-US')} KRW`));
  }
  return { t: w.leave_at, text, more };
}
