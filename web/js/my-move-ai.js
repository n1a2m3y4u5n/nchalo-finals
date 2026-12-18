// 이동 중 화면의 AI 도움 (Figma 145:700 아래 줄: 181:8 지도 위 "AI에게 묻기", 181:154 막힘 알림, 181:336 대화로 일정 바꾸기,
// 181:535 "막차에서 거꾸로" 설명, PC 184:3·184:197, 태블릿 184:408).
// POST /api/concierge {messages, booking_id, position?} -> {reply, cards}. cards: replan(참고용 안), modes(이동 수단 비교). contracts/api.md.
// 서버에 "적용" API는 없다. "이 일정으로 바꾸기"는 이 기기에서 보이는 일정만 바꾼다(my-move.js). 교통 상황 피드는 지어내지 않는다:
// 막힘 알림은 손님이 "길이 막혀요"를 고르거나, 이동 수단 비교에서 막차 여유가 10분 아래로 떨어질 때만 띄운다(시연은 ?demo=jam).
// AI가 먼저 거는 말(확인 15, 257:2665~257:3404): 이 화면의 일정 모델(nightModel)로 1분마다 막차 여유를 다시 세고,
// 처음 15분 아래로 내려가면 0.6초 뒤 같은 알림 시트를 스스로 연다. 예약 하나에 한 번만(localStorage). 시각과 여유만 보고, 교통은 지어내지 않는다.
import { askableStops, parseShift, shiftCardHTML, sendShiftCard } from './change-req.js';
import { tt, getLang } from './i18n.js';
import { esc, hm, fmtDur } from './format.js';
import { ICON, toast } from './ui.js';
import { api, hasEndpoint } from './api.js';
import { streamConcierge, createLive, liveHTML } from './ai-live.js';
import { barHTML, endsText, updateMove } from './my-move.js';
import { packageArea } from './conditions.js';
import { traceHTML, onTraceClick } from './ai-trace.js';
import { PRE_TRIP_ASKS, shouldUsePosition, bookingPinnedHTML, ensureTripChatStyle } from './trip-chat.js';

const MIN = 60000;
const TIMEOUT_MS = 25000;
const AUTO_MIN = 15; // 막차 여유가 이 분 아래로 처음 내려가면 AI가 먼저 말을 건다
const AUTO_EVERY = 60000;
const autoKey = (id) => `nchalo.ai.auto.v1.${id}`;
const autoMem = new Set(); // 저장소가 막힌 기기에서도 이 탭에서는 한 번만
const autoDone = (id) => { if (autoMem.has(id)) return true; try { return !!localStorage.getItem(autoKey(id)); } catch (_) { return false; } };
const autoMark = (id) => { autoMem.add(id); try { localStorage.setItem(autoKey(id), new Date().toISOString()); } catch (_) { /* 이 탭에서만 기억 */ } };
const t2 = (t) => hm(new Date(t).toISOString());
const short = (name) => String(name || '').replace(/^\S+\s(?=\S)/, (w) => (/^(방이|송리단|석촌|잠실)\s$/.test(w) ? '' : w));
const MODE = { walk: [ICON.walk, '걸어서'], bike: [ICON.bike, '따릉이'], subway: [ICON.train, '지하철'], bus: [ICON.bus, '버스'], taxi: [ICON.car, '택시'] };
const ASKS = [
  ['jam', '길이 막혀요', '앞길이 막혀요. 이대로면 늦어질 것 같아요. 막차를 탈 수 있게 남은 일정을 다시 짜 줘.'],
  ['add', '한 곳 더 가고 싶어요', '다음 가게 말고 술집 한 곳 더 가고 싶어. 막차는 꼭 타야 해.'],
  ['why', '왜 이 시각에 나가야 해요?', '왜 이 시각에 지금 가게에서 나가야 해?'],
  ['modes', '지금 어떻게 가는 게 제일 빨라요?', '지금 위치에서 다음 곳까지 걷기, 따릉이, 버스, 택시 중 뭐가 제일 빨라?'],
  ['shift', '가게 도착 시간을 바꾸고 싶어요', '가게 도착 시간을 바꾸고 싶어요'], // #703: 사장님께 시간 변경 요청(서버 AI를 부르지 않는다)
];

export const aiPillHTML = () => `<button type="button" class="mv-ai" data-ai-open>${ICON.chat}<span>${esc(tt('AI에게 묻기', 'Ask AI'))}</span></button>`;

const marginHTML = (m, strong, warn = true) => (m == null ? '-' : m < 0 ? `<span class="ai-bad">${esc(tt('놓침', 'Missed'))}</span>` : strong ? `<b class="${warn && m < 10 ? 'ai-bad' : 'ai-good'}">${esc(fmtDur(m))}</b>` : esc(fmtDur(m)));
const optIcon = (o) => (/따릉이|자전거/.test(o.label) ? ICON.bike : /택시/.test(o.label) ? ICON.car : /버스/.test(o.label) ? ICON.bus : ICON.walk);

/** 고정 · 지금 일정 (대화 판 맨 위): 지금 시각, 시간 비례 한 줄, 남은 곳 한 줄. */
function pinnedHTML(b, m) {
  const [, endR] = endsText(b, m);
  const parts = m.segs.filter((s) => s.kind === 'stay').map((s) => `${t2(s.a)} ${short(s.s.name)}`);
  if (m.train && !m.train.taxi) parts.push(tt(`${t2(m.train.at)} 막차`, `${t2(m.train.at)} last train`));
  return `<div class="ai-pin">
    <p class="ai-pin-top num"><b>${esc(tt(`지금 ${t2(m.now)}`, `Now ${t2(m.now)}`))}</b><span>${esc(endR)}</span></p>
    <div class="mv-bar" aria-hidden="true">${barHTML(m, 342)}</div>
    <p class="ai-pin-line num">${parts.map((p, i) => (i === 0 ? `<b>${esc(p)}</b>` : esc(p))).join('<span aria-hidden="true">  ·  </span>')}</p>
  </div>`;
}

/** "바뀐 일정" 카드 (181:336): 빠지는 곳은 줄 긋기, 더해지는 곳은 강조, 막차 여유 변화, 이 일정으로 바꾸기. */
function planCardHTML(card, oi, m, ci) {
  const o = card.options[oi];
  const gone = new Set((o.changes || []).map((c) => c.from).filter(Boolean));
  const optNames = new Set(o.stops.map((s) => s.name));
  const rows = [];
  m.segs.filter((s) => s.kind === 'stay').forEach((s) => {
    const name = s.s.name;
    if (gone.has(name)) rows.push({ at: s.a, html: `<li class="ai-row gone"><span class="num">${esc(t2(s.a))}</span><s>${esc(name)}</s><em>${esc(tt('빠져요', 'Removed'))}</em></li>` });
    else if (!optNames.has(name)) rows.push({ at: s.a, html: `<li class="ai-row"><span class="num">${esc(t2(s.a))}</span><b>${esc(name)}</b><em class="num">${esc(span(s.a, s.b))}</em></li>` });
  });
  const base = m.segs.length ? m.segs[0].a : Date.now();
  const toMs = (hhmm) => { if (!hhmm) return NaN; const d = new Date(base); const [h, mm] = hhmm.split(':').map(Number); const k = new Date(`${new Date(d.getTime() + 9 * 3600e3).toISOString().slice(0, 10)}T${String(h).padStart(2, '0')}:${String(mm).padStart(2, '0')}:00+09:00`).getTime(); return k < base - 6 * 3600e3 ? k + 86400e3 : k; };
  o.stops.forEach((s, i) => {
    const a = toMs(s.time);
    const nx = o.stops[i + 1];
    const end = nx ? toMs(nx.time) : toMs(o.leave_by) - ((m.hp && m.hp.walk_min) || 0) * MIN;
    const stay = Number.isFinite(end) && end > a ? Math.round((end - a) / MIN) : null;
    const added = !m.segs.some((x) => x.kind === 'stay' && x.s.name === s.name);
    rows.push({ at: a, html: `<li class="ai-row${added ? ' add' : ''}"><span class="num">${esc(s.time || '')}</span><b>${esc(s.name)}</b><em class="num">${esc(stay ? (added ? tt(`${fmtDur(stay)} 머물러요`, `${fmtDur(stay)} stay`) : fmtDur(stay)) : (added ? tt('더해져요', 'Added') : ''))}</em></li>` });
  });
  rows.sort((x, y) => (x.at || 0) - (y.at || 0));
  const cur = card.current || {};
  const stn = o.station || cur.station;
  const tr = o.last_train || cur.last_train;
  if (tr) rows.push({ html: `<li class="ai-row"><span class="num">${esc(tr)}</span><b>${esc(tt(`${stn ? `${String(stn).replace(/역$/, '')}역 ` : ''}막차`, 'Last train'))}</b><em class="num">${esc(tt('여유 ', 'Spare '))}${marginHTML(cur.last_train_margin_min, false)} → ${marginHTML(o.last_train_margin_min, true)}</em></li>` });
  return `<div class="ai-card ai-plan">
    <p class="ai-card-h">${esc(card.options.length > 1 ? tt(`바뀐 일정 · ${o.label}`, `New plan · ${o.label}`) : tt('바뀐 일정', 'New plan'))}</p>
    <ol>${rows.map((r) => r.html).join('')}</ol>
    ${(card.notes || []).length ? `<p class="ai-note">${esc(card.notes[card.notes.length - 1])}</p>` : ''}
    <button type="button" class="mv-primary" data-ai-apply="${ci}:${oi}">${esc(tt('이 일정으로 바꾸기', 'Use this plan'))}</button>
  </div>`;
}
function span(a, b) { const x = Math.round((b - a) / MIN); return x <= 0 ? '' : fmtDur(x); }

/** 이동 수단 비교 카드: 빠른 순. 근사값은 "약"을 붙인다. */
export function modesCardHTML(card) {
  return `<div class="ai-card ai-modes"><p class="ai-card-h">${esc(card.to ? tt(`${card.to}까지`, `To ${card.to}`) : tt('이동 수단 비교', 'Ways to go'))}</p><ol>${card.items.map((it) => {
    const [ico, name] = MODE[it.mode] || [ICON.route, it.mode];
    const sub = [it.arrive ? tt(`${it.arrive} 도착`, `arrive ${it.arrive}`) : '', it.fare_won ? tt(`${Number(it.fare_won).toLocaleString('ko-KR')}원`, `₩${Number(it.fare_won).toLocaleString('en-US')}`) : '', it.note || ''].filter(Boolean).join(' · ');
    const mg = it.last_train_margin_min;
    return `<li class="ai-mode"><span class="ai-mode-i">${ico}</span><span><b>${esc(tt(name, it.mode))}</b>${sub ? `<small>${esc(sub)}</small>` : ''}</span><span class="num"><b>${esc(tt(`${it.approx ? '약 ' : ''}${fmtDur(it.minutes)}`, `${it.approx ? '~' : ''}${fmtDur(it.minutes)}`))}</b>${mg != null ? `<small class="${mg < 10 ? 'ai-bad' : ''}">${esc(mg < 0 ? tt('막차 놓침', 'misses last train') : tt(`막차 여유 ${fmtDur(mg)}`, `${fmtDur(mg)} to last train`))}</small>` : ''}</span></li>`;
  }).join('')}</ol></div>`;
}

/** 이동 중 모델 없이(예약 상세 등) 보여 주는 참고용 일정 변경 카드. */
export function bookingPlanCardHTML(card, oi) {
  const o = card.options[oi];
  const cur = card.current || {};
  const rows = (o.stops || []).map((s) => `<li class="ai-row"><span class="num">${esc(s.time || '')}</span><b>${esc(s.name || '')}</b><em></em></li>`);
  const stn = o.station || cur.station;
  const tr = o.last_train || cur.last_train;
  if (tr) rows.push(`<li class="ai-row"><span class="num">${esc(tr)}</span><b>${esc(tt(`${stn ? `${String(stn).replace(/역$/, '')}역 ` : ''}막차`, 'Last train'))}</b><em class="num">${esc(tt('여유 ', 'Spare '))}${marginHTML(o.last_train_margin_min, true)}</em></li>`);
  return `<div class="ai-card ai-plan">
    <p class="ai-card-h">${esc(card.options.length > 1 ? tt(`참고 일정 · ${o.label}`, `Suggested plan · ${o.label}`) : tt('참고 일정', 'Suggested plan'))}</p>
    <ol>${rows.join('')}</ol>
    ${(card.notes || []).length ? `<p class="ai-note">${esc(card.notes[card.notes.length - 1])}</p>` : ''}
  </div>`;
}

async function readPosition() {
  try {
    if (!navigator.geolocation || !navigator.permissions) return null;
    const st = await navigator.permissions.query({ name: 'geolocation' });
    if (st.state !== 'granted') return null; // 묻는 창을 띄우지 않는다. 없으면 서버가 마지막 체크인·출발지를 쓴다
    return await new Promise((res) => navigator.geolocation.getCurrentPosition((p) => res({ lat: p.coords.latitude, lng: p.coords.longitude }), () => res(null), { timeout: 3000, maximumAge: 60000 }));
  } catch (_) { return null; }
}

/** POST /api/concierge(booking_id 포함). usePosition=false(미래 예약 등)면 위치를 읽지 않는다. */
export async function requestBookingConcierge(b, messages, { ruleOnly = false, onEvent = null, usePosition = true } = {}) {
  if (!(await hasEndpoint('/api/concierge'))) throw new Error('no_ai');
  const pos = usePosition ? await readPosition() : null;
  const at = packageArea(b && b.package);
  const body = {
    messages,
    area: (at && at.area) || 'jamsil',
    ...(at && at.center ? { center: at.center } : {}),
    lang: getLang(),
    booking_id: b.booking_id,
    ...(pos ? { position: pos } : {}),
    ...(ruleOnly ? { rule_only: true } : {}),
  };
  const t0 = Date.now();
  if (onEvent) { // 스트림(#378)으로 진행을 받는다. 못 쓰면 아래 일반 요청으로(남은 시간 안에서)
    try { return await streamConcierge(body, onEvent, { timeout: TIMEOUT_MS }); } catch (e) { if (!e || !e.stream) throw e; }
  }
  return Promise.race([api.post('/api/concierge', body), new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), Math.max(3000, TIMEOUT_MS - (Date.now() - t0))))]);
}

/** "막차에서 거꾸로" (181:535): 예약 일정에서 막차 시각부터 거꾸로 센다. 서버 답이 아니라 화면이 가진 일정으로 만든다. */
function backCardHTML(m) {
  if (!m.train || m.train.taxi) return '';
  const rows = [[m.train.at, tt(`${m.train.station} ${m.train.line} 막차`, 'Last train'), '', 'train']];
  const segs = m.segs.filter((s) => s.kind === 'stay' || s.kind === 'walk');
  for (let i = segs.length - 1; i >= 0; i -= 1) {
    const s = segs[i];
    if (s.kind === 'walk' && !s.cur) rows.push([s.b, s.toStation ? tt(`${m.train.station} 도착`, 'At the station') : tt(`${short(s.to.name)} 도착`, `At ${s.to.name}`), tt(`걸어서 ${fmtDur(s.min)}`, `${fmtDur(s.min)} walk`)]);
    if (s.kind === 'stay') rows.push([s.b, tt(`${short(s.s.name)}에서 나가기`, `Leave ${s.s.name}`), i === segs.length - 1 || segs[i + 1].kind !== 'stay' ? tt(`${fmtDur(Math.round((s.b - s.a) / MIN))} 머물기`, `${fmtDur(Math.round((s.b - s.a) / MIN))} stay`) : '', s.s.index === m.phase.stop.index ? 'hi' : '']);
    if (s.kind === 'stay' && s.s.index === m.phase.stop.index) break;
  }
  return `<div class="ai-card ai-back"><p class="ai-card-h">${esc(tt('막차에서 거꾸로', 'Back from the last train'))}</p><ol>${rows.map(([at, label, r, cls]) => `<li class="ai-row ${cls || ''}"><span class="num">${esc(t2(at))}</span><b>${esc(label)}</b><em>${esc(r)}</em></li>`).join('')}</ol></div>`;
}

/** 막힘 알림 시트 (181:154). */
function alertHTML(card, m, hurry, pro) {
  if (pro) return proAlertHTML(card, pro);
  const cur = card.current || {};
  const planned = m.dest && m.dest.kind === 'home' && m.dest.at ? new Date(m.dest.at).getTime() : NaN;
  const toMs = (s) => { if (!s || !Number.isFinite(planned)) return NaN; const [h, mm] = s.split(':').map(Number); const d = new Date(planned); const k = new Date(`${new Date(d.getTime() + 9 * 3600e3).toISOString().slice(0, 10)}T${String(h).padStart(2, '0')}:${String(mm).padStart(2, '0')}:00+09:00`).getTime(); return k - planned > 12 * 3600e3 ? k - 86400e3 : k; };
  const late = Math.round((toMs(cur.arrive_home) - planned) / MIN);
  const missed = cur.last_train_margin_min != null && cur.last_train_margin_min < 0;
  const title = missed ? tt('앞길이 막혀 막차보다 늦어져요', 'Traffic ahead: you would miss the last train') : late > 0 ? tt(`앞길이 막혀 ${fmtDur(late)} 늦어져요`, `Traffic ahead: ${fmtDur(late)} late`) : tt('앞길이 막혀 조금 늦어져요', 'Traffic ahead: a little late');
  const stn = cur.station ? `${String(cur.station).replace(/역$/, '')}역 ` : '';
  const sub = `${cur.arrive_home ? esc(tt(`그대로 가면 ${cur.arrive_home} 도착,`, `As is, you arrive ${cur.arrive_home},`)) : ''} ${missed ? `<b class="ai-bad">${esc(tt(`${stn}막차 ${cur.last_train || ''}을 놓쳐요.`, `and miss the ${cur.last_train || ''} last train.`))}</b>` : cur.last_train_margin_min != null ? esc(tt(`막차 여유는 ${fmtDur(cur.last_train_margin_min)}이에요.`, `${fmtDur(cur.last_train_margin_min)} to the last train.`)) : ''}`;
  return `<div class="ai-alert" role="dialog" aria-modal="true" aria-labelledby="ai-alert-h">
    <span class="ai-grab" aria-hidden="true"></span>
    <p class="ai-alert-h" id="ai-alert-h"><img class="ai-malang" src="assets/mascot/malang-${hurry ? 'hurry' : 'jam'}.svg" alt="" width="40" height="40"><span>${esc(title)}</span></p>
    <p class="ai-alert-sub num">${sub}</p>
    ${optsHTML(card)}
    ${(card.notes || []).length ? `<p class="ai-note">${esc(card.notes[card.notes.length - 1])}</p>` : ''}
    <div class="ai-alert-btns"><button type="button" class="mv-primary" data-ai-take>${esc(tt('이걸로 바꿀게요', 'Switch to this'))}</button><button type="button" class="mv-late" data-ai-keep>${esc(tt('그대로 갈게요', 'Keep going as is'))}</button></div>
  </div>`;
}

const optsHTML = (card) => {
  const cur = card.current || {};
  return `<div class="ai-opts" role="radiogroup" aria-label="${esc(tt('바꿀 안', 'Options'))}">${card.options.map((o, i) => `<button type="button" role="radio" aria-checked="${i === 0}" class="ai-opt${i === 0 ? ' on' : ''}" data-ai-pick="${i}">
      <span class="ai-opt-h"><i class="ai-radio" aria-hidden="true"></i>${optIcon(o)}<b>${esc(o.label)}</b></span>
      <span class="ai-cmp num"><span>${esc(tt('도착', 'Arrive'))}</span><span>${esc(cur.arrive_home || '-')}  →  <b class="ai-good">${esc(o.arrive_home || '-')}</b></span></span>
      <span class="ai-cmp num"><span>${esc(tt('막차 여유', 'Last train'))}</span><span>${marginHTML(cur.last_train_margin_min, false)}  →  ${marginHTML(o.last_train_margin_min, true, false)}</span></span>
    </button>`).join('')}</div>`;
};

/** AI가 먼저 거는 말 (257:2847): 막차 여유가 줄어든 순간 스스로 열린 시트. card 가 없으면 찾는 중(wait) 또는 안 없음. */
function proAlertHTML(card, pro) {
  const n = pro.margin;
  const title = n < 0 ? tt('이대로면 막차를 놓칠 수 있어요', 'You may miss the last train') : tt(`막차 여유가 ${fmtDur(n)}으로 줄었어요`, `Only ${fmtDur(n)} to the last train`);
  const stn = pro.station || tt('타는 역', 'the station');
  const lead = n < 0 ? esc(tt(`지금 속도면 ${stn} 막차보다 ${fmtDur(-n)} 늦어요.`, `At this pace you reach ${stn} ${fmtDur(-n)} after the last train.`))
    : `${esc(tt(`지금 속도면 ${stn} 막차까지 여유가 `, 'At this pace you have '))}<span class="ai-bad">${esc(fmtDur(n))}</span>${esc(tt('이에요.', ` to the last train at ${stn}.`))}`;
  const tail = card ? tt(' 남은 일정을 줄인 안을 찾아 봤어요.', ' Here is a shorter plan for the rest.') : '';
  let mid = '';
  if (pro.wait) mid = `<p class="ai-alert-wait" role="status">${esc(tt('남은 일정을 줄인 안을 찾고 있어요', 'Looking for a shorter plan'))}</p>`;
  else if (!card) mid = `<p class="ai-alert-wait">${esc(pro.reply || tt('지금은 줄인 안을 찾지 못했어요. 가게에서 조금 일찍 나서 주세요.', 'No shorter plan right now. Please leave a little earlier.'))}</p>`;
  return `<div class="ai-alert" role="dialog" aria-modal="true" aria-labelledby="ai-alert-h">
    <span class="ai-grab" aria-hidden="true"></span>
    <p class="ai-alert-h" id="ai-alert-h"><img class="ai-warn" src="assets/trace/warn.svg" alt="" width="22" height="22"><span>${esc(title)}</span></p>
    <p class="ai-alert-sub num">${lead}${esc(tail)}</p>
    ${pro.res ? traceHTML(pro.res, { key: 'alert', verb: '찾았어요', count: true }) : ''}
    ${mid}
    ${card ? optsHTML(card) : ''}
    ${card && (card.notes || []).length ? `<p class="ai-note">${esc(card.notes[card.notes.length - 1])}</p>` : ''}
    <div class="ai-alert-btns">${card ? `<button type="button" class="mv-primary" data-ai-take>${esc(tt('이걸로 바꿀게요', 'Switch to this'))}</button>` : ''}<button type="button" class="mv-late" data-ai-keep>${esc(tt('그대로 갈게요', 'Keep going as is'))}</button></div>
  </div>`;
}

/** 이동 중 화면에 AI 도움을 붙인다. getModel: 지금 오늘 밤 구간(my-walk mountWalk().model). */
export function mountAi(el, b, getModel) {
  const pill = el.querySelector('[data-ai-open]');
  if (!pill) return { dispose() {} };
  let layer = null;
  let chat = [];
  let busy = false;
  let alive = true;

  const close = () => { if (layer) { layer.remove(); layer = null; } pill.focus({ preventScroll: true }); };
  const onKey = (e) => { if (e.key === 'Escape' && layer) close(); };
  document.addEventListener('keydown', onKey);

  function apply(o) {
    updateMove(b.booking_id, (v) => { v.plan = { label: o.label, changes: o.changes || [], stops: o.stops, arrive_home: o.arrive_home, last_train: o.last_train, station: o.station, leave_by: o.leave_by, last_train_margin_min: o.last_train_margin_min }; });
    const mg = o.last_train_margin_min;
    toast(mg != null && mg >= 0 ? tt(`일정을 바꿨어요. 막차 여유 ${fmtDur(mg)}이에요`, `Plan changed. ${fmtDur(mg)} to the last train`)
      : tt('바꾼 일정으로 보여 드려요. 새 가게는 예약 할인·체크인에 들어 있지 않아요.', 'Showing the new plan. New places are not covered by the booking discount or check-in.'));
  }

  function openAlert(card, hurry, pro = null) {
    if (layer) layer.remove();
    layer = document.createElement('div');
    layer.className = 'ai-layer is-alert';
    if (pro) layer.dataset.pro = '1';
    layer.innerHTML = `<div class="ai-scrim" data-ai-close></div>${alertHTML(card, getModel(), hurry, pro)}`;
    el.appendChild(layer);
    let pick = 0;
    layer.addEventListener('click', (e) => {
      if (onTraceClick(e)) return;
      const t = e.target.closest('[data-ai-pick],[data-ai-take],[data-ai-keep],[data-ai-close]');
      if (!t) return;
      if (t.hasAttribute('data-ai-pick')) {
        pick = Number(t.dataset.aiPick);
        layer.querySelectorAll('[data-ai-pick]').forEach((x, i) => { x.classList.toggle('on', i === pick); x.setAttribute('aria-checked', String(i === pick)); });
      } else if (t.hasAttribute('data-ai-take')) { const o = card.options[pick]; close(); apply(o); } else close();
    });
    (layer.querySelector('[data-ai-take]') || layer.querySelector('[data-ai-keep]')).focus({ preventScroll: true });
  }

  function chatBody() {
    if (!chat.length) return `<ul class="ai-asks">${ASKS.filter((a) => a[0] !== 'shift' || askableStops(b).length).map(([k, label]) => `<li><button type="button" data-ai-ask="${k}">${esc(tt(label, label))}${ICON.chevR}</button></li>`).join('')}</ul>`;
    return chat.map((c, k) => {
      if (c.role === 'user') return `<p class="ai-me">${esc(c.content)}</p>`;
      if (c.pending) return `<div class="ai-say" data-ai-live>${liveHTML(c.live && c.live.state)}</div>`; // 답을 기다리는 동안 AI가 하는 일(#378)
      return `<div class="ai-say">${c.trace ? traceHTML(c.trace, { key: String(k), open: !!c.traceOpen, count: true }) : ''}${c.content ? `<p>${esc(c.content)}</p>` : ''}${c.html || ''}</div>`;
    }).join('');
  }
  function paintChat() {
    if (!layer || !layer.classList.contains('is-chat')) return;
    const box = layer.querySelector('[data-ai-log]');
    box.innerHTML = chatBody();
    box.scrollTop = box.scrollHeight;
  }

  function openChat() {
    if (layer) layer.remove();
    layer = document.createElement('div');
    layer.className = 'ai-layer is-chat';
    layer.innerHTML = `<div class="ai-scrim" data-ai-close></div>
      <section class="ai-panel" role="dialog" aria-modal="true" aria-labelledby="ai-h">
        <header class="ai-head"><span class="ai-grab" aria-hidden="true"></span><div><h2 id="ai-h">${esc(tt('AI에게 묻기', 'Ask AI'))}</h2><button type="button" class="ai-x" data-ai-close aria-label="${esc(tt('닫기', 'Close'))}">${ICON.close}</button></div></header>
        ${pinnedHTML(b, getModel())}
        <div class="ai-log" data-ai-log aria-live="polite"></div>
        <form class="ai-input" data-ai-form><label class="sr-only" for="ai-in">${esc(tt('AI에게 보낼 말', 'Message to AI'))}</label><input id="ai-in" data-ai-input autocomplete="off" placeholder="${esc(tt('일정을 바꾸거나 물어보세요', 'Change your plan or ask'))}"><button type="submit" data-ai-send aria-label="${esc(tt('보내기', 'Send'))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M5.5 11.5 12 5l6.5 6.5"/></svg></button></form>
      </section>`;
    el.appendChild(layer);
    paintChat();
    layer.addEventListener('click', (e) => {
      if (onTraceClick(e, (k, open) => { if (chat[Number(k)]) chat[Number(k)].traceOpen = open; })) return;
      const t = e.target.closest('[data-ai-close],[data-ai-ask],[data-ai-apply],[data-cr-go]');
      if (!t) return;
      if (t.hasAttribute('data-cr-go')) { sendShift(t); return; }
      if (t.hasAttribute('data-ai-close')) close();
      else if (t.hasAttribute('data-ai-ask')) { const a = ASKS.find((x) => x[0] === t.dataset.aiAsk); if (a) send(a[2], { show: a[1], kind: a[0] }); } else if (t.hasAttribute('data-ai-apply')) {
        const [ci, oi] = t.dataset.aiApply.split(':').map(Number);
        const o = chat[ci] && chat[ci].card && chat[ci].card.options[oi];
        if (o) { close(); apply(o); }
      }
    });
    layer.querySelector('[data-ai-form]').addEventListener('submit', (e) => {
      e.preventDefault();
      const inp = layer.querySelector('[data-ai-input]');
      const text = inp.value.trim();
      if (!text) return;
      inp.value = '';
      send(text, { show: text, kind: /막혀|막힘|늦어|정체/.test(text) ? 'jam' : /왜/.test(text) ? 'why' : 'free' });
    });
    layer.querySelector('[data-ai-input]').focus({ preventScroll: true });
  }

  /** POST /api/concierge. ruleOnly: AI를 부르지 않고 서버 규칙으로만(25초 초과·실패 뒤). 25초가 넘으면 timeout. */
  const request = (messages, ruleOnly = false, onEvent = null) => requestBookingConcierge(b, messages, { ruleOnly, onEvent, usePosition: true });

  /** AI가 먼저 거는 말: 시트를 찾는 중으로 바로 열고, AI 답(실패하면 규칙 계산)이 오면 안을 채운다. 손님이 닫았으면 다시 열지 않는다. */
  async function proactive(margin, station) {
    autoT = null;
    if (!alive || layer) return;
    const pro = { margin, station };
    openAlert(null, true, { ...pro, wait: true });
    const mine = layer;
    const text = tt(`막차 여유가 ${fmtDur(margin)}으로 줄었어요. 막차를 탈 수 있게 남은 일정을 줄여서 다시 짜 줘.`, `Only ${fmtDur(margin)} to the last train. Re-plan the rest, shorter, so I can catch it.`);
    let res = null;
    try { res = await request([{ role: 'user', content: text }]); } catch (_) { res = null; }
    if (!res && alive && layer === mine) { try { res = await request([{ role: 'user', content: text }], true); } catch (_) { res = null; } }
    if (!alive || layer !== mine) return;
    const cards = res && Array.isArray(res.cards) ? res.cards : [];
    const replan = cards.find((c) => c && c.type === 'replan' && Array.isArray(c.options) && c.options.length) || null;
    openAlert(replan, true, { ...pro, res: res ? { tool_calls: res.tool_calls || [], fallback: !!res.fallback } : null, reply: res && !replan ? res.reply : '' });
  }

  let autoT = null;
  /** 1분마다: 이 화면의 일정 모델로 막차 여유를 다시 센다. 처음 15분 아래면 0.6초 뒤 시트를 연다(예약마다 한 번). */
  function watch() {
    if (!alive || autoT || autoDone(b.booking_id)) return;
    if (layer || busy) return; // 손님이 AI와 이야기하는 중이면 다음 분에 다시 본다
    let m = null;
    try { m = getModel(); } catch (_) { return; }
    const tr = m && m.train;
    if (!tr || tr.taxi || !Number.isFinite(tr.margin) || tr.margin >= AUTO_MIN) return;
    autoMark(b.booking_id); // AI 호출 전에 적어 둔다: 다시 그리거나 새로 고쳐도 두 번 열지 않는다
    autoT = setTimeout(() => proactive(tr.margin, tr.station), 600);
  }

  /** 시간 변경 요청 카드의 [사장님께 요청 보내기](#703). 보낸 결과를 대화에 한 줄 남긴다. */
  async function sendShift(btn) {
    const card = btn.closest('[data-cr-card]');
    if (!card || busy) return;
    busy = true;
    btn.disabled = true;
    const line = await sendShiftCard(card, b);
    busy = false;
    if (!alive) return;
    const k = chat.findIndex((c) => c.shift && c.shift === card.dataset.key);
    if (k >= 0) chat[k].html = ''; // 보낸 카드는 접는다(두 번 보내지 않게)
    chat.push({ role: 'assistant', content: line });
    paintChat();
  }

  async function send(text, { show, kind, hurry }) {
    if (busy) return;
    // 가게 시간 변경 요청(#703): "1차 30분 늦게", "2차 11시 반으로" → 서버 AI를 부르지 않고 확인 카드를 띄운다.
    const shift = kind === 'shift' ? (parseShift(text + ' 시간 바꾸기', b) || { stop_index: null, minutes: null }) : (kind === 'free' ? parseShift(text, b) : null);
    if (shift && askableStops(b).length) {
      const key = `s${chat.length}`;
      const st = askableStops(b).find((x) => x.index === shift.stop_index);
      const lead = st && shift.minutes != null
        ? tt(`${st.name} 도착을 바꿔 달라고 사장님께 물어볼게요. 맞으면 보내 주세요.`, `I'll ask ${st.name} to move your arrival. Send if this looks right.`)
        : tt('어느 가게에 얼마나 바꿀지 골라 주세요. 사장님께 물어볼게요.', 'Pick the shop and how much; I will ask the shop.');
      chat.push({ role: 'user', content: show || text, sent: text });
      chat.push({ role: 'assistant', content: lead, shift: key, html: shiftCardHTML(b, shift, kind === 'shift' ? '' : text).replace('data-cr-card', `data-cr-card data-key="${key}"`) });
      paintChat();
      return;
    }
    busy = true;
    chat.push({ role: 'user', content: show || text, sent: text });
    const wait = { role: 'assistant', pending: true };
    wait.live = createLive(() => { // 진행 목록만 바꿔 그린다(입력 중인 글·스크롤 유지)
      const box = layer && layer.querySelector('[data-ai-live]');
      if (!box) return;
      box.innerHTML = liveHTML(wait.live.state);
      const log = layer.querySelector('[data-ai-log]');
      if (log) log.scrollTop = log.scrollHeight;
    }, { first: '일정을 살펴보는 중' });
    chat.push(wait);
    paintChat();
    let res = null;
    let err = null;
    const messages = chat.filter((c) => !c.pending && (c.role === 'user' || c.content)).map((c) => ({ role: c.role, content: c.sent || c.content })).slice(-12);
    try {
      res = await request(messages, false, (ev) => wait.live.push(ev));
    } catch (e) { err = e; }
    if ((err || !res) && alive) { // AI가 늦거나 실패하면 같은 말을 규칙으로 계산한다(AI를 다시 부르지 않는다)
      try { res = await request(messages, true); err = null; } catch (e) { err = e; }
    }
    await wait.live.finish();
    busy = false;
    if (!alive) return;
    chat.splice(chat.indexOf(wait), 1);
    if (err || !res) {
      chat.push({ role: 'assistant', content: tt('지금은 AI가 답하지 못했어요. 잠시 뒤 다시 물어봐 주세요.', 'The AI could not answer right now. Please try again shortly.') });
      paintChat();
      return;
    }
    const cards = Array.isArray(res.cards) ? res.cards : [];
    const replan = cards.find((c) => c && c.type === 'replan' && Array.isArray(c.options) && c.options.length);
    const modes = cards.find((c) => c && c.type === 'modes' && Array.isArray(c.items) && c.items.length);
    const m = getModel();
    let html = '';
    if (kind === 'why') html += backCardHTML(m);
    if (modes) html += modesCardHTML(modes);
    if (replan && kind !== 'jam') html += replan.options.map((_, i) => planCardHTML(replan, i, m, chat.length)).join('');
    chat.push({ role: 'assistant', content: res.reply || '', html, card: replan || null, trace: { tool_calls: res.tool_calls || [], fallback: !!res.fallback } });
    if (replan && kind === 'jam') { openAlert(replan, hurry); return; }
    paintChat();
    // 이동 수단 비교에서 막차 여유가 10분 아래면, 남은 일정을 바꿀 안을 이어서 묻고 알림으로 보인다.
    const tight = modes && modes.items.filter((x) => x.mode !== 'taxi' && x.last_train_margin_min != null).sort((x, y) => x.minutes - y.minutes)[0];
    if (tight && tight.last_train_margin_min < 10 && kind !== 'jam') send(tt('막차 여유가 10분이 안 돼요. 막차를 탈 수 있게 남은 일정을 다시 짜 줘.', 'Less than 10 min to the last train. Re-plan the rest so I can catch it.'), { kind: 'jam', hurry: true }); // 막차가 빠듯하면 서두르세요 얼굴
  }

  pill.addEventListener('click', openChat);
  // 이동 중 시트의 "줄인 일정 보기": 막차를 탈 수 있게 남은 일정을 줄인 안을 AI에게 받아 알림 시트로 보인다.
  const onShorten = (e) => { if (e.target.closest && e.target.closest('[data-ai-shorten]') && !busy) { openChat(); send(ASKS[0][2], { show: tt('남은 일정을 줄여 줘', 'Shorten the rest'), kind: 'jam', hurry: true }); } };
  el.addEventListener('click', onShorten);
  const autoIv = setInterval(watch, AUTO_EVERY);
  const autoFirst = setTimeout(watch, 1500); // 걸음 분(/api/route)이 들어올 틈을 두고 처음 한 번
  // 시연: ?demo=jam 이면 화면이 뜬 뒤 "길이 막혀요"를 대신 눌러 막힘 알림까지 보인다(교통 피드를 흉내 내지 않는다).
  if (new URLSearchParams(location.search).get('demo') === 'jam') setTimeout(() => { if (alive && !layer) { openChat(); send(ASKS[0][2], { show: ASKS[0][1], kind: 'jam' }); } }, 1200);
  return { dispose() { alive = false; clearInterval(autoIv); clearTimeout(autoFirst); clearTimeout(autoT); document.removeEventListener('keydown', onKey); el.removeEventListener('click', onShorten); if (layer) layer.remove(); } };
}

/**
 * 예약 상세 화면(#/my/<id>)용 AI 대화 시트.
 * 이동 중 모델(nightModel) 없이 예약(b)만으로 동작하며, 미래 날짜 예약이면 실시간 위치를 쓰지 않는다.
 */
export function mountBookingAi(el, b) {
  const trigger = el && el.querySelector('[data-ai-open]');
  if (!trigger || !b) return { dispose() {} };
  ensureTripChatStyle();
  let layer = null;
  let chat = [];
  let busy = false;
  let alive = true;

  const close = () => {
    if (layer) { layer.remove(); layer = null; }
    if (trigger.isConnected) trigger.focus({ preventScroll: true });
  };
  const onKey = (e) => { if (e.key === 'Escape' && layer) close(); };
  document.addEventListener('keydown', onKey);

  function chatBody() {
    if (!chat.length) {
      return `<ul class="ai-asks">${PRE_TRIP_ASKS.map(([k, label]) => `<li><button type="button" data-ai-ask="${esc(k)}">${esc(label)}${ICON.chevR}</button></li>`).join('')}</ul>`;
    }
    return chat.map((c, k) => {
      if (c.role === 'user') return `<p class="ai-me">${esc(c.content)}</p>`;
      if (c.pending) return `<div class="ai-say" data-ai-live>${liveHTML(c.live && c.live.state)}</div>`;
      return `<div class="ai-say">${c.trace ? traceHTML(c.trace, { key: String(k), open: !!c.traceOpen, count: true }) : ''}${c.content ? `<p>${esc(c.content)}</p>` : ''}${c.html || ''}</div>`;
    }).join('');
  }

  function paintChat() {
    if (!layer) return;
    const box = layer.querySelector('[data-ai-log]');
    if (!box) return;
    box.innerHTML = chatBody();
    box.scrollTop = box.scrollHeight;
  }

  async function send(text, { show } = {}) {
    const clean = String(text || '').trim();
    if (!clean || busy) return;
    busy = true;
    chat.push({ role: 'user', content: show || clean, sent: clean });
    const wait = { role: 'assistant', pending: true };
    wait.live = createLive(() => {
      const box = layer && layer.querySelector('[data-ai-live]');
      if (!box) return;
      box.innerHTML = liveHTML(wait.live.state);
      const log = layer.querySelector('[data-ai-log]');
      if (log) log.scrollTop = log.scrollHeight;
    }, { first: '일정을 살펴보는 중' });
    chat.push(wait);
    paintChat();

    let res = null;
    let err = null;
    const usePosition = shouldUsePosition(b);
    const messages = chat.filter((c) => !c.pending && (c.role === 'user' || c.content)).map((c) => ({ role: c.role, content: c.sent || c.content })).slice(-12);
    try {
      res = await requestBookingConcierge(b, messages, { ruleOnly: false, onEvent: (ev) => wait.live.push(ev), usePosition });
    } catch (e) { err = e; }
    if ((err || !res) && alive) {
      try { res = await requestBookingConcierge(b, messages, { ruleOnly: true, usePosition }); err = null; } catch (e) { err = e; }
    }
    await wait.live.finish();
    busy = false;
    if (!alive) return;
    const wi = chat.indexOf(wait);
    if (wi >= 0) chat.splice(wi, 1);
    if (err || !res) {
      chat.push({ role: 'assistant', content: '지금은 AI가 답하지 못했어요. 잠시 뒤 다시 물어봐 주세요.' });
      paintChat();
      return;
    }
    const cards = Array.isArray(res.cards) ? res.cards : [];
    const modes = cards.find((c) => c && c.type === 'modes' && Array.isArray(c.items) && c.items.length);
    const replan = cards.find((c) => c && c.type === 'replan' && Array.isArray(c.options) && c.options.length);
    let html = '';
    if (modes) html += modesCardHTML(modes);
    if (replan) html += replan.options.map((_, i) => bookingPlanCardHTML(replan, i)).join('');
    chat.push({
      role: 'assistant',
      content: res.reply || '',
      html,
      trace: { tool_calls: res.tool_calls || [], fallback: !!res.fallback },
    });
    paintChat();
  }

  function openChat() {
    if (layer) layer.remove();
    layer = document.createElement('div');
    layer.className = 'ai-layer is-chat is-detail-chat';
    layer.innerHTML = `<div class="ai-scrim" data-ai-close></div>
      <section class="ai-panel" role="dialog" aria-modal="true" aria-labelledby="ai-detail-h">
        <header class="ai-head"><span class="ai-grab" aria-hidden="true"></span><div><h2 id="ai-detail-h">내 일정 AI에게 묻기</h2><button type="button" class="ai-x" data-ai-close aria-label="닫기">${ICON.close}</button></div></header>
        ${bookingPinnedHTML(b)}
        <div class="ai-log" data-ai-log aria-live="polite"></div>
        <form class="ai-input" data-ai-form><label class="sr-only" for="ai-detail-in">AI에게 보낼 말</label><input id="ai-detail-in" data-ai-input autocomplete="off" placeholder="일정에 대해 물어보세요"><button type="submit" data-ai-send aria-label="보내기"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M5.5 11.5 12 5l6.5 6.5"/></svg></button></form>
      </section>`;
    document.body.appendChild(layer);
    paintChat();
    layer.addEventListener('click', (e) => {
      if (onTraceClick(e, (k, open) => { if (chat[Number(k)]) chat[Number(k)].traceOpen = open; })) return;
      const t = e.target.closest('[data-ai-close],[data-ai-ask]');
      if (!t) return;
      if (t.hasAttribute('data-ai-close')) close();
      else if (t.hasAttribute('data-ai-ask')) {
        const a = PRE_TRIP_ASKS.find((x) => x[0] === t.dataset.aiAsk);
        if (a) send(a[2], { show: a[1] });
      }
    });
    layer.querySelector('[data-ai-form]').addEventListener('submit', (e) => {
      e.preventDefault();
      const inp = layer.querySelector('[data-ai-input]');
      const text = inp.value.trim();
      if (!text) return;
      inp.value = '';
      send(text, { show: text });
    });
    layer.querySelector('[data-ai-input]').focus({ preventScroll: true });
  }

  trigger.addEventListener('click', openChat);
  return {
    dispose() {
      alive = false;
      document.removeEventListener('keydown', onKey);
      trigger.removeEventListener('click', openChat);
      if (layer) { layer.remove(); layer = null; }
    },
  };
}
