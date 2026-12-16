// 주최사 콘솔 "행사 고르기"와 "같은 밤 함께 끝나는 행사" 띠 (Figma 96:897, #95).
// GET /api/organizer/events -> {area, default_event_id, events:[{id,name,venue,end,attendance,virtual,is_demo,station,concurrent_events}]}.
// 선택한 행사는 sessionStorage 에 두고(막히면 메모리만), 오늘 운영·퇴장 파동이 같은 값을 읽는다.
import { api } from '../../api.js';
import { esc, num, L, hm } from './shared.js';

const KEY = 'nchalo.console.event';
const AREA_KO = { jamsil: ['잠실', 'Jamsil'], mapo: ['마포', 'Mapo'], yeouido: ['여의도', 'Yeouido'] };
let memory = null;

export const savedEvent = () => { try { return sessionStorage.getItem(KEY) || memory; } catch (_) { return memory; } };
export const saveEvent = (id) => { memory = id; try { sessionStorage.setItem(KEY, id); } catch (_) { /* 저장소가 막혀도 메모리로 동작 */ } };

/** {area, default_event_id, events[]}. 주최사 로그인이 없으면 forbidden 오류를 그대로 던진다. */
export async function loadOrgEvents() {
  const d = await api.get('/api/organizer/events');
  return { area: d.area || 'jamsil', defaultId: d.default_event_id || null, events: Array.isArray(d.events) ? d.events : [] };
}

/** 저장해 둔 행사가 목록에 있으면 그것, 없으면 서버 기본(시연 행사), 그것도 없으면 첫 행사. */
export function pickEvent(events, defaultId) {
  const has = (id) => id && events.some((e) => e.id === id);
  const s = savedEvent();
  return has(s) ? s : has(defaultId) ? defaultId : (events[0] && events[0].id) || defaultId || null;
}

const TAG = /^\s*\[[^\]]*\]\s*/;
const isVirtualName = (n) => /\((가상|시연)\)\s*$/.test(n);
/** "[시연] KSPO DOME 콘서트" -> "KSPO DOME 콘서트 (가상)". 가상·시연 행사에는 (가상)을 붙인다. */
export function evName(e) {
  const raw = String(e.name || e.title || e.id || '');
  const base = raw.replace(TAG, '').trim();
  return e.virtual && !isVirtualName(base) ? `${base} (가상)` : base;
}
function monthDay(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Seoul', month: 'numeric', day: 'numeric' }).formatToParts(d).map((x) => [x.type, x.value]));
  return L(`${p.month}월 ${p.day}일`, `${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(p.month) - 1]} ${p.day}`);
}
export const endLabel = (iso) => L(`${hm(iso)} 끝`, `ends ${hm(iso)}`);
// 폰처럼 좁은 화면에서는 선택 칸이 한 줄이라 날짜를 빼야 "끝" 시각이 잘리지 않는다
const narrow = () => { try { return window.matchMedia('(max-width: 719px)').matches; } catch (_) { return false; } };
export const optionLabel = (e) => `${evName(e)} · ${narrow() ? '' : `${monthDay(e.end)} `}${endLabel(e.end)}`;
/** 1.8만 명 / 2,400명. */
function people(n) {
  if (typeof n !== 'number' || !Number.isFinite(n)) return '';
  if (n >= 10000) return L(`${(n / 10000).toFixed(1).replace(/\.0$/, '')}만 명`, `${num(n)} people`);
  return L(`${num(n)}명`, `${num(n)} people`);
}

/** 제목 줄 옆 드롭다운(<select>). 행사가 없으면 빈 문자열. */
export function pickerHTML(events, id) {
  if (!events.length) return '';
  return `<label class="ev-pick"><span class="sr-only">${esc(L('행사 고르기', 'Choose an event'))}</span>
    <select class="ev-select" data-role="ev-pick" aria-label="${esc(L('행사 고르기', 'Choose an event'))}">${events.map((e) => `<option value="${esc(e.id)}"${e.id === id ? ' selected' : ''}>${esc(optionLabel(e))}</option>`).join('')}</select></label>`;
}

/** 같은 밤 함께 끝나는 행사 띠. 목록이 비면 빈 문자열(칸을 숨긴다). counted 인 행사만 "대기 예측에 함께 반영". */
export function stripHTML(conc, area) {
  const list = Array.isArray(conc) ? conc : [];
  if (!list.length) return '';
  const a = AREA_KO[area];
  const where = a ? L(`${a[0]} 일대에서 `, `around ${a[1]} `) : '';
  const allCounted = list.every((c) => c.counted);
  const flag = esc(L('대기 예측에 함께 반영', 'Included in the queue forecast'));
  return `<section class="ev-strip" aria-label="${esc(L('같은 밤 함께 끝나는 행사', 'Events ending the same night'))}">
    <h3 class="ev-strip-h">${esc(L(`같은 밤 ${where}함께 끝나는 행사 ${list.length}개`, `${list.length} other event${list.length === 1 ? '' : 's'} ending the same night ${where}`.trim()))}</h3>
    <ul class="ev-strip-list">${list.map((c) => `<li class="${c.counted ? 'on' : ''}"><i class="ev-dot" aria-hidden="true"></i><span class="ev-n">${esc(evName(c))}</span><span class="ev-m num">${esc([endLabel(c.end), people(c.attendance)].filter(Boolean).join(' · '))}</span>${c.counted && !allCounted ? `<b class="ev-flag">${flag}</b>` : ''}</li>`).join('')}</ul>
    ${allCounted ? `<b class="ev-flag ev-flag-end">${flag}</b>` : ''}</section>`;
}
