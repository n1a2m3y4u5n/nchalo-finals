// 이동 중 화면(Figma 145:700 "확인 2 · 이동 중 화면")의 진행 상태, 오늘 밤 한 줄(시간 비례), 남은 일정 목록.
// 손님 쪽 체크인 API는 없다(체크인은 가게가 QR로 한다). "도착했어요/출발해요"는 이 기기의 localStorage에만 남긴다.
// AI가 제안한 일정을 "바꾸기"로 고르면 그 안도 여기에 남기고 화면만 바꿔 보인다(예약·할인·체크인은 그대로).
import { tt } from './i18n.js';
import { esc, hm, dayKey, fmtDur } from './format.js';
import { homePlanOf, lastTrainAt, destOf, ordinal } from './my-ticket.js';

const MIN = 60000;
const ms = (iso) => (iso ? new Date(iso).getTime() : NaN);
const KEY = (id) => `nchalo.move.v1.${id}`;
const blank = () => ({ arrived: [], left: [], plan: null, undo: [] });

export function loadMove(id) {
  try {
    const v = JSON.parse(localStorage.getItem(KEY(id)) || 'null');
    if (v && typeof v === 'object') return { arrived: Array.isArray(v.arrived) ? v.arrived : [], left: Array.isArray(v.left) ? v.left : [], plan: v.plan || null, undo: Array.isArray(v.undo) ? v.undo : [] };
  } catch (_) { /* 저장소가 막혀 있으면 빈 상태 */ }
  return blank();
}
export function saveMove(id, v) {
  try { localStorage.setItem(KEY(id), JSON.stringify(v)); } catch (_) { /* 저장하지 못해도 화면은 이어 간다 */ }
  window.dispatchEvent(new CustomEvent('nchalo:move', { detail: { id } }));
}
export function updateMove(id, fn) { const v = loadMove(id); fn(v); saveMove(id, v); }
/** 사람이 누른 한 걸음(도착·출발). 되돌릴 수 있게 앞 상태를 10개까지 쌓는다. */
export function stepMove(id, fn) { updateMove(id, (v) => { v.undo = [...v.undo, { arrived: v.arrived.slice(), left: v.left.slice() }].slice(-10); fn(v); }); }
export function undoMove(id) { updateMove(id, (v) => { const u = v.undo.pop(); if (u) { v.arrived = u.arrived; v.left = u.left; } }); }
export const canUndo = (id) => loadMove(id).undo.length > 0;

/** "23:46" -> ISO. 기준 시각보다 6시간 넘게 이르면 다음 날로 본다(자정 넘김). */
export function hhmmIso(t, ref) {
  if (!t || !ref) return null;
  if (/T/.test(t)) return t;
  let d = new Date(`${dayKey(ref)}T${t}:00+09:00`);
  if (Number.isNaN(d.getTime())) return null;
  if (d.getTime() < ms(ref) - 6 * 60 * MIN) d = new Date(d.getTime() + 86400000);
  return d.toISOString();
}

/** 예약 + 이 기기의 진행 상태(도착·출발) + 고른 AI 안을 합친 "보이는 예약". 서버 예약은 바꾸지 않는다. */
export function moveView(b) {
  const st = loadMove(b.booking_id);
  const server = b.checkins || [];
  const reached = new Set([...server.map((c) => c.stop_index), ...st.arrived.map((a) => a.i)]);
  let pkg = b.package;
  let stops = pkg.stops || [];
  if (st.plan && Array.isArray(st.plan.stops)) {
    const ref = (stops[0] && stops[0].eta) || (b.departure && b.departure.depart_at) || new Date().toISOString();
    // 지나온 곳은 그대로, 남은 곳은 안에서 빠진 곳(changes.from)만 빼고, 안의 가게를 시각 순으로 넣는다.
    const keep = stops.filter((s) => reached.has(s.index));
    const gone = new Set((st.plan.changes || []).map((c) => c.from).filter(Boolean));
    const optNames = new Set(st.plan.stops.map((s) => s.name));
    const names = new Set(keep.map((s) => s.name));
    const base = keep.length ? Math.max(...keep.map((s) => s.index)) + 1 : 0;
    const rest = stops.filter((s) => !reached.has(s.index) && !gone.has(s.name) && !optNames.has(s.name));
    const added = st.plan.stops.filter((s) => !names.has(s.name) && typeof s.lat === 'number')
      .map((s) => { const o = stops.find((x) => x.name === s.name); return { ...(o || {}), name: s.name, poi_kind: s.kind || (o && o.poi_kind), lat: s.lat, lng: s.lng, eta: hhmmIso(s.time, ref) || (o && o.eta), local: !o }; });
    const later = [...rest, ...added].sort((a, c) => ms(a.eta) - ms(c.eta)).map((s, k) => ({ ...s, index: base + k }));
    stops = [...keep, ...later];
    pkg = { ...pkg, stops };
    const hp = homePlanOf(b);
    if (hp && st.plan.last_train) pkg.home_plan = { ...hp, last_train: st.plan.last_train, station: st.plan.station || hp.station, leave_by: hhmmIso(st.plan.leave_by, ref) || hp.leave_by };
    const dest = destOf(b);
    if (st.plan.arrive_home && dest && dest.kind === 'home') pkg.home = { ...(pkg.home || {}), name: dest.full, arrive: hhmmIso(st.plan.arrive_home, ref) };
  }
  const checkins = [...server];
  st.arrived.forEach((a) => { if (!server.some((c) => c.stop_index === a.i)) checkins.push({ stop_index: a.i, at: a.at, local: true }); });
  return { ...b, package: pkg, checkins, move: { left: new Set(st.left), plan: st.plan } };
}

/** 지금 단계: 어느 가게로 걷는 중(walk)인지, 어느 가게에 머무는 중(stay)인지. 다 끝났으면 null. */
export function phaseOf(v) {
  const reached = (v.checkins || []).map((c) => c.stop_index);
  const maxR = reached.length ? Math.max(...reached) : -1;
  const left = v.move ? v.move.left : new Set();
  for (const s of v.package.stops || []) {
    if (typeof s.lat !== 'number' || typeof s.lng !== 'number' || s.index < maxR) continue;
    if (s.index === maxR) { if (left.has(s.index)) continue; const c = v.checkins.find((x) => x.stop_index === s.index); return { kind: 'stay', stop: s, since: c ? ms(c.at) : Date.now() }; }
    return { kind: 'walk', stop: s };
  }
  return null;
}
export const afterStop = (v, s) => (v.package.stops || []).find((x) => x.index > s.index && typeof x.lat === 'number') || null;

const stnName = (s) => (s ? (/역$/.test(s) ? s : tt(`${s}역`, `${s} Stn`)) : '');
const lineName = (hp) => {
  // ODsay 경로(#296)가 있으면 타는 역의 실제 첫 노선. 없으면 막차 시간표의 노선.
  const r = hp && hp.route && Array.isArray(hp.route.sections) ? hp.route.sections.find((x) => x && x.mode === 'subway' && x.line) : null;
  if (r) return String(r.line).replace(/\((급행|일반|직행)\)/, ' $1');
  const l = hp && hp.detail && Array.isArray(hp.detail.lines) ? hp.detail.lines[0] : null; return l ? (/^\d+$/.test(String(l)) ? tt(`${l}호선`, `Line ${l}`) : String(l)) : tt('지하철', 'Subway'); };

/**
 * 오늘 밤 구간(시간 순). kind: past | walk | stay | wait | ride. 알 수 없는 시각은 지어내지 않고 그 구간을 뺀다.
 * walkCur: 지금 걷는 구간(분, /api/route), legs: 정거장 index -> 다음 정거장까지 걸음(분).
 */
export function nightModel(v, phase, walkCur, legs, now) {
  const hp = homePlanOf(v);
  const dest = destOf(v);
  const stops = (v.package.stops || []).filter((s) => typeof s.lat === 'number' && s.index >= phase.stop.index);
  const dep = v.departure ? ms(v.departure.depart_at) : NaN;
  const segs = [];
  let start;
  let at; // 지금 정거장에 도착하는(했던) 시각
  if (phase.kind === 'walk') {
    let arrive = ms(phase.stop.eta);
    if (walkCur != null) arrive = Math.max(Number.isFinite(arrive) ? arrive : 0, now + walkCur * MIN);
    if (!Number.isFinite(arrive) || arrive < now) arrive = now + (walkCur || 0) * MIN;
    start = Number.isFinite(dep) && dep < now ? dep : now;
    if (now > start) segs.push({ a: start, b: now, kind: 'past' });
    segs.push({ a: now, b: arrive, kind: 'walk', cur: true });
    at = arrive;
  } else {
    at = Math.min(phase.since, now);
    start = Number.isFinite(dep) && dep < at ? dep : at;
    if (at > start) segs.push({ a: start, b: at, kind: 'past' });
  }
  let t = at;
  let leaveLast = null;
  for (let k = 0; k < stops.length; k += 1) {
    const s = stops[k];
    const nx = stops[k + 1];
    const w = legs.get(s.index) || 0;
    if (nx) {
      const eta = ms(nx.eta);
      let leave = Math.max(t, Number.isFinite(eta) ? eta - w * MIN : t);
      if (phase.kind === 'stay' && k === 0) leave = Math.max(leave, now); // 머무는 시간이 지났으면 지금 나가는 것으로
      segs.push({ a: t, b: leave, kind: 'stay', s });
      if (w) segs.push({ a: leave, b: leave + w * MIN, kind: 'walk', to: nx, min: Math.max(1, Math.round(w)) });
      t = Math.max(Number.isFinite(eta) ? eta : 0, leave + w * MIN);
    } else {
      let leave = null;
      if (hp && hp.mode === 'subway' && hp.leave_by) leave = ms(hp.leave_by) - (hp.walk_min || 0) * MIN;
      else if (hp && hp.mode === 'taxi_share' && v.package.ride_home && v.package.ride_home.depart) leave = ms(v.package.ride_home.depart);
      leave = Number.isFinite(leave) ? Math.max(t, leave) : t;
      if (phase.kind === 'stay' && k === 0) leave = Math.max(leave, now);
      segs.push({ a: t, b: leave, kind: 'stay', s });
      t = leave;
      leaveLast = leave;
    }
  }
  let train = null;
  if (hp && hp.mode === 'subway' && hp.station) {
    const wm = Math.round(hp.walk_min || 0);
    if (wm) segs.push({ a: t, b: t + wm * MIN, kind: 'walk', toStation: true, min: wm });
    const reach = t + wm * MIN;
    const lt = ms(lastTrainAt(hp));
    if (Number.isFinite(lt)) {
      const tAt = Math.max(lt, reach);
      if (tAt > reach) segs.push({ a: reach, b: tAt, kind: 'wait' });
      const arr = dest && dest.kind === 'home' ? ms(dest.at) : NaN;
      train = { at: tAt, margin: Math.round((lt - reach) / MIN), station: stnName(hp.station), line: lineName(hp), dir: hp.direction || '' };
      if (Number.isFinite(arr) && arr > tAt) segs.push({ a: tAt, b: arr, kind: 'ride', label: train.line });
    }
  } else if (hp && hp.mode === 'taxi_share' && v.package.ride_home && v.package.ride_home.depart) {
    const d0 = Math.max(ms(v.package.ride_home.depart), t);
    const m = v.package.ride_home.minutes || 0;
    if (m) segs.push({ a: d0, b: d0 + m * MIN, kind: 'ride', label: tt('택시', 'Taxi') });
    train = { at: d0, taxi: true };
  }
  const end = Math.max(...segs.map((x) => x.b));
  return { segs, start, end, now, stops, train, dest, hp, leaveLast, phase };
}

const minLabel = (m) => fmtDur(m);
export const spanText = (a, b) => { const m = Math.round((b - a) / MIN); return m <= 0 ? '' : fmtDur(m); };
const textW = (s) => [...s].reduce((n, c) => n + (/[ㄱ-힣]/.test(c) ? 15 : 9), 0) + 14;

/** 시간 비례 한 줄. 위치는 %로 두고(크기가 바뀌어도 맞음), 글자를 넣을지만 실제 폭 W로 판단한다. */
export function barHTML(m, W) {
  const span = Math.max(m.end - m.start, MIN);
  const pc = (t) => ((t - m.start) / span) * 100;
  const segs = m.segs.filter((s) => s.b > s.a);
  const out = segs.map((s, i) => {
    const l = pc(s.a);
    const w = pc(s.b) - l;
    const cls = s.kind === 'stay' ? `mv-stay-${s.s.index % 2 ? 'b' : 'a'}` : `mv-${s.kind}`;
    const px = (w / 100) * W - 2;
    let label = '';
    if (s.kind === 'stay' || s.kind === 'ride') {
      const name = s.kind === 'stay' ? ordinal(s.s.index) : s.label;
      const full = `${name} ${minLabel(Math.round((s.b - s.a) / MIN))}`;
      label = textW(full) <= px ? full : textW(name) <= px ? name : '';
    }
    const ends = `${i === 0 ? ' mv-first' : ''}${i === segs.length - 1 ? ' mv-last' : ''}`;
    return `<i class="mv-seg ${cls}${ends}" style="left:calc(${l.toFixed(2)}% + 1px);width:max(3px, calc(${w.toFixed(2)}% - 2px))">${label ? `<b>${esc(label)}</b>` : ''}</i>`;
  });
  const nx = Math.min(Math.max(pc(m.now), 0), 100);
  return `${out.join('')}<span class="mv-needle" style="left:calc(${nx.toFixed(2)}% - 1.5px)"></span>`;
}
export const needlePct = (m) => Math.min(Math.max(((m.now - m.start) / Math.max(m.end - m.start, MIN)) * 100, 0), 100);

/** 한 줄 아래 양 끝 글자: 시작(공연 끝/출발)과 도착(집 또는 막차). */
export function endsText(v, m) {
  const left = `${hm(new Date(m.start).toISOString())} ${v.event_id ? tt('공연 끝', 'Show ends') : tt('출발', 'Start')}`;
  let right = '';
  if (m.dest && m.dest.kind === 'home' && m.dest.at) right = tt(`${hm(m.dest.at)} ${m.dest.name} 도착`, `${hm(m.dest.at)} arrive ${m.dest.name}`);
  else if (m.train && !m.train.taxi) right = tt(`${hm(new Date(m.train.at).toISOString())} ${m.train.station} 막차`, `${hm(new Date(m.train.at).toISOString())} last train`);
  else if (m.train && m.train.taxi) right = tt(`${hm(new Date(m.train.at).toISOString())} 택시 출발`, `${hm(new Date(m.train.at).toISOString())} taxi`);
  return [left, right];
}
