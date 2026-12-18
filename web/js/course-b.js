// 코스 후보 시트 확인 25 B (Figma 348:1295 반쯤 연 시트 · 348:1436 자세히 · 348:1690 PC · 348:2045 귀가 길).
// 위에 "출발 → 도착" 한 줄과 1안/2안/3안 고르기, 그 아래 고른 코스 하나를 크게: 끊기지 않는 세로 타임라인(구간마다 탈것 색).
// 자세히에서는 집에 가는 방법(home_plan.home_options)을 고를 수 있고, 고르면 타임라인·지도의 귀가 구간이 바뀐다.
// 값은 서버가 준 것만 쓴다: 없는 노선·방면·출구는 빼고 그리며, 정가가 없으면 결제가만 보인다.
import { tt, getLang } from './i18n.js';
import { esc, won, hm, fmtDur, priceHTML, euro, bikeDockText } from './format.js';
import { lineColor } from './line-color.js';
import { stopKind } from './routes-map.js';
import { stopName } from './place-sheet.js';
import { GLYPH } from './mode-marks.js';
import { homeSummaryOf, startRowOf, exitWaveRowOf } from './trip.js';
import { withTier } from './tier-word.js';
import { LINE as VOUCHER_LINE } from './voucher.js';

const GREY = '#C2C7D1';
const TAXI = '#DB990D';
const isNum = (n) => typeof n === 'number' && Number.isFinite(n);
const msOf = (x) => (x ? new Date(x).getTime() : NaN);
const iso = (ms) => (Number.isFinite(ms) ? new Date(ms).toISOString() : null);
const shopsOf = (p) => (p.stops || []).filter((s) => s.kind !== 'home');
const RIDE = new Set(['subway', 'bus', 'train', 'taxi', 'car']);
const INK = '#111827';

/** 노선 색을 글자에 쓸 만큼 어둡게(흰 바탕 대비). */
function ink(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
  if (!m) return '#374151';
  const n = parseInt(m[1], 16);
  const f = (v) => Math.round(v * 0.72).toString(16).padStart(2, '0');
  return `#${f((n >> 16) & 255)}${f((n >> 8) & 255)}${f(n & 255)}`;
}
const stn = (s) => { const t = String(s || '').replace(/\s*\(.*\)\s*$/, '').trim(); return t && !/역$/.test(t) ? `${t}역` : t; };
const bare = (s) => String(s || '').replace(/\s*\(.*\)\s*$/, '').replace(/역$/, '').trim();
/** 구간의 탈것 이름: "4호선", "1014번", "택시". */
export function rideName(sec) {
  if (!sec) return '';
  if (sec.mode === 'taxi') return tt('택시', 'Taxi');
  if (sec.mode === 'car') return tt('자차', 'Car');
  if (sec.mode === 'bus') { const no = String(sec.bus_no || sec.line || '').replace(/번$/, ''); return no ? tt(`${no}번`, `Bus ${no}`) : tt('버스', 'Bus'); }
  return String(sec.line || '').replace(/^(수도권|서울)\s*/, '') || (sec.mode === 'train' ? tt('기차', 'Train') : tt('지하철', 'Subway'));
}
const secColor = (sec) => (sec.mode === 'taxi' ? TAXI : sec.mode === 'car' ? INK : lineColor(sec));
const segOf = (sec) => (!sec || sec.mode === 'walk' || sec.mode === 'bike' ? { c: GREY, w: 3 } : { c: secColor(sec), w: 6 });
const dist = (m) => (isNum(m) && m > 0 ? (m < 1000 ? `${Math.round(m / 10) * 10}m` : `${(m / 1000).toFixed(1)}km`) : '');
const trivialWalk = (s) => s && s.mode === 'walk' && !(Number(s.minutes) >= 1) && !(Number(s.distance_m) >= 80);

/**
 * 귀가 선택지. 서버가 home_options 를 주면 그것, 아니면 계획의 귀가 구간 하나로 만든 한 줄(택시·동승 택시 귀가 등).
 * 요금은 서버 값만: 없으면 비워 둔다.
 */
/** 귀가 선택지의 수단: 'taxi' | 'car' | 'transit'. */
export function modeOfOption(o) {
  const secs = ((o && o.sections) || []).filter(Boolean);
  if (o && (o.kind === 'car' || (secs.length && secs.every((x) => x.mode === 'car')))) return 'car';
  if (o && (o.kind === 'taxi' || (secs.length && secs.every((x) => x.mode === 'taxi')))) return 'taxi';
  return 'transit';
}
const addMin = (iso0, m) => { const t = msOf(iso0); return Number.isFinite(t) && isNum(m) ? iso(t + m * 60000) : null; };
/**
 * home_plan.taxi·car 로 만든 귀가 선택지(서버 booking.synth_options 와 같은 규칙). home_options 에 그 수단이 없을 때만 뒤에 붙인다.
 * 출발 = 기본 선택지 출발(없으면 마지막 가게 출발), 도착 = 출발 + 걸리는 분.
 */
function synthOptions(p, hp, base) {
  if (!hp) return [];
  const last = shopsOf(p).slice(-1)[0];
  const d0 = ((base.find((o) => o.default) || base[0]) || {}).depart_at || (last && (last.depart || last.arrive)) || null;
  const at = last && isNum(last.lat) && isNum(last.lng) ? [last.lat, last.lng] : undefined;
  const from = last ? stopName(last) : '';
  const have = new Set(base.map(modeOfOption));
  const out = [];
  const t = hp.taxi;
  if (!have.has('taxi') && t && isNum(t.minutes) && isNum(t.fare_won)) {
    out.push({ kind: 'taxi', label: tt('택시', 'Taxi'), default: false, synthetic: true, depart_at: d0, arrive_at: addMin(d0, t.minutes), total_min: t.minutes, fare_won: t.fare_won,
      source: t.approx ? 'estimate' : t.source, ...(Array.isArray(t.path) ? { path: t.path } : {}), sections: [{ mode: 'taxi', minutes: t.minutes, from_name: from, start_point: at }] });
  }
  const c = hp.car;
  if (!have.has('car') && c && isNum(c.minutes)) {
    const cost = (isNum(c.fuel_won) ? c.fuel_won : 0) + (isNum(c.toll_won) ? c.toll_won : 0);
    // 자차 길: 자차 길찾기 선이 없으면 같은 출발·도착의 택시 도로 선(카카오 내비 #552/#554)을 쓴다. 둘 다 없으면 선 없이 집 핀만
    const tx = base.concat(out).find((o) => modeOfOption(o) === 'taxi' && Array.isArray(o.path) && o.path.length >= 2);
    const path = Array.isArray(c.path) ? c.path : Array.isArray(c.geometry) ? c.geometry : tx ? tx.path : null;
    out.push({ kind: 'car', label: tt('자차', 'Car'), default: false, synthetic: true, depart_at: d0, arrive_at: addMin(d0, c.minutes), total_min: c.minutes, cost_won: cost || undefined,
      fuel_won: c.fuel_won, toll_won: c.toll_won, approx: !!c.approx || c.source !== 'kakao', ...(path ? { path } : {}), sections: [{ mode: 'car', minutes: c.minutes, from_name: from, start_point: at }] });
  }
  return out;
}
export function homeOptions(p) {
  const hp = p.home_plan || (p.ride_home && p.ride_home.home_plan) || null;
  const base = baseOptions(p, hp);
  return base.concat(synthOptions(p, hp, base));
}
function baseOptions(p, hp) {
  const opts = hp && Array.isArray(hp.home_options) ? hp.home_options.filter((o) => o && Array.isArray(o.sections)) : [];
  if (opts.length) return opts;
  const stops = p.stops || [];
  const home = stops.find((s) => s.kind === 'home');
  const last = shopsOf(p).slice(-1)[0];
  const leg = home && (p.legs || []).find((l) => l.to === home.order);
  if (!home || !last || !leg) return [];
  const mode = /taxi/.test(leg.mode) ? 'taxi' : leg.mode;
  const row = (p.price && Array.isArray(p.price.breakdown) ? p.price.breakdown : []).find((b) => /^귀가/.test(String(b.name || '')) && isNum(b.package));
  const label = leg.mode === 'taxi_share' ? tt('동승 택시', 'Shared taxi') : mode === 'taxi' ? tt('택시', 'Taxi') : tt('추천 길', 'Suggested');
  return [{
    kind: mode === 'taxi' ? 'taxi' : 'recommended', label, default: true, synthetic: true,
    depart_at: last.depart || last.arrive, arrive_at: home.arrive, total_min: leg.minutes, fare_won: row ? row.package : undefined,
    walk_min: 0, transfers: 0, sections: [{ mode, minutes: leg.minutes, distance_m: isNum(leg.distance_km) ? leg.distance_km * 1000 : undefined, from_name: stopName(last), to_name: tt('집', 'Home') }],
  }];
}
/** 고른 귀가 선택지 번호: 사용자가 고른 값, 없으면 default:true, 없으면 0. */
export function pickedIndex(p, choice) {
  const opts = homeOptions(p);
  if (!opts.length) return -1;
  if (choice != null && choice >= 0 && choice < opts.length) return choice;
  return Math.max(0, opts.findIndex((o) => o.default));
}
/** 집에 닿는 시각(고른 귀가 기준 — trip.js homeSummaryOf 와 같은 값). */
export function arriveAt(p, choice) {
  const o = homeOptions(p)[pickedIndex(p, choice)];
  const a = homeSummaryOf(p, { choice, option: o }).arriveIso;
  if (a) return a;
  const stops = p.stops || [];
  const last = stops[stops.length - 1];
  return last ? (last.kind === 'home' ? last.arrive : (last.depart || last.arrive)) : null;
}
const departAt = (p) => { const s = (p.stops || [])[0]; return s ? (s.depart || s.arrive) : null; };

/** 맨 위 한 줄: "대학로스타릿홀 21:20 출발 → 집 00:30 도착". 출발지 이름은 계획의 첫 정류장(공연장) 이름을 그대로 쓴다. */
export function routeLineHTML(p, choice) {
  const s0 = (p.stops || [])[0];
  const home = (p.stops || []).find((s) => s.kind === 'home');
  const from = s0 ? stopName(s0) : '';
  const to = tt('집', 'Home');
  const a = arriveAt(p, choice);
  return `<p class="cb-route num"><b>${esc(from)}</b> ${esc(hm(departAt(p)))} ${esc(tt('출발', 'leave'))}<span class="cb-arw" aria-hidden="true">→</span><b>${esc(home ? to : tt('마지막 가게', 'Last stop'))}</b> ${esc(hm(a))} ${esc(tt('도착', 'arrive'))}</p>`;
}

/** 1안/2안/3안 고르기(세그먼트). 각 칸은 그 코스의 집 도착 시각. */
export function switcherHTML(shown, sel, choices = {}) {
  if (shown.length < 2) return '';
  return `<div class="cb-sw" role="tablist" aria-label="${esc(tt('코스 고르기', 'Pick a route'))}">${shown.map((p, i) => {
    const at = hm(arriveAt(p, choices[p.id]));
    return `<button type="button" role="tab" id="pk-tab-${i}" class="cb-sw-b${i === sel ? ' on' : ''}" data-pick="${i}" aria-selected="${i === sel}" aria-controls="pk-panel" tabindex="${i === sel ? 0 : -1}"
      aria-label="${esc(tt(`${i + 1}안, ${at} 도착`, `Route ${i + 1}, home ${at}`))}"><span class="cb-sw-n">${esc(tt(`${i + 1}안`, `#${i + 1}`))}</span><b class="num">${esc(at)}</b></button>`;
  }).join('')}</div>`;
}

/** 귀가 구간 → 타임라인 줄들(뒤에서부터 시각을 맞춘다: 집 도착 = arrive_at, 기다리는 시간은 첫 승차 앞에 둔다). */
function homeRows(o, lastShop) {
  const secs = (o.sections || []).filter((s) => !trivialWalk(s));
  const rows = [];
  if (!secs.length) return { rows, firstSeg: { c: GREY, w: 3 } };
  // 시각: 집 도착에서 거꾸로(화면에 적는 반올림 분과 일치시켜 시각 합이 어긋나지 않게 한다)
  const end = msOf(o.arrive_at);
  const at = new Array(secs.length + 1);
  at[secs.length] = end;
  const secMin = (s) => (s.mode === 'taxi' || s.mode === 'car' ? Math.round(Number(s.minutes) || 0) : Math.max(1, Math.round(Number(s.minutes) || 0)));
  for (let i = secs.length - 1; i >= 0; i -= 1) at[i] = at[i + 1] - secMin(secs[i]) * 60000;
  const shopName = lastShop ? stopName(lastShop) : '';
  let firstRide = true;
  let firstSeg = segOf(secs[0]);
  secs.forEach((s, i) => {
    const next = secs[i + 1];
    if (s.mode === 'walk' || s.mode === 'bike') {
      const d = dist(s.distance_m);
      const m = Math.max(1, Math.round(Number(s.minutes) || 0));
      rows.push({ type: 'move', mode: s.mode, seg: segOf(s), body: `<p class="cb-mv">${esc(s.mode === 'bike' ? tt(`따릉이 ${fmtDur(m)}`, `Bike ${fmtDur(m)}`) : tt(`걷기 ${fmtDur(m)}`, `Walk ${fmtDur(m)}`))}${d ? ` · ${esc(d)}` : ''}</p>` });
      return;
    }
    if (!RIDE.has(s.mode)) return;
    const name = rideName(s);
    const color = secColor(s);
    // 타는 곳: 가게 앞에서 바로 타면(택시 등) 가게 줄이 대신한다. 앞 구간이 같은 곳에서 갈아타는 줄을 이미 그렸으면 건너뛴다.
    const prev = rows[rows.length - 1];
    const fromShop = i === 0 && (!s.from_name || s.from_name === shopName || (lastShop && s.from_name === lastShop.name));
    if (fromShop) firstSeg = segOf(s);
    else if (!(prev && prev.merged)) {
      const place = s.mode === 'subway' ? stn(s.from_name) : (s.from_name || '');
      const verb = s.mode === 'taxi' ? tt('택시 타요', 'take a taxi') : tt(`${name} 타요`, `board ${name}`);
      rows.push({ type: 'stop', mk: 'stn', color, t: iso(at[i]), seg: segOf(s), right: firstRide && o.last_departure && s.mode !== 'taxi' ? tt(`막차 ${o.last_departure}`, `last ${o.last_departure}`) : '', body: `<p class="cb-nm">${place ? `<b>${esc(place)}</b> · ` : ''}${esc(verb)}</p>` });
    } else prev.seg = segOf(s);
    // 탄 구간
    const lines = [];
    if (s.mode === 'taxi' || s.mode === 'car') {
      const m = Math.round(Number(s.minutes) || 0);
      const fare = s.mode === 'car' ? (isNum(o.cost_won) && o.cost_won > 0 ? tt(`유류·통행료 약 ${won(o.cost_won)}`, `fuel and tolls about ${won(o.cost_won)}`) : '') : isNum(o.fare_won) ? `${o.fare_approx || o.source === 'estimate' ? tt('약 ', 'about ') : ''}${won(o.fare_won)}` : '';
      lines.push(`<p class="cb-ln"><b style="color:${ink(color)}">${esc(name)}</b> · ${esc([m ? tt(`약 ${fmtDur(m)}`, `about ${fmtDur(m)}`) : '', fare].filter(Boolean).join(' · '))}</p>`);
    } else {
      const dir = s.direction ? tt(`${bare(s.direction)} 방면`, `towards ${bare(s.direction)}`) : '';
      lines.push(`<p class="cb-ln"><b style="color:${ink(color)}">${esc(name)}</b>${dir ? ` · ${esc(dir)}` : ''}</p>`);
      const fromTo = s.from_name && s.to_name ? `${s.mode === 'subway' ? bare(s.from_name) : s.from_name} → ${s.mode === 'subway' ? bare(s.to_name) : s.to_name}` : '';
      const facts = [
        fromTo,
        isNum(s.stops) && s.stops > 0 ? tt(`${s.stops}정거장`, `${s.stops} stops`) : '',
        isNum(s.minutes) && s.minutes > 0 ? fmtDur(Math.max(1, Math.round(s.minutes))) : '',
      ].filter(Boolean);
      if (facts.length) lines.push(`<p class="cb-sub">${esc(facts.join(' · '))}</p>`);
      if (s.exit_no) lines.push(`<p class="cb-sub">${esc(tt(`${s.exit_no}번 출구로 나가요`, `Use exit ${s.exit_no}`))}</p>`);
    }
    firstRide = false;
    rows.push({ type: 'move', ride: true, seg: segOf(s), body: lines.join('') });
    // 내리는 곳: 다음이 집이면 집 줄이 대신한다
    const after = secs.slice(i + 1);
    const nextRide = after.find((x) => RIDE.has(x.mode));
    if (!after.length) return;
    const place = s.mode === 'subway' ? stn(s.to_name) : (s.to_name || '');
    const direct = nextRide && next === nextRide; // 걷지 않고 바로 갈아탄다
    const verb = nextRide ? (direct ? tt(`${rideName(nextRide)}${euro(rideName(nextRide))} 갈아타요`, `change to ${rideName(nextRide)}`) : tt('갈아타요', 'change')) : tt('내려요', 'get off');
    rows.push({ type: 'stop', mk: nextRide ? 'xfer' : 'off', color, t: iso(at[i + 1]), merged: direct, seg: segOf(next), body: `<p class="cb-nm">${place ? `<b>${esc(place)}</b> · ` : ''}${esc(verb)}</p>` });
  });
  return { rows, firstSeg };
}

/** 가게 사이 이동 한 줄. */
function legRow(p, a, b) {
  const l = (p.legs || []).find((x) => x.from === a.order && x.to === b.order);
  const mode = (l && l.mode) || 'walk';
  const m = Math.max(1, Math.round(l && isNum(l.minutes) ? l.minutes : (msOf(b.arrive) - msOf(a.depart || a.arrive)) / 60000));
  const d = l && isNum(l.distance_km) ? dist(l.distance_km * 1000) : '';
  const word = mode === 'walk' ? tt(`걷기 ${fmtDur(m)}`, `Walk ${fmtDur(m)}`) : mode === 'scooter' ? tt(`지쿠 킥보드 ${fmtDur(m)}`, `GCOO scooter ${fmtDur(m)}`) : mode === 'bike' ? tt(`따릉이 ${fmtDur(m)}`, `Bike ${fmtDur(m)}`) : /taxi/.test(mode) ? tt(`택시 ${fmtDur(m)}`, `Taxi ${fmtDur(m)}`) : tt(`이동 ${fmtDur(m)}`, `${fmtDur(m)}`);
  const seg = /taxi/.test(mode) ? { c: TAXI, w: 6 } : { c: GREY, w: 3 };
  const bk = bikeDockText(l);
  return { type: 'move', mode: /taxi/.test(mode) ? 'taxi' : mode === 'bike' || mode === 'scooter' ? 'bike' : 'walk', seg, body: `<p class="cb-mv">${esc(word)}${d ? ` · ${esc(d)}` : ''}</p>${bk ? `<p class="cb-bk">${esc(bk)}</p>` : ''}` };
}

/** 고른 코스의 모든 줄(자세히 기준). compact 는 정류장 줄만 남긴다. */
/** 지방 집(#750): 엔진이 귀가를 방면 터미널(서울역 등)까지만 계산했으면 그 터미널. 고속철도 여정(#665)이 집 앞까지 이어지면 null. */
export function terminalEnd(p) {
  const hp = p && (p.home_plan || (p.ride_home && p.ride_home.home_plan));
  const ic = hp && hp.mode === 'intercity' ? hp.intercity : null;
  if (!ic || typeof ic.lat !== 'number' || typeof ic.lng !== 'number') return null;
  if (ic.hsr && ic.hsr.trip && (ic.hsr.options || [])[0]) return null;
  return { name: ic.terminal || tt('터미널', 'Terminal'), kind: ic.kind || '', lat: ic.lat, lng: ic.lng };
}

function rowsOf(p, choice) {
  const shops = shopsOf(p);
  const rows = [];
  const o = homeOptions(p)[pickedIndex(p, choice)];
  const hr = o ? homeRows(o, shops[shops.length - 1]) : { rows: [], firstSeg: { c: GREY, w: 3 } };
  const ew = exitWaveRowOf(p); // 퇴장 순서가 있으면 첫 줄은 "퇴장 · 2번째 순서 · ○○역 덜 붐벼요"(#688)
  shops.forEach((s, i) => {
    const first = i === 0;
    const isLast = i === shops.length - 1;
    if (i > 0) rows.push(legRow(p, shops[i - 1], s));
    const kind = first ? '' : withTier(s, stopKind(s));   // "숨은 핫플 · 노래방"(#651)
    const sr = first ? startRowOf(p) : null;
    const stay = Math.round(Number(s.dwell_min) || (msOf(s.depart) - msOf(s.arrive)) / 60000);
    const item = !first && s.item && isNum(s.item.package) ? s.item : null;
    const nextSeg = isLast ? hr.firstSeg : (legRow(p, s, shops[i + 1]).seg);
    const titleHTML = first && ew
      ? `<b>${esc(ew.text.split(' · ')[0])}</b> · ${esc(ew.text.split(' · ').slice(1).join(' · '))}`
      : first
      ? `<b>${esc(sr.label)}</b>${(sr.place || stopName(s)) ? ` · ${esc(sr.place || stopName(s))}` : ''}`
      : `<b>${esc(stopName(s))}</b>${kind ? ` · ${esc(kind)}` : ''}`;
    rows.push({
      type: 'stop', mk: first ? 'start' : 'shop', t: first ? (s.depart || s.arrive) : s.arrive, seg: nextSeg, place: first ? null : s.order,
      body: `<p class="cb-nm">${titleHTML}</p>${first && ew ? ew.more.map((m) => `<p class="cb-nm cb-ew">${esc(m)}</p>`).join('') : ''}${item ? `<p class="cb-pr">${priceHTML({ list: item.list, pay: item.package, arrow: true })}</p>` : ''}`,
      right: !first && stay > 0 ? fmtDur(stay) : '',
    });
  });
  rows.push(...hr.rows);
  const home = (p.stops || []).find((s) => s.kind === 'home');
  const te = terminalEnd(p);
  if (home) rows.push({ type: 'stop', mk: 'home', t: arriveAt(p, choice), seg: null, body: te
    ? `<p class="cb-nm"><b>${esc(te.name)}</b> · ${esc(te.kind ? tt(`${te.kind} 타는 곳`, `board the ${te.kind}`) : tt('도착', 'arrive'))}</p>`
    : `<p class="cb-nm"><b>${esc(tt('집', 'Home'))}</b> · ${esc(tt('도착', 'arrive'))}</p>` });
  return rows;
}

/**
 * 세로 타임라인: 시각 · 선(위 반쪽 + 표시 + 아래 반쪽) · 내용 · 오른쪽 값. 줄 사이 틈이 없어 선이 끊기지 않는다.
 * 줄의 위 반쪽은 앞 줄의 아래 구간 색, 아래 반쪽은 자기 구간 색이다.
 */
export function timelineHTML(p, choice, { compact = false } = {}) {
  let rows = rowsOf(p, choice);
  if (compact) {
    // 반쯤 연 시트: 출발 · 가게들 · 첫 승차 · 집만. 사이 구간 색은 바로 다음 줄로 이어지는 색을 쓴다.
    const firstRide = rows.findIndex((r) => r.mk === 'stn');
    rows = rows.filter((r, i) => r.type === 'stop' && (r.mk === 'start' || r.mk === 'shop' || r.mk === 'home' || i === firstRide))
      .map((r) => ({ ...r, body: r.body.replace(/<p class="cb-pr">[\s\S]*?<\/p>$/, ''), right: '' }));
  }
  let up = null;
  const html = rows.map((r) => {
    const dn = r.seg;
    const half = (s) => (s ? `<i style="background:${s.c};width:${s.w}px"></i>` : '<i class="cb-none"></i>');
    const mk = r.type === 'stop' ? `<span class="cb-mk mk-${r.mk}"${r.color ? ` style="--c:${r.color}"` : ''}></span>`
      : !r.ride && GLYPH[r.mode] ? `<span class="cb-mi mi-${r.mode}">${GLYPH[r.mode]}</span>` : '';
    const out = `<li class="cb-r ${r.type === 'stop' ? 'is-stop' : 'is-move'}${r.ride ? ' is-ride' : ''}"${r.place != null ? ` data-place="${esc(String(r.place))}"` : ''}>
      <span class="cb-t num">${r.t ? esc(hm(r.t)) : ''}</span>
      <span class="cb-rail" aria-hidden="true">${half(r.type === 'move' ? dn : up)}${mk}${r.mk === 'xfer' && dn ? `<i class="cb-dot" style="--c:${dn.c}"></i>` : half(dn)}</span>
      <div class="cb-b">${r.body}</div>${r.right ? `<span class="cb-v num">${esc(r.right)}</span>` : ''}</li>`;
    up = dn;
    return out;
  }).join('');
  return `<ol class="cb-tl${compact ? ' is-compact' : ''}" aria-label="${esc(tt('코스 일정', 'Schedule'))}">${html}</ol>`;
}

/** 귀가 선택지 한 줄의 탈것 순서: "| 4호선 → | 1014번". */
function seqHTML(o) {
  const rides = (o.sections || []).filter((s) => RIDE.has(s.mode));
  if (!rides.length) return `<span class="cb-seq-i"><i style="background:${GREY}"></i><b style="color:#374151">${esc(tt('걸어서', 'Walk'))}</b></span>`;
  return rides.map((s) => { const c = secColor(s); return `<span class="cb-seq-i"><i style="background:${c}"></i><b style="color:${ink(c)}">${esc(rideName(s))}</b></span>`; }).join('<span class="cb-seq-a" aria-hidden="true">→</span>');
}
const OPT_LABEL = { fastest: ['가장 빠른 길', 'Fastest'], fewest_transfers: ['환승 적은 길', 'Fewest transfers'], subway_only: ['지하철만', 'Subway only'], bus_only: ['버스만', 'Bus only'], night_bus: ['심야버스', 'Night bus'], recommended: ['추천 길', 'Suggested'], taxi: ['택시', 'Taxi'] };

/** 집에 가는 방법 고르기(라디오 줄). 줄마다 도착 시각 · 이름 · 걸리는 시간 · 요금 · 걷기 · 환승 · 막차. */
export function homeChooserHTML(p, choice) {
  const opts = homeOptions(p);
  if (!opts.length) return '';
  const on = pickedIndex(p, choice);
  // 비교 말: 도착이 가장 이른 길, 요금이 가장 싼 길(같은 값이 둘이면 붙이지 않는다)
  const arr = opts.map((o) => (modeOfOption(o) !== 'transit' ? NaN : msOf(o.arrive_at))); // 택시·자차는 '가장 빠른 길' 비교에서 뺀다
  const fares = opts.map((o) => (isNum(o.fare_won) ? o.fare_won : NaN));
  const only = (xs, i) => Number.isFinite(xs[i]) && xs.filter((x) => Number.isFinite(x)).length > 1 && xs.every((x, j) => j === i || !Number.isFinite(x) || x > xs[i]);
  const rows = opts.map((o, i) => {
    const mo = modeOfOption(o);
    const taxi = mo === 'taxi';
    const car = mo === 'car';
    const approx = o.fare_approx || o.source === 'estimate';
    const fare = isNum(o.fare_won) ? `${approx && !taxi ? tt('약 ', 'about ') : ''}${won(o.fare_won)}` : ''; // 택시는 시간 앞 '약' 하나로 충분
    const dur = isNum(o.total_min) ? `${taxi || car ? tt('약 ', 'about ') : ''}${fmtDur(Math.round(o.total_min))}` : '';
    const cmp = [only(arr, i) ? tt('가장 빠른 길', 'fastest') : '', only(fares, i) ? tt('가장 싼 길', 'cheapest') : ''].filter(Boolean);
    const carCost = car && isNum(o.cost_won) && o.cost_won > 0 ? tt(`유류·통행료 약 ${won(o.cost_won)}`, `fuel and tolls about ${won(o.cost_won)}`) : '';
    const l2 = [dur, car ? carCost : fare, ...cmp].filter(Boolean).join(' · ');
    let l3 = '';
    if (car) {
      l3 = tt('직접 운전해요 · 막차 걱정 없어요', 'You drive · no last-train limit');
    } else if (taxi) {
      const t = (o.sections || []).find((s) => s.mode === 'taxi');
      const from = t && t.from_name ? t.from_name : '';
      l3 = from ? tt(`${from} 앞에서 타요`, `Pick-up at ${from}`) : '';
    } else {
      const w = Math.round(Number(o.walk_min) || 0);
      const busOnly = (o.sections || []).filter((s) => RIDE.has(s.mode)).every((s) => s.mode === 'bus');
      l3 = [
        w > 0 ? tt(`걷기 ${fmtDur(w)}`, `walk ${fmtDur(w)}`) : '',
        isNum(o.transfers) ? (o.transfers > 0 ? tt(`환승 ${o.transfers}회`, `${o.transfers} transfer${o.transfers > 1 ? 's' : ''}`) : tt('환승 없음', 'no transfer')) : '',
        o.last_departure ? tt(`${busOnly ? '막버스' : '막차'} ${o.last_departure}`, `last ${o.last_departure}`) : '',
      ].filter(Boolean).join(' · ');
    }
    const at = hm(o.arrive_at);
    return `<button type="button" role="radio" class="cb-opt${i === on ? ' on' : ''}" data-home="${i}" aria-checked="${i === on}" tabindex="${i === on ? 0 : -1}">
      <span class="cb-radio" aria-hidden="true"></span><span class="cb-opt-c">
      <span class="cb-opt-top"><span class="cb-seq">${seqHTML(o)}</span><span class="cb-opt-at num"><b>${esc(at)}</b> ${esc(tt('도착', 'arrive'))}</span></span>
      ${l2 ? `<span class="cb-opt-l2 num">${esc(l2)}</span>` : ''}${l3 ? `<span class="cb-opt-l3 num">${esc(l3)}</span>` : ''}</span></button>`;
  }).join('');
  return `<section class="cb-sec cb-home" aria-labelledby="cb-home-h"><h2 class="cb-h" id="cb-home-h">${esc(tt('집에 가는 방법', 'Getting home'))}</h2>
    <div class="cb-opts" role="radiogroup" aria-labelledby="cb-home-h">${rows}</div></section>`;
}

/** 가격 요약: "1인 27,150원" + "정가 31,650원보다 4,500원 아껴요". */
export function priceSummaryHTML(pr) {
  if (!pr) return '';
  // 코스 합계는 서비스 이용료가 들어 있는 값이라 "N원 아껴요"(save, #521). 퍼센트는 priceHTML 안의 discountPct 만 쓴다.
  return `<div class="cb-sum">${priceHTML({ list: pr.list, pay: pr.pay, per: tt('1인 기준', 'per person'), big: true, save: true })}</div>`;
}

/** 왜 싼지 한 문장(15px 회색): 가게 할인(덜 붐비는 시간이면 그것도), 분산 보상. 이유가 없으면 ''. */
export function whySentence(p) {
  const shops = shopsOf(p).slice(1).filter((s) => s.item && isNum(s.item.list) && s.item.list > s.item.package);
  const quiet = shops.some((s) => s.congestion && s.congestion.level === '여유');
  const reward = (p.price && Array.isArray(p.price.breakdown) ? p.price.breakdown : []).some((b) => /분산/.test(String(b.name || '')) && isNum(b.package) && b.package < 0);
  const A = shops.length ? tt(`${quiet ? '덜 붐비는 시간·골목이라 ' : ''}가게가 깎아 주고`, `${quiet ? 'Quiet hours, ' : ''}shops take money off`) : '';
  const B = reward ? tt('붐비는 역을 피해 가서 분산 보상을 받아요', 'and you get a reward for avoiding the crowded station') : '';
  if (A && B) return `${A}, ${B}`;
  return A ? A.replace('깎아 주고', '깎아 줘요') : B;
}

/** 결제 영수증(자세히): 서버 breakdown 줄(가게는 이름만) → "정가 X원에서 Y원 할인"(파랑, 한 번) → 1인 결제. 귀가 요금이 결제에 없으면 회색 "따로 내요". */
export function payListHTML(p, pr, eachOf, choice) {
  if (!pr) return '';
  const bd = p.price && Array.isArray(p.price.breakdown) ? p.price.breakdown : [];
  const rows = bd.filter((b) => isNum(b.package) && b.package !== 0).map((b) => {
    const v = eachOf(b.package);
    let name = String(b.name || '');
    name = /분산/.test(name) ? tt('분산 보상', 'Dispersal reward') : name.split(' · ')[0].replace(/\s*\(.*\)\s*$/, '');
    return `<div class="cb-pay-r"><dt>${esc(name)}</dt><dd class="num${v < 0 ? ' is-save' : ''}">${esc(v < 0 ? `−${won(-v)}` : won(v))}</dd></div>`;
  });
  bd.filter((b) => b.separate_won != null && (b.separate_won > 0 || b.kind === 'car')).forEach((b) => {
    rows.push(`<div class="cb-pay-r is-apart"><dt>${esc(b.kind === 'car' ? tt('자차', 'Car') : tt('택시', 'Taxi'))}</dt><dd class="num">${esc(apartText(b))}</dd></div>`);
  });
  const bike = bd.find((b) => /^따릉이/.test(String(b.name || '')) && isNum(b.list) && b.list > 0 && b.package === 0);
  if (bike) rows.push(`<div class="cb-pay-r is-apart"><dt>${esc(tt('따릉이 1시간권', 'Bike 1-hour pass'))}</dt><dd class="num">${esc(won(bike.list))} · ${esc(tt('기준 요금, 따로 내요', 'standard fare, paid separately'))}</dd></div>`);
  const o = homeOptions(p)[pickedIndex(p, choice)];
  if (o && isNum(o.fare_won) && !bd.some((b) => /^귀가/.test(String(b.name || '')))) {
    const ride = (o.sections || []).find((s) => RIDE.has(s.mode));
    rows.push(`<div class="cb-pay-r is-apart"><dt>${esc(ride ? rideName(ride) : tt('귀가', 'Home'))}</dt><dd class="num">${esc(won(o.fare_won))} · ${esc(tt('따로 내요', 'paid separately'))}</dd></div>`);
  }
  const off = pr.list != null && pr.save != null ? `<p class="cb-pay-off num">${esc(tt(`정가 ${won(pr.list)}보다 ${won(pr.save)} 아껴요`, `Save ${won(pr.save)} on the ${won(pr.list)} list price`))}</p>` : '';
  const why = whySentence(p);
  const tier = getLang() === 'en' ? '' : String((p.price && p.price.tier_line) || '');   // 숨은 핫플을 들러서 핫플도 싸게(#651)
  const vc = (p.stops || []).some((s) => s.item && s.item.voucher) ? VOUCHER_LINE() : '';   // 금액권(#698)
  return `<section class="cb-sec" aria-labelledby="cb-pay-h"><h2 class="cb-h" id="cb-pay-h">${esc(tt('결제', 'Payment'))}</h2>
    <dl class="cb-pay">${rows.join('')}</dl>${off}<div class="cb-pay-r cb-pay-tot"><span>${esc(tt('1인 결제', 'You pay'))}</span><b class="num">${esc(won(pr.pay))}</b></div>${vc ? `<p class="cb-why">${esc(vc)}</p>` : ''}${tier ? `<p class="cb-why">${esc(tier)}</p>` : ''}${why ? `<p class="cb-why">${esc(why)}</p>` : ''}</section>`;
}

/** 지도에 쓸 고른 귀가 구간: 선(노선 색)과 첫 승차역 이름표. sectionMarks 가 읽는 모양(start/line)으로 바꿔 준다. */
/**
 * 고른 귀가 선택지를 반영한 패키지 사본(서버 booking.apply_home_option 과 같은 규칙). 예약 화면 영수증과 예약 요청에 쓴다.
 * 택시: 귀가 대중교통 줄을 빼고 합계를 줄이며 0원 줄 { separate_won }(따로 내요)을 남긴다. 지하철·버스는 default 만 옮긴다.
 */
export function withHomePick(p, index) {
  const hp = p && (p.home_plan || (p.ride_home && p.ride_home.home_plan));
  if (!hp || index == null) return p;
  const opts = homeOptions(p);
  if (!(index >= 0 && index < opts.length) || !opts[index]) return p;
  const o = opts[index];
  const mode = modeOfOption(o);
  const out = {
    ...p, home_plan: { ...hp, home_options: opts.map((x, i) => ({ ...x, default: i === index })) },
    home_choice: { index, kind: o.kind, mode },
    stops: (p.stops || []).map((s) => (s && s.kind === 'home' && o.arrive_at ? { ...s, arrive: o.arrive_at } : s)),
  };
  if (mode === 'transit' || !p.price || !Array.isArray(p.price.breakdown)) return out;
  const home = (r) => /^(귀가|Subway home|Bus home)/.test(String(r.name || ''));
  const gone = p.price.breakdown.filter(home);
  const keep = p.price.breakdown.filter((r) => !home(r));
  const dl = gone.reduce((a, r) => a + (Number(r.list) || 0), 0);
  const dp = gone.reduce((a, r) => a + (Number(r.package) || 0), 0);
  if (mode === 'taxi' && isNum(o.fare_won) && o.fare_won > 0) keep.push({ name: tt('귀가 택시 (따로 내요)', 'Taxi home (paid separately)'), kind: 'taxi', list: 0, package: 0, separate_won: Math.round(o.fare_won), approx: o.source !== 'kakao_navi' });
  if (mode === 'car') keep.push({ name: tt('귀가 자차 (따로 내요)', 'Driving home (paid separately)'), kind: 'car', list: 0, package: 0, separate_won: isNum(o.cost_won) ? Math.round(o.cost_won) : 0, minutes: isNum(o.total_min) ? Math.round(o.total_min) : null, approx: true });
  const pr = { ...p.price, breakdown: keep };
  if (isNum(pr.list_total)) pr.list_total -= dl;
  if (isNum(pr.package_total)) pr.package_total -= dp;
  if (isNum(pr.saving)) pr.saving -= dl - dp;
  return { ...out, price: pr };
}

/**
 * 고른 귀가 한 값(화면 공용 getter): { index, mode: transit|taxi|car, label, minutes, km, depart, arrive, cost, costApprox, path }.
 * 상세 동선·귀가 상자·시간 막대·지도·예약이 모두 이 값을 쓴다. choice 를 안 주면 default(withHomePick 이 옮긴 것).
 */
export function homeChoiceOf(p, choice = null) {
  if (!p) return null;
  const opts = homeOptions(p);
  const i = pickedIndex(p, choice);
  const o = opts[i];
  if (!o) return null;
  const mode = modeOfOption(o);
  const hp = p.home_plan || (p.ride_home && p.ride_home.home_plan) || {};
  const sec = (o.sections || []).find((s) => s.mode === mode);
  const src = mode === 'car' ? hp.car : mode === 'taxi' ? hp.taxi : null;
  const kmv = src && isNum(src.distance_km) ? src.distance_km : sec && isNum(sec.distance_m) ? sec.distance_m / 1000 : null;
  const okp = Array.isArray(o.path) && o.path.length >= 2 && o.path.every((q) => Array.isArray(q) && isNum(q[0]) && isNum(q[1]));
  return {
    index: i, mode, label: mode === 'car' ? tt('자차', 'Car') : mode === 'taxi' ? tt('택시', 'Taxi') : tt('대중교통', 'Transit'),
    minutes: isNum(o.total_min) ? Math.round(o.total_min) : null, km: mode === 'transit' ? null : kmv,
    depart: o.depart_at || null, arrive: o.arrive_at || null,
    cost: mode === 'car' ? (isNum(o.cost_won) ? o.cost_won : null) : (isNum(o.fare_won) ? o.fare_won : null),
    costApprox: mode === 'car' || o.source !== 'kakao_navi', path: mode !== 'transit' && okp ? o.path : null,
  };
}

/** 따로 내는 귀가 줄의 글: '약 18,400원 · 따로 내요', '약 50분 · 유류·통행료 약 3,200원 · 따로 내요'. */
export function apartText(r) {
  if (r.kind === 'car') {
    return [r.minutes ? tt(`약 ${fmtDur(r.minutes)}`, `about ${fmtDur(r.minutes)}`) : '', r.separate_won > 0 ? tt(`유류·통행료 약 ${won(r.separate_won)}`, `fuel and tolls about ${won(r.separate_won)}`) : '', tt('따로 내요', 'paid separately')].filter(Boolean).join(' · ');
  }
  return `${r.approx ? tt('약 ', 'about ') : ''}${won(r.separate_won)} · ${tt('따로 내요', 'paid separately')}`;
}

export function homeMapOf(p, choice) {
  const o = homeOptions(p)[pickedIndex(p, choice)];
  if (!o) return null;
  const okPath = (x) => Array.isArray(x) && x.length >= 2 && x.every((q) => Array.isArray(q) && isNum(q[0]) && isNum(q[1]));
  // 택시 구간에 길이 없으면 선택지의 차 길(home_options[i].path)을 쓴다
  const secs = (o.sections || []).map((s) => ({ ...s, start: s.from_name, end: s.to_name, ...((s.mode === 'taxi' || s.mode === 'car') && !okPath(s.path) && okPath(o.path) ? { path: o.path } : {}) }));
  const first = secs.find((s) => RIDE.has(s.mode));
  const at = first && ((Array.isArray(first.path) && first.path[0]) || first.start_point);
  const label = first && at ? {
    ll: at,
    name: first.mode === 'subway' ? stn(first.from_name) : first.mode === 'taxi' ? tt('택시 타는 곳', 'Taxi pickup') : first.mode === 'car' ? tt('자차 출발', 'Drive from') : (first.from_name || ''),
    sub: o.last_departure ? tt(`막차 ${o.last_departure}`, `last ${o.last_departure}`) : rideName(first),
  } : null;
  return { option: o, sections: secs, label };
}
