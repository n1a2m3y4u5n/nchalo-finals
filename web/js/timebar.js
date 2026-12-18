// 상세 진행 막대: 가게(종류 아이콘·짧은 이름·시작 시각·머무는 시간), 이동 구간(수단 아이콘·N분),
// 귀가 구간(고른 수단 아이콘·시간·"HH:MM 집"), 막차·지금 세로 표시. 실선과 면만 쓴다.
import { tt, getLang } from './i18n.js';
import { esc, hm, fmtDur } from './format.js';
import { ICON, kindLabel } from './ui.js';
import { GLYPH } from './mode-marks.js';
import { PIN_ICON } from './routes-map.js';
import { homeOptions, pickedIndex, modeOfOption } from './course-b.js';

const isNum = (n) => typeof n === 'number' && Number.isFinite(n);
const msOf = (x) => (x ? new Date(x).getTime() : NaN);
const BRANCH = /\s+\S*(?:점|지점)$/;

/** 짧은 가게 이름: 괄호 꼬리("이디야(성산점)")와 지점 꼬리("배스킨라빈스 오금역점")를 덜어낸다. */
export function shortShopName(s) {
  if (!s) return '';
  const raw = String((s.name_ko && getLang() !== 'en' ? s.name_ko : s.name) || '').replace(/\s*\([^)]*\)\s*$/, '').trim();
  const stripped = raw.replace(BRANCH, '').trim();
  if (stripped && stripped !== raw && !/^\d/.test(stripped)) return stripped;
  return raw || kindLabel(s.kind);
}

/** 가게 종류 아이콘(기존 pin-*.svg 세트). 없으면 기본 핀 SVG. */
function stopIconHTML(s, { dark = false } = {}) {
  const key = (s && (PIN_ICON[s.poi_kind] || PIN_ICON[s.kind])) || '';
  if (key) {
    return `<img class="tb-ico${dark ? ' is-dark' : ''}" src="assets/icons/pin-${esc(key)}.svg" alt="" width="16" height="16">`;
  }
  return `<span class="tb-ico-svg${dark ? ' is-dark' : ''}" aria-hidden="true">${ICON.pin}</span>`;
}

/** 이동 수단 아이콘(기존 ICON/GLYPH 세트). */
function moveIconHTML(mode) {
  const m = String(mode || 'walk');
  if (m === 'bike') return ICON.bike;
  if (m === 'run') return ICON.run;
  if (m === 'bus') return ICON.bus;
  if (m === 'subway' || m === 'transit' || m === 'train') return ICON.train;
  if (m === 'taxi' || m === 'taxi_share') return GLYPH.taxi || ICON.car;
  if (m === 'car') return ICON.car;
  return ICON.walk;
}

/** 이동 수단별 실선 색 클래스. */
function moveTone(mode) {
  const m = String(mode || 'walk');
  if (m === 'bike') return 'm-bike';
  if (m === 'bus') return 'm-bus';
  if (m === 'subway' || m === 'transit' || m === 'train') return 'm-subway';
  if (m === 'taxi' || m === 'taxi_share') return 'm-taxi';
  if (m === 'car') return 'm-car';
  return 'm-walk';
}

/** 마지막 귀가 구간: 사용자가 "집까지 가는 방법"에서 고른 수단 우선, 없으면 기존 귀가 구간 정보. */
function resolveHomeLeg(p, homeStop, lastShop, legs) {
  const opts = homeOptions(p);
  const choiceIdx = p && p.home_choice && isNum(p.home_choice.index) ? p.home_choice.index : null;
  const idx = pickedIndex(p, choiceIdx);
  const opt = idx >= 0 ? opts[idx] : null;
  const homeLeg = homeStop ? legs.find((l) => l.to === homeStop.order) : null;
  const departMs = msOf(lastShop && (lastShop.depart || lastShop.arrive));
  const arriveMs = msOf((opt && opt.arrive_at) || (homeStop && homeStop.arrive));

  let mode = (homeLeg && homeLeg.mode) || 'subway';
  if (opt) {
    const om = modeOfOption(opt);
    if (om === 'car') mode = 'car';
    else if (om === 'taxi') mode = 'taxi';
    else {
      const rides = (opt.sections || []).filter((x) => x && x.mode && x.mode !== 'walk');
      if (rides.length && rides.every((x) => x.mode === 'bus')) mode = 'bus';
      else if (rides.some((x) => x.mode === 'subway' || x.mode === 'train')) mode = 'subway';
      else if (rides.some((x) => x.mode === 'bike')) mode = 'bike';
      else if (rides.length) mode = rides[0].mode;
      else if ((opt.sections || []).some((x) => x && x.mode === 'walk')) mode = 'walk';
    }
  } else if (p && p.home_choice && p.home_choice.mode) {
    if (p.home_choice.mode === 'car' || p.home_choice.mode === 'taxi') mode = p.home_choice.mode;
  }

  let minutes = NaN;
  if (opt && isNum(opt.total_min)) minutes = Math.round(opt.total_min);
  else if (homeLeg && isNum(homeLeg.minutes)) minutes = Math.round(homeLeg.minutes);
  else if (Number.isFinite(arriveMs) && Number.isFinite(departMs) && arriveMs > departMs) {
    minutes = Math.round((arriveMs - departMs) / 60000);
  }
  const lastDep = opt && modeOfOption(opt) === 'transit' && opt.last_departure ? opt.last_departure : null;
  return { mode, minutes: Number.isFinite(minutes) ? Math.max(1, minutes) : 0, arriveMs, lastDep };
}

/** KST HH:MM 문자열을 코스 시작(t0) 기준 타임스탬프로 바꾼다. */
function kstTimeMs(hhmm, t0) {
  if (!hhmm || !/^\d{1,2}:\d{2}$/.test(hhmm)) return NaN;
  const [hh, mm] = hhmm.split(':').map(Number);
  const kst = new Date(t0 + 9 * 3600e3);
  let t = Date.UTC(kst.getUTCFullYear(), kst.getUTCMonth(), kst.getUTCDate(), hh, mm) - 9 * 3600e3;
  if (t < t0 - 3600e3) t += 86400e3;
  return t;
}

/** 시각 t가 속한 구간에 마커를 붙인다(구간 안 정확한 비율 위치). */
function attachMarker(segs, marker) {
  if (!segs.length) return;
  let target = segs.find((s) => marker.t >= s.start && marker.t <= s.end);
  if (!target) {
    target = segs.reduce((best, s) => {
      const dBest = Math.min(Math.abs(marker.t - best.start), Math.abs(marker.t - best.end));
      const dCur = Math.min(Math.abs(marker.t - s.start), Math.abs(marker.t - s.end));
      return dCur < dBest ? s : best;
    }, segs[0]);
  }
  const span = target.end - target.start;
  const localPct = span > 0 ? Math.max(0, Math.min(100, ((marker.t - target.start) / span) * 100)) : 50;
  target.markers.push({ ...marker, localPct });
}

function alignCls(globalPct) {
  if (globalPct < 20) return 'is-l';
  if (globalPct > 80) return 'is-r';
  return 'is-c';
}

function ticksHTML(markers) {
  return markers.map((m) => `<span class="tb-tick is-${m.kind} ${alignCls(m.globalPct)}" style="left:${m.localPct.toFixed(1)}%"><i aria-hidden="true"></i><span class="tb-tlab num">${esc(m.label)}</span></span>`).join('');
}

/**
 * 상세 진행 막대 HTML.
 * - 1440: 한 줄 가로 막대 안에 가게(아이콘·이름·시작 시각·머무는 시간), 이동 구간(아이콘·분), 귀가 구간(고른 수단·시간·도착), 막차/지금 표시.
 * - 390: 위엔 비율 막대(아이콘·막차/지금), 아래엔 겹침 없는 줄별 일정.
 */
export function timeBarHTML(p, { now = Date.now() } = {}) {
  const stops = (p && p.stops) || [];
  const legs = (p && p.legs) || [];
  const first = stops[0];
  const last = stops[stops.length - 1];
  if (!first || !last) return '';

  const t0 = msOf(first.depart || first.arrive);
  const homeStop = stops.find((s) => s.kind === 'home') || null;
  const stays = stops.slice(1).filter((s) => s.kind !== 'home');
  const lastShop = stays[stays.length - 1] || first;
  const homeInfo = homeStop ? resolveHomeLeg(p, homeStop, lastShop, legs) : null;
  const t1 = homeInfo && Number.isFinite(homeInfo.arriveMs)
    ? homeInfo.arriveMs
    : msOf(last.kind === 'home' ? last.arrive : (last.depart || last.arrive));
  if (!(t1 > t0)) return '';

  const segs = [];
  let prevStop = first;
  let prevEnd = t0;

  for (const s of stays) {
    const a = msOf(s.arrive);
    const d = msOf(s.depart);
    if (!(d > a)) continue;
    const leg = legs.find((l) => l.from === prevStop.order && l.to === s.order);
    const moveMin = isNum(leg && leg.minutes) ? Math.max(1, Math.round(leg.minutes)) : Math.max(0, Math.round((a - prevEnd) / 60000));
    const moveMode = (leg && leg.mode) || 'walk';
    if (moveMin > 0 || a > prevEnd) {
      segs.push({ type: 'move', mode: moveMode, minutes: Math.max(1, moveMin), start: prevEnd, end: Math.max(prevEnd, a), markers: [] });
    }
    const dwell = Math.max(1, Math.round(Number(s.dwell_min) || (d - a) / 60000));
    segs.push({
      type: 'stay', stop: s, name: shortShopName(s), start: a, end: d, minutes: dwell, timeStr: hm(s.arrive), markers: [],
    });
    prevStop = s;
    prevEnd = d;
  }

  if (homeStop && homeInfo && t1 > prevEnd) {
    segs.push({
      type: 'home', mode: homeInfo.mode, minutes: homeInfo.minutes || Math.max(1, Math.round((t1 - prevEnd) / 60000)),
      start: prevEnd, end: t1, markers: [],
    });
  }
  if (!segs.length) return '';

  // 막차 시각: 택시·자차로 고른 귀가는 막차 표시 없음. 대중교통이면 선택지 → home_plan.last_train → ride_home.last_train
  const hp = p.home_plan || (p.ride_home && p.ride_home.home_plan) || null;
  const noTrain = p.home_choice && p.home_choice.mode !== 'transit';
  const ltStr = noTrain ? null : ((homeInfo && homeInfo.lastDep)
    || (hp && hp.last_train)
    || (hp && hp.detail && hp.detail.last_train)
    || (p.ride_home && p.ride_home.last_train && p.ride_home.last_train.time)
    || null);
  let hasLast = false;
  if (ltStr && /^\d{1,2}:\d{2}$/.test(ltStr)) {
    const lt = kstTimeMs(ltStr, t0);
    if (Number.isFinite(lt) && lt > t0 && lt < t1) {
      hasLast = true;
      attachMarker(segs, { kind: 'last', t: lt, label: tt(`막차 ${ltStr}`, `Last ${ltStr}`), globalPct: ((lt - t0) / (t1 - t0)) * 100 });
    }
  }

  // 지금 시각이 코스 시간 안이면 "지금" 표시
  let hasNow = false;
  if (isNum(now) && now >= t0 && now <= t1) {
    hasNow = true;
    attachMarker(segs, { kind: 'now', t: now, label: tt('지금', 'Now'), globalPct: ((now - t0) / (t1 - t0)) * 100 });
  }

  const startStr = hm(first.depart || first.arrive);
  const endIso = homeInfo && Number.isFinite(homeInfo.arriveMs) ? new Date(homeInfo.arriveMs).toISOString() : (last.kind === 'home' ? last.arrive : (last.depart || last.arrive));
  const endLabel = homeStop ? tt(`${hm(endIso)} 집`, `${hm(endIso)} Home`) : hm(endIso);

  // 1440 한 줄 진행 막대(+ 390 상단 비율 막대 공용)
  const rowHTML = segs.map((seg) => {
    const ticks = ticksHTML(seg.markers);
    if (seg.type === 'stay') {
      const grow = Math.round(30 + seg.minutes * 0.5);
      const kindCls = seg.stop.kind === 'run' ? ' k-run' : seg.stop.kind !== 'alley' ? ' k-other' : ' k-alley';
      return `<div class="tb-seg tb-seg-stay${kindCls}" style="--g:${grow}">
        <span class="tb-top num">${esc(seg.timeStr)}</span>
        <div class="tb-mid">
          <span class="tb-block" title="${esc(`${seg.timeStr} ${seg.name} · ${fmtDur(seg.minutes)}`)}">${stopIconHTML(seg.stop)}<span class="tb-name">${esc(seg.name)}</span></span>
          ${ticks}
        </div>
        <span class="tb-bot num">${esc(fmtDur(seg.minutes))}</span>
      </div>`;
    }
    const isHome = seg.type === 'home';
    const grow = isHome ? Math.min(44, Math.max(20, seg.minutes)) : Math.min(22, Math.max(8, seg.minutes));
    return `<div class="tb-seg ${isHome ? 'tb-seg-home' : 'tb-seg-move'} ${moveTone(seg.mode)}" style="--g:${grow}">
      <span class="tb-top tb-mico" aria-hidden="true">${moveIconHTML(seg.mode)}</span>
      <div class="tb-mid">
        <span class="tb-line" aria-hidden="true"></span>
        ${isHome ? '<span class="tb-end-sq" aria-hidden="true"></span>' : ''}
        ${ticks}
      </div>
      <span class="tb-bot num">${esc(fmtDur(seg.minutes))}</span>
    </div>`;
  }).join('');

  // 390 전용 막대 아래 일정 목록(겹침·잘림 없이 한 줄씩)
  const mobItems = [];
  if (segs[0] && segs[0].type === 'move') {
    mobItems.push(`<li class="tb-li tb-li-move"><span class="tb-li-t num">${esc(startStr)}</span><span class="tb-li-mv">${moveIconHTML(segs[0].mode)}<span class="num">${esc(fmtDur(segs[0].minutes))}</span></span></li>`);
  }
  segs.forEach((seg, i) => {
    if (seg.type === 'stay') {
      const next = segs[i + 1];
      const nextMove = next && next.type === 'move'
        ? `<span class="tb-li-next">${moveIconHTML(next.mode)}<span class="num">${esc(fmtDur(next.minutes))}</span></span>`
        : '';
      mobItems.push(`<li class="tb-li tb-li-stay"><span class="tb-li-t num">${esc(seg.timeStr)}</span><span class="tb-li-main">${stopIconHTML(seg.stop, { dark: true })}<b class="tb-li-nm">${esc(seg.name)}</b><span class="tb-li-dur num">${esc(fmtDur(seg.minutes))}</span></span>${nextMove}</li>`);
    } else if (seg.type === 'home') {
      mobItems.push(`<li class="tb-li tb-li-home"><span class="tb-li-mv">${moveIconHTML(seg.mode)}<span class="num">${esc(fmtDur(seg.minutes))}</span></span><b class="tb-li-end num">${esc(endLabel)}</b></li>`);
    }
  });

  const cls = `timebar${hasNow ? ' has-now' : ''}${hasLast ? ' has-last' : ''}`;
  const aria = tt(`${startStr} 출발, ${endLabel} 도착`, `Leave ${startStr}, arrive ${endLabel}`);
  return `<div class="${cls}" role="region" aria-label="${esc(aria)}">
    <div class="tb-head">
      <span class="tb-start num">${esc(startStr)} ${esc(tt('출발', 'Start'))}</span>
      <span class="tb-end num">${esc(endLabel)}</span>
    </div>
    <div class="tb-row">${rowHTML}</div>
    <ol class="tb-mob">${mobItems.join('')}</ol>
  </div>`;
}
