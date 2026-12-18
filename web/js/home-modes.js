// 집까지 이동 수단 비교(#419): 네이버·카카오 길찾기처럼 대중교통 · 자차 · 택시를 한 줄에, 아래에 집 문 앞 구간.
// 값은 home_plan(#406·#413): route{route_minutes, fare_won, transfer_text, sections[mode subway|bus|walk]},
// car{minutes, distance_km, toll_won, fuel_won, source kakao|estimate, approx}, taxi{fare_won, minutes, to?},
// last_mile{mode walk|taxi, from, minutes, fare_won?, note?}, intercity{terminal, kind}.
import { tt } from './i18n.js';
import { esc, fmtDur } from './format.js';
import { extMapsHTML, estimateNote } from './ext-maps.js';
import { homeRoute, legsHTML } from './move-transit.js';
import { partnerSlotHTML } from './partner-ads.js';
import { getState, setState } from './state.js';
import { homeOptions, pickedIndex, modeOfOption, withHomePick } from './course-b.js';
import { walkSummary } from './trip.js';

const num = (v) => typeof v === 'number' && Number.isFinite(v);
const m0 = (v) => Math.round(v);
const won = (v) => `${Math.round(v).toLocaleString('ko-KR')}${tt('원', ' KRW')}`;
const dur = (m) => fmtDur(m0(m));

/** '9호선(급행)' → '9호선 급행'(#497·#499, move-transit lineText 와 같은 표기). */
const lineParen = (v) => (v ? String(v).replace(/\((급행|일반|직행)\)/g, ' $1') : v);

export const homePlanOf = (pkg) => (pkg && (pkg.home_plan || (pkg.ride_home && pkg.ride_home.home_plan))) || null;

/** "2호선 → 8호선 환승 1회" 같은 문구에서 뒤의 환승 횟수를 덜어 경로만 남긴다(남는 게 없으면 그대로). */
const tripNote = (t) => { const x = String(t || '').replace(/\s*·?\s*환승\s*\d+회\s*$/, '').trim(); return x || String(t || ''); };

const carNote = (c) => {
  const km = num(c.distance_km) ? `${c.distance_km.toFixed(c.distance_km < 10 ? 1 : 0)}km` : '';
  const toll = num(c.toll_won) && c.toll_won > 0 ? tt(`통행료 ${won(c.toll_won)}${c.toll_approx ? '쯤' : ''} 포함`, `incl. ${won(c.toll_won)} toll`) : '';
  return [km, toll].filter(Boolean).join(tt(', ', ', '));
};

/** 수단별 {key, label, time, cost, note}. 값이 없는 수단은 뺀다. */
export function homeModes(hp) {
  if (!hp) return [];
  const out = [];
  const lm = hp.last_mile && num(hp.last_mile.minutes) ? hp.last_mile : null;
  const r = hp.route || {};
  const secs = Array.isArray(r.sections) ? r.sections : [];
  const bus = secs.filter((s) => s && s.mode === 'bus');
  const ic = hp.intercity || null;
  const hs = ic && ic.hsr && Array.isArray(ic.hsr.options) && ic.hsr.options.length ? ic.hsr : null;
  const trip = hs && hs.trip && num(hs.trip.total_min) ? hs.trip : null;
  if (trip) { // 고속철도(#665): 카드 시간은 역까지만이 아니라 열차·대기·도착역에서 집 앞까지 전체
    const fare = num(trip.fare_won) ? trip.fare_won : num(trip.local_fare_won) ? trip.local_fare_won : null;
    out.push({ key: 'transit', label: tt('대중교통', 'Transit'), time: `${tt('약 ', '~')}${dur(trip.total_min)}`, cost: fare ? won(fare) : '',
      note: num(trip.ktx_fare_won) ? tt('KTX 포함', 'KTX included') : tt('KTX 운임은 별도', 'KTX fare extra') });
  } else if (num(r.route_minutes)) {
    const total = r.route_minutes + (lm && lm.mode === 'walk' ? lm.minutes : 0);
    const via = hs ? tt(`${ic.terminal}까지, KTX 막차를 놓쳐요`, `to ${ic.terminal}, KTX last train missed`) : ic ? tt(`${ic.terminal}까지${ic.kind ? `, ${ic.kind} 따로` : ''}`, `to ${ic.terminal}${ic.kind ? `, ${ic.kind} extra` : ''}`)
      : bus.length ? tt(`버스 ${bus.map((b) => b.bus_no || b.line).filter(Boolean).slice(0, 2).join('·')} 포함`, `incl. bus ${bus.map((b) => b.bus_no || b.line).filter(Boolean).slice(0, 2).join('·')}`)
        : tripNote(lineParen(r.transfer_text));
    out.push({ key: 'transit', label: tt('대중교통', 'Transit'), time: dur(total), cost: num(r.fare_won) ? won(r.fare_won) : '', note: via });
  } else if (hp.mode === 'subway' || hp.mode === 'intercity') {
    out.push({ key: 'transit', label: tt('대중교통', 'Transit'), time: tt('경로 어림', 'approx.'), cost: '', note: hp.station ? tt(`${hp.station}역에서`, `from ${hp.station}`) : '' });
  }
  const c = hp.car;
  if (c && num(c.minutes)) {
    const cost = (num(c.fuel_won) ? c.fuel_won : 0) + (num(c.toll_won) ? c.toll_won : 0);
    out.push({ key: 'car', label: tt('자차', 'Car'), time: `${c.approx ? tt('약 ', '~') : ''}${dur(c.minutes)}`, cost: cost ? won(cost) : '',
      note: carNote(c) });
  }
  const t = hp.taxi;
  if (t && num(t.minutes) && num(t.fare_won)) {
    out.push({ key: 'taxi', label: tt('택시', 'Taxi'), time: `${t.approx ? tt('약 ', '~') : ''}${dur(t.minutes)}`, cost: won(t.fare_won),
      note: t.to ? tt(`${t.to}까지`, `to ${t.to}`) : t.out_of_city_surcharge ? tt('시계 외 할증', 'out-of-city surcharge') : '' });
  }
  return out;
}

/** 대중교통이 근사거나 자체 계산이면 마지막 가게 → 집 구간의 외부 지도 링크와 추정 안내 한 줄(#433). */
function extLinksHTML(pkg, hp) {
  const r = hp.route || {};
  if (!(hp.mode === 'subway' || hp.mode === 'intercity')) return '';
  const secs = Array.isArray(r.sections) ? r.sections : [];
  const approx = r.approx || r.source === 'approx' || !Array.isArray(r.sections) || !r.sections.length;
  if (!approx && r.source !== 'local') return '';
  const stops = (pkg.stops || []).filter((s) => s && num(s.lat) && num(s.lng));
  const homeI = stops.map((s) => s.kind).lastIndexOf('home');
  const home = homeI >= 0 ? stops[homeI] : pkg.home;
  const from = homeI > 0 ? stops[homeI - 1] : stops[stops.length - 2];
  if (!from || !home || !num(home.lat) || !num(home.lng)) return '';
  return extMapsHTML({ name: from.name, lat: from.lat, lng: from.lng }, { name: tt('집', 'Home'), lat: home.lat, lng: home.lng }, approx ? estimateNote('approx') : (secs.some((x) => x && x.mode === 'bus') ? estimateNote(r.source) : ''));
}

/** 대중교통 길 순서(#459): 서버 route.sections 가 있으면 이동 화면과 같은 세로 구간 목록(도보 → 9호선 → 환승 → 버스 …). */
function stepsHTML(pkg, hp, open) {
  const hr = homeRoute({ package: pkg }, hp);
  if (!hr || !hr.real) return '';
  const r = hp.route || {};
  const sum = r.transfer_text ? lineParen(r.transfer_text) : tt('길 순서', 'Steps');
  return `<details class="hm-steps"${open ? ' open' : ''}><summary><b>${esc(tt('대중교통 길 순서', 'Transit steps'))}</b><span>${esc(sum)}</span></summary>${legsHTML({ ...hr, ext: null })}</details>`;
}

/** 이 패키지에서 지금 고른 귀가 선택지 번호(코스 시트와 같은 state.homePick). */
export const homePickOf = (pkg) => {
  const v = pkg && (getState().homePick || {})[pkg.id];
  return v == null ? null : v;
};
/** 수단 줄(transit|car|taxi) → 고를 귀가 선택지 번호. 대중교통은 지금 고른 것이 대중교통이면 그대로, 아니면 기본 대중교통 길. */
function indexFor(opts, key, cur) {
  if (key === 'transit') {
    if (cur >= 0 && opts[cur] && modeOfOption(opts[cur]) === 'transit') return cur;
    const d = opts.findIndex((o) => o.default && modeOfOption(o) === 'transit');
    return d >= 0 ? d : opts.findIndex((o) => modeOfOption(o) === 'transit');
  }
  return opts.findIndex((o) => modeOfOption(o) === key);
}

/**
 * 집까지 가는 방법: 대중교통 · 자차 · 택시 라디오 카드(#544 코스 시트 카드와 같은 모양). 고른 값은 state.homePick[pkg.id]
 * (코스 시트·예약 요청과 같은 값)이고, 고르면 bindHomeModes 의 onChange 가 화면을 다시 그린다.
 */
export function homeModesHTML(pkg, { open = true, steps: withSteps = true } = {}) {
  const hp = homePlanOf(pkg);
  const modes = homeModes(hp);
  if (modes.length < 2) return '';
  const opts = homeOptions(pkg);
  const cur = pickedIndex(pkg, homePickOf(pkg));
  const curMode = cur >= 0 && opts[cur] ? modeOfOption(opts[cur]) : 'transit';
  const view = withHomePick(pkg, cur >= 0 ? cur : null);
  const lm = hp.last_mile && num(hp.last_mile.minutes) ? hp.last_mile : null;
  // 걷기가 1분 미만이거나 100m 미만이면 "부산역 바로 앞"(trip.js homeSummaryOf 와 같은 규칙), 택시는 그대로
  const nearWalk = lm && lm.mode === 'walk' ? walkSummary({ rawMin: lm.minutes, rawDistM: num(lm.distance_km) ? lm.distance_km * 1000 : null, alightName: lm.from || '' }) : null;
  const lmText = !lm ? '' : nearWalk && nearWalk.walkMin === 0 ? (nearWalk.subText || tt('집 바로 앞', 'Right at your door'))
    : tt(`${lm.from || '내린 곳'}에서 집 문 앞까지 ${lm.mode === 'taxi' ? '택시' : '걸어서'} ${dur(lm.minutes)}${num(lm.fare_won) ? ` · ${won(lm.fare_won)}` : ''}`,
      `${lm.from || 'Stop'} to your door: ${lm.mode === 'taxi' ? 'taxi' : 'walk'} ${dur(lm.minutes)}`);
  const carSrc = hp.car && hp.car.source === 'kakao' ? tt('자차 시간과 통행료는 카카오모빌리티 길찾기 기준이고, 기름값은 거리로 어림했어요.', 'Driving time and tolls come from Kakao Mobility directions; fuel is estimated from distance.') : hp.car ? tt('자차 시간과 비용은 거리로 어림한 값이에요. 기름값은 휘발유 기준이에요.', 'Driving time and cost are estimated from distance, with fuel priced as gasoline.') : '';
  const steps = curMode === 'transit' && withSteps ? stepsHTML(pkg, hp, open) : '';   // 상세 화면은 코스 일정 안에 넣는다(steps:false)   // 길 순서는 대중교통을 골랐을 때만
  const row = (m0) => {
    const i = indexFor(opts, m0.key, cur);
    // 택시 줄의 분·요금은 고를 선택지(카카오 내비 길)와 같게: 동선·집 도착·영수증과 숫자가 어긋나지 않게
    const ox = m0.key === 'taxi' && i >= 0 ? opts[i] : null;
    const m = ox && num(ox.total_min) ? { ...m0, time: `${ox.source === 'kakao_navi' ? '' : tt('약 ', '~')}${dur(ox.total_min)}`, ...(num(ox.fare_won) ? { cost: won(ox.fare_won) } : {}) } : m0;
    const on = m.key === curMode;
    const body = `<span class="hm-radio" aria-hidden="true"></span><span class="hm-c"><span class="hm-top"><span class="hm-l">${esc(m.label)}</span><b class="hm-t num">${esc(m.time)}</b></span>${[m.cost, m.note].filter(Boolean).length ? `<span class="hm-d">${esc([m.cost, m.note].filter(Boolean).join(' · '))}</span>` : ''}</span>`;
    if (i < 0) return `<li class="hm-r is-${m.key} is-off"><div class="hm-b" aria-disabled="true">${body}</div></li>`;
    return `<li class="hm-r is-${m.key}${on ? ' is-pick' : ''}"><button type="button" class="hm-b" role="radio" aria-checked="${on}" tabindex="${on ? 0 : -1}" data-hm-pick="${i}">${body}</button></li>`;
  };
  return `<section class="hm" aria-label="${esc(tt('집까지 가는 방법', 'Ways home'))}">
    <h3 class="hm-h" id="hm-h-${esc(String(pkg.id))}">${esc(tt('집까지 가는 방법', 'Ways home'))}</h3>
    <ul class="hm-list" role="radiogroup" aria-labelledby="hm-h-${esc(String(pkg.id))}">${modes.map(row).join('')}</ul>
    ${steps}
    ${curMode === 'transit' && lmText && !(steps && lm.mode === 'walk') ? `<p class="hm-lm">${esc(lmText)}${lm.note ? ` ${esc(lm.note)}` : ''}</p>` : ''}
    ${curMode === 'car' && carSrc ? `<p class="hm-src">${esc(carSrc)}</p>` : ''}
    ${curMode === 'transit' ? extLinksHTML(pkg, hp) : ''}
    ${partnerSlotHTML('home', view)}
  </section>`;
}

/** 라디오 카드 동작: 누르거나 화살표로 고르면 state.homePick[pkg.id] 를 바꾸고 onChange(번호). 위임이라 다시 그려도 한 번만 묶는다. */
export function bindHomeModes(root, pkg, onChange) {
  if (!root || root.__hmBound) return;
  root.__hmBound = true;
  const pick = (i) => {
    setState({ homePick: { ...(getState().homePick || {}), [pkg.id]: i } });
    onChange(i);
  };
  root.addEventListener('click', (e) => {
    const b = e.target.closest('[data-hm-pick]');
    if (!b || !root.contains(b) || b.getAttribute('aria-checked') === 'true') return;
    pick(Number(b.dataset.hmPick));
  });
  root.addEventListener('keydown', (e) => {
    const b = e.target.closest('[data-hm-pick]');
    if (!b) return;
    const d = e.key === 'ArrowDown' || e.key === 'ArrowRight' ? 1 : e.key === 'ArrowUp' || e.key === 'ArrowLeft' ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const all = [...root.querySelectorAll('[data-hm-pick]')];
    const nx = all[(all.indexOf(b) + d + all.length) % all.length];
    if (!nx) return;
    const i = Number(nx.dataset.hmPick);
    pick(i);
    root.querySelector(`[data-hm-pick="${i}"]`)?.focus();
  });
}
