// 취향 설문(Figma 확인 14 · 2차, 페이지 258:246). 첫 진입 셋째 단계이자 메뉴 "내 취향 바꾸기"에서 다시 여는 화면.
// 고른 것 → 엔진 어휘(engine/router.py PREF_KINDS: 술·디저트·카페·맛집·노포·야경·산책·조용)와 조건(1인 예산, 실내 위주).
//  - 취향 말(prefs)은 POST /api/preference/prefs 로 일행 취향 모델에 심는다. 후보를 고르지 않고 후보 3개의 순서만 정한다.
//  - 1인 예산과 "걷기 조금만"(indoor)은 엔진 조건이라 앱 조건(form)에 넣는다. 후보를 고를 때 쓰인다.
// 이 기기에는 localStorage nchalo.taste.v1 에 고른 값을 둔다(메뉴 줄, 다시 할 때의 처음 값, 로더의 취향 단계 표시 여부).
import { tt, getLang } from './i18n.js';
import { esc } from './format.js';
import { api, MOCK } from './api.js';

const KEY = 'nchalo.taste.v1';
const LEARNED = 'nchalo.taste.learned';

export const MOODS = [['quiet', '조용히 이야기', 'Quiet talk', 'chat'], ['lively', '북적여도 돼요', 'Busy is fine', 'people']];
export const EATS = [['drink', '술 한잔', 'A drink', 'glass'], ['meal', '든든한 식사', 'A proper meal', 'bowl'], ['sweet', '디저트·카페', 'Dessert & café', 'cup'], ['night', '야경 산책', 'Night-view walk', 'moon']];
export const BUDGETS = [[20000, '2만 원', '₩20k'], [30000, '3만 원', '₩30k'], [50000, '5만 원', '₩50k']];
export const WALKS = [['little', '조금만', 'Not much', 'house'], ['lots', '많이 걸어도', 'A lot is fine', 'route']];
// 설문 → 엔진 어휘. 북적여도 돼요는 엔진 말이 없어 취향에 넣지 않는다(순서에 영향 없음).
const EAT_PREFS = { drink: ['술'], meal: ['맛집'], sweet: ['디저트', '카페'], night: ['야경'] };

const ICONS = {
  chat: '<path d="M4 5.5h16v10.5H9.5L5 19.5V16H4z"/>',
  people: '<circle cx="9" cy="8.5" r="3"/><path d="M3.5 19c.6-3.2 2.8-5 5.5-5s4.9 1.8 5.5 5"/><circle cx="16.5" cy="9" r="2.5"/><path d="M16.5 14c2.2 0 3.7 1.5 4.2 4.5"/>',
  glass: '<path d="M7 3.5h10l-.8 5.5a4.2 4.2 0 0 1-8.4 0z"/><path d="M12 13.5V20M8.5 20.5h7"/>',
  bowl: '<path d="M3.5 11.5h17a8.5 8.5 0 0 1-17 0z"/><path d="M9 4c-.8.9-.8 2 0 3M13 4c-.8.9-.8 2 0 3"/>',
  cup: '<path d="M4.5 9h11v5a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5z"/><path d="M15.5 10.5h1.5a2.2 2.2 0 0 1 0 4.4h-1.5M8 3.5v2.5M11.5 3.5v2.5"/>',
  moon: '<path d="M19.5 14.6A7.8 7.8 0 0 1 9.4 4.5a7.8 7.8 0 1 0 10.1 10.1z"/>',
  house: '<path d="M4 10.5 12 4l8 6.5V20H4z"/><path d="M10 20v-5h4v5"/>',
  route: '<circle cx="5.5" cy="18.5" r="2"/><circle cx="18.5" cy="5.5" r="2"/><path d="M7 17l2.5-2.5M11 13l2-2M14.5 9.5 17 7"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
};
export const icon = (n, size = 24) => `<svg class="tt-ico" viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[n] || ''}</svg>`;

const L = (row) => (getLang() === 'en' ? row[2] : row[1]);
const read = (k) => { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (_) { return null; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* 저장이 막힌 기기: 이번 화면에서만 */ } };

/** 이 기기에 남긴 설문. {mood, eat:[], budget, walk} 또는 null. 건너뛰었으면 {skipped:true}. */
export function savedTaste() { const t = read(KEY); return t && typeof t === 'object' ? t : null; }
export const tasteAsked = () => !!savedTaste();
/** 순서를 정할 근거가 있는 일행인지: 설문을 했거나, 지난 추천 응답이 배운 기록이 있다고 했을 때. 로더의 취향 단계는 이때만 보인다. */
export function tasteKnown() {
  const t = savedTaste();
  return !MOCK && (!!(t && !t.skipped && prefsOf(t).length) || read(LEARNED) === true);
}
/** /api/plan·상담 응답의 preference 를 보고 기억한다(다음 로더의 단계 줄을 정직하게). */
export function noteLearned(info) { if (info && typeof info.learned === 'boolean') write(LEARNED, info.applied ? info.learned : false); }

export function prefsOf(t) {
  if (!t) return [];
  const out = [];
  if (t.mood === 'quiet') out.push('조용');
  for (const e of t.eat || []) out.push(...(EAT_PREFS[e] || []));
  if (t.walk === 'lots') out.push('산책');
  return [...new Set(out)];
}
/** 고른 것 수(분위기·먹을 것 하나하나·예산·걷기). */
export const pickedCount = (t) => (t ? (t.mood ? 1 : 0) + (t.eat || []).length + (t.budget ? 1 : 0) + (t.walk ? 1 : 0) : 0);
/** 야경 산책 + 걷기 조금만: 실내 위주면 바깥 명소가 뒤로 밀린다. */
export const conflict = (t) => !!(t && (t.eat || []).includes('night') && t.walk === 'little');

/** 한 줄 요약: "조용한 곳 · 디저트·카페 · 3만 원". 고른 게 없으면 ''. */
export function tasteSummary(t = savedTaste()) {
  if (!t || t.skipped) return '';
  const parts = [];
  if (t.mood === 'quiet') parts.push(tt('조용한 곳', 'Quiet'));
  if (t.mood === 'lively') parts.push(tt('북적여도 좋음', 'Lively'));
  for (const e of t.eat || []) { const r = EATS.find((x) => x[0] === e); if (r) parts.push(L(r)); }
  const b = BUDGETS.find((x) => x[0] === t.budget);
  if (b) parts.push(L(b));
  return parts.join(' · ');
}
/** 목록 위 줄에 쓰는 짧은 취향 이름: "조용한 곳·디저트". 고른 취향 말이 없으면 ''. */
export function tasteShort(t = savedTaste()) {
  if (!t || t.skipped) return '';
  const xs = [];
  if (t.mood === 'quiet') xs.push(tt('조용한 곳', 'quiet'));
  const short = { drink: tt('술', 'drinks'), meal: tt('식사', 'meals'), sweet: tt('디저트', 'dessert'), night: tt('야경', 'night views') };
  for (const e of t.eat || []) xs.push(short[e]);
  return xs.filter(Boolean).slice(0, 3).join(getLang() === 'en' ? ', ' : '·');
}

/** "이렇게 기억해 둘게요" 줄: [질문, 답]. */
export function rememberRows(t) {
  const any = tt('상관없어요', 'Any');
  const mood = t.mood === 'quiet' ? tt('조용한 곳', 'Quiet places') : t.mood === 'lively' ? tt('북적여도 좋아요', 'Lively is fine') : any;
  const eat = (t.eat || []).map((e) => L(EATS.find((x) => x[0] === e) || [e, e, e])).join(getLang() === 'en' ? ', ' : ' · ') || any;
  const b = BUDGETS.find((x) => x[0] === t.budget);
  const walk = t.walk === 'little' ? tt('조금만', 'Not much') : t.walk === 'lots' ? tt('많이 걸어도', 'A lot is fine') : any;
  return [[tt('분위기', 'Mood'), mood], [tt('먹고 싶은 것', 'Food'), eat], [tt('1인 예산', 'Budget'), b ? tt(`${b[1]}까지`, `Up to ${b[2]}`) : any], [tt('걷기', 'Walking'), walk]];
}

/** 설문을 저장한다. 서버 모델에 심는 데 실패해도(목 모드·모델 없음) 이 기기 값과 조건은 남는다. {seeded}. */
export async function submitTaste(t) {
  const clean = { mood: t.mood || null, eat: [...new Set(t.eat || [])], budget: t.budget || null, walk: t.walk || null, at: Date.now() };
  write(KEY, clean);
  if (MOCK) return { seeded: false, taste: clean };
  try {
    const res = await api.post('/api/preference/prefs', {
      prefs: prefsOf(clean), ...(clean.budget ? { budget_per_person: clean.budget } : {}),
      ...(clean.walk ? { indoor: clean.walk === 'little', walk: clean.walk } : {}),
    });
    if (res && res.seeded) write(LEARNED, true);
    return { seeded: !!(res && res.seeded), taste: clean };
  } catch (_) {
    return { seeded: false, taste: clean };
  }
}
export function skipTaste() { if (!savedTaste()) write(KEY, { skipped: true, at: Date.now() }); }
/** 설문 값 → 앱 조건(form) 조각: 1인 예산, 실내 위주. */
export function formPatch(t) {
  const out = {};
  if (t && t.budget) out.budget_per_person = t.budget;
  if (t && t.walk) out.indoor = t.walk === 'little';
  return out;
}

// ------------------------------------------------------------------ 설문 화면 조각(onboard.js 가 쓴다)
function tile(name, type, value, label, ico, on, cls = '') {
  return `<label class="tt-tile ${cls}${on ? ' on' : ''}"><input type="${type}" name="${name}" value="${esc(value)}"${on ? ' checked' : ''}>
    ${ico ? icon(ico) : ''}<span class="tt-l">${esc(label)}</span><span class="tt-on" aria-hidden="true">${icon('check', 16)}</span></label>`;
}
/** 질문 네 개. t = 처음 값. */
export function surveyHTML(t = {}) {
  return `<div class="tt-qs">
    <fieldset class="tt-q"><legend class="tt-qh">${esc(tt('분위기', 'Mood'))}</legend>
      <div class="tt-row tt-2">${MOODS.map((r) => tile('tt-mood', 'radio', r[0], L(r), r[3], t.mood === r[0], 'tt-inline')).join('')}</div></fieldset>
    <fieldset class="tt-q"><legend class="tt-qh"><span>${esc(tt('먹고 싶은 것', 'Food'))}</span><span class="tt-hint">${esc(tt('여러 개 골라도 돼요', 'Pick any'))}</span></legend>
      <div class="tt-row tt-2 tt-eat">${EATS.map((r) => tile('tt-eat', 'checkbox', r[0], L(r), r[3], (t.eat || []).includes(r[0]), 'tt-stack tt-multi')).join('')}</div></fieldset>
    <fieldset class="tt-q"><legend class="tt-qh">${esc(tt('1인 예산', 'Budget per person'))}</legend>
      <div class="tt-row tt-3">${BUDGETS.map((r) => tile('tt-budget', 'radio', String(r[0]), L(r), null, t.budget === r[0], 'tt-center')).join('')}</div></fieldset>
    <fieldset class="tt-q"><legend class="tt-qh">${esc(tt('걷기', 'Walking'))}</legend>
      <div class="tt-row tt-2">${WALKS.map((r) => tile('tt-walk', 'radio', r[0], L(r), r[3], t.walk === r[0], 'tt-inline')).join('')}</div></fieldset>
  </div>`;
}
/** 화면에서 고른 값. */
export function readSurvey(box) {
  const v = (n) => { const x = box.querySelector(`input[name="${n}"]:checked`); return x ? x.value : null; };
  return { mood: v('tt-mood'), eat: [...box.querySelectorAll('input[name="tt-eat"]:checked')].map((x) => x.value), budget: v('tt-budget') ? Number(v('tt-budget')) : null, walk: v('tt-walk') };
}
/** 고른 것에 따라 달라지는 반응 한 줄. */
export function reactionText(t) {
  if (conflict(t)) return { text: tt('조금만 걸으면 야경 산책은 뒤로 밀려요', 'With little walking, night-view walks move down'), warn: true };
  const n = pickedCount(t);
  if (!n) return { text: tt('취향은 순서를, 예산과 걷기는 후보를 정할 때 써요', 'Tastes set the order; budget and walking pick the options'), warn: false };
  return { text: tt(`좋아요, 고른 ${n}개를 추천에 쓸게요`, `Got it, we will use your ${n} picks`), warn: false };
}

// ------------------------------------------------------------------ 말랑이 토스트 (262:1478, 262:1518)
let toastTimer = 0;
const MALANG_S = '<img class="tt-toast-m" src="assets/mascot/malang-home.svg" alt="" width="34" height="34">';
/** 작은 말랑이와 한 줄. undo 가 있으면 [취소] 단추. */
export function tasteToast(message, { undo = null } = {}) {
  let el = document.querySelector('.tt-toast');
  if (!el) {
    el = document.createElement('div');
    el.className = 'tt-toast';
    el.setAttribute('role', 'status');
    el.setAttribute('aria-live', 'polite');
    document.body.appendChild(el);
  }
  el.innerHTML = `${MALANG_S}<span class="tt-toast-t">${esc(message)}</span>${undo ? `<button type="button" class="tt-toast-u">${esc(tt('취소', 'Undo'))}</button>` : ''}`;
  el.hidden = false;
  el.classList.remove('show');
  void el.offsetWidth;
  el.classList.add('show');
  const hide = () => { el.classList.remove('show'); setTimeout(() => { if (!el.classList.contains('show')) el.hidden = true; }, 200); };
  clearTimeout(toastTimer);
  toastTimer = setTimeout(hide, undo ? 6000 : 3600);
  const b = el.querySelector('.tt-toast-u');
  if (b) b.addEventListener('click', async () => {
    b.disabled = true;
    clearTimeout(toastTimer);
    try {
      const msg = await undo();
      el.querySelector('.tt-toast-t').textContent = msg || tt('취소했어요', 'Undone');
    } catch (_) {
      el.querySelector('.tt-toast-t').textContent = tt('취소하지 못했어요', 'Could not undo');
    }
    b.remove();
    toastTimer = setTimeout(hide, 2400);
  });
  return el;
}
