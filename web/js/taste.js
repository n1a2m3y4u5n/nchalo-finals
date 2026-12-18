// 취향 설문(Figma 확인 14 · 2차, 페이지 258:246 · #471 보기 확대). 첫 진입 셋째 단계이자 메뉴 "내 취향 바꾸기"에서 다시 여는 화면.
// 질문: 분위기 · 먹고 싶은 것 · 마실 것 · 하고 싶은 것 · 1인 예산 · 이동 · 피하고 싶은 것 · 그 밖에 원하는 것(주관식). 단계는 하나, 보기만 늘었다.
// 보기 키는 server/taste.py KEYS · engine/tastefit.py 와 같다(엔진이 가게 업종·이름으로 맞추는 것만 둔다).
//  - 취향 말(prefs)은 POST /api/preference/prefs 로 일행 취향 모델에 심고, 같은 요청의 보기·주관식은 서버가 저장해
//    /api/plan·AI 상담이 엔진 요청(taste)과 맥락으로 쓴다.
//  - 1인 예산과 걷기(indoor)는 앱 조건(form)에도 넣는다. 예산은 5,000원 단위 5,000~300,000원 아무 값이나 된다.
// 이 기기에는 localStorage nchalo.taste.v1 에 고른 값을 둔다(메뉴 줄, 다시 할 때의 처음 값, 로더의 취향 단계 표시 여부).
import { tt, getLang } from './i18n.js';
import { esc } from './format.js';
import { api, MOCK } from './api.js';

const KEY = 'nchalo.taste.v1';
const LEARNED = 'nchalo.taste.learned';

export const BUDGET_MIN = 5000;
export const BUDGET_MAX = 300000;
export const BUDGET_STEP = 5000;
export const NOTE_MAX = 200;
// [키, 한국어, 영어]
export const MOODS = [['quiet', '조용한', 'Quiet'], ['talk', '대화하기 좋은', 'Good for talking'], ['lively', '시끌벅적', 'Lively'], ['emotional', '감성', 'Cozy & stylish'], ['oldschool', '노포', 'Old-school'], ['rooftop', '루프탑·야외', 'Rooftop & outdoor'], ['solo', '혼자도 편한', 'Easy to go solo']];
// 앞의 8개만 먼저 보이고 나머지는 "더 보기" 뒤에 둔다(EAT_SHOWN).
export const EATS = [['korean', '한식', 'Korean'], ['meat', '고기', 'Meat'], ['seafood', '해산물', 'Seafood'], ['japanese', '일식', 'Japanese'], ['chinese', '중식', 'Chinese'], ['western', '양식', 'Western'], ['dessert', '디저트', 'Dessert'], ['cafe', '카페', 'Café'], ['bunsik', '분식', 'Snack bar'], ['chicken', '치킨·호프', 'Chicken & pub'], ['pizzaburger', '피자·버거', 'Pizza & burgers'], ['asian', '아시안', 'Asian'], ['bakery', '베이커리', 'Bakery']];
const EAT_SHOWN = 8;
const DRINK_SHOWN = 6;
export const DRINKS = [['none', '술 안 마셔요', 'No alcohol'], ['light', '가볍게 한두 잔', 'A glass or two'], ['full', '제대로', 'Properly'], ['wine', '와인', 'Wine'], ['cocktail', '칵테일', 'Cocktails'], ['beer', '맥주', 'Beer'], ['soju', '소주', 'Soju'], ['highball', '하이볼·위스키', 'Highball & whisky'], ['traditional', '전통주', 'Traditional liquor']];
export const WALKS = [['lots', '많이 걸어도 괜찮아요', 'A lot of walking is fine'], ['little', '조금만 걷고 싶어요', 'Not much walking'], ['taxi', '택시도 괜찮아요', 'A taxi is fine']];
export const AVOIDS = [['spicy', '매운 것', 'Spicy food'], ['seafood', '해산물', 'Seafood'], ['raw', '날것', 'Raw food'], ['meat', '고기', 'Meat'], ['pub', '술집', 'Pubs'], ['queue', '줄 서는 곳', 'Places with queues'], ['karaoke', '노래방', 'Karaoke'], ['activity', '놀거리', 'Activities']];
// 하고 싶은 것(#activities): 엔진이 놀거리 정거장(노래방·보드게임카페 등)으로 맞춘다. 앞의 6개만 먼저 보인다.
export const PLAYS = [['karaoke', '노래방', 'Karaoke'], ['boardgame', '보드게임', 'Board games'], ['escape', '방탈출', 'Escape room'], ['game', '오락실·인형뽑기', 'Arcade & claw machines'], ['bowling', '볼링', 'Bowling'], ['photo', '사진 찍기', 'Photo booth'], ['cinema', '영화', 'Late film'], ['walk', '야경 산책', 'Night walk'], ['exhibit', '전시·팝업', 'Exhibitions & pop-ups'], ['climbing', '클라이밍', 'Climbing'], ['vr', 'VR방', 'VR arcade'], ['screen_baseball', '스크린야구', 'Screen baseball'], ['craft', '공방·원데이클래스', 'Craft class'], ['pingpong', '탁구', 'Table tennis']];
const PLAY_SHOWN = 6;
const AVOID_SHOWN = 6;
// 빠른 선택(원). 그 밖의 금액은 "직접 입력".
export const BUDGETS = [[10000, '1만 원', '₩10k'], [20000, '2만 원', '₩20k'], [30000, '3만 원', '₩30k'], [50000, '5만 원', '₩50k'], [70000, '7만 원', '₩70k'], [100000, '10만 원', '₩100k']];
// 설문 → 기존 엔진 어휘(engine/router.py PREF_KINDS). 일행 취향 모델의 처음 값에만 쓰고, 가게 맞춤은 서버·엔진이 보기 키로 한다.
const EAT_PREFS = { korean: '맛집', meat: '맛집', seafood: '맛집', japanese: '맛집', chinese: '맛집', western: '맛집', bunsik: '맛집', pizzaburger: '맛집', asian: '맛집', chicken: '술', dessert: '디저트', bakery: '디저트', cafe: '카페' };
const MOOD_PREFS = { quiet: ['조용'], talk: ['조용'], oldschool: ['노포'], rooftop: ['야경', '산책'] };
const DRINK_TYPES = ['wine', 'cocktail', 'beer', 'soju', 'highball', 'traditional'];

const ICONS = {
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
};
export const icon = (n, size = 24) => `<svg class="tt-ico" viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[n] || ''}</svg>`;

const L = (row) => (getLang() === 'en' ? row[2] : row[1]);
const nameOf = (table, key) => { const r = table.find((x) => x[0] === key); return r ? L(r) : null; };
const read = (k) => { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (_) { return null; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* 저장이 막힌 기기: 이번 화면에서만 */ } };
const keys = (table, v) => [...new Set((Array.isArray(v) ? v : []).filter((k) => table.some((r) => r[0] === k)))];

/** 금액 표기: 35,000원 · 3만 원(만 원 단위일 때). */
export const fmtWon = (n) => (n % 10000 === 0 ? tt(`${n / 10000}만 원`, `₩${n / 1000}k`) : tt(`${n.toLocaleString('ko-KR')}원`, `₩${n.toLocaleString('en-US')}`));
/** 직접 입력 값 확인: 5,000원 단위 5,000~300,000원이면 숫자, 아니면 null. */
export function parseBudget(text) {
  const n = Number(String(text === null || text === undefined ? '' : text).replace(/[^\d]/g, ''));
  return Number.isInteger(n) && n >= BUDGET_MIN && n <= BUDGET_MAX && n % BUDGET_STEP === 0 ? n : null;
}

/** 예전 모양({mood:'quiet', eat:['drink', 'sweet'…]})을 지금 모양으로 옮긴다. */
function migrate(t) {
  if (!t || typeof t !== 'object' || t.skipped) return t;
  const eatOld = Array.isArray(t.eat) ? t.eat : [];
  const newEat = keys(EATS, eatOld);
  const eat = newEat.length ? newEat : eatOld.includes('sweet') ? ['dessert', 'cafe'] : [];
  const drink = keys(DRINKS, t.drink || (eatOld.includes('drink') ? ['light'] : []));
  const mood = keys(MOODS, typeof t.mood === 'string' ? [t.mood] : t.mood);
  const walk = WALKS.some((r) => r[0] === t.walk) ? t.walk : null;
  const budget = Number.isInteger(t.budget) && t.budget > 0 ? t.budget : null;
  return { mood, eat, drink, play: keys(PLAYS, t.play), walk, avoid: keys(AVOIDS, t.avoid), budget, note: typeof t.note === 'string' ? t.note.slice(0, NOTE_MAX) : '', at: t.at };
}

/** 이 기기에 남긴 설문. {mood:[], eat:[], drink:[], budget, walk, avoid:[], note} 또는 null. 건너뛰었으면 {skipped:true}. */
export function savedTaste() { const t = read(KEY); return t && typeof t === 'object' ? migrate(t) : null; }
export const tasteAsked = () => !!savedTaste();
/** 순서를 정할 근거가 있는 일행인지: 설문을 했거나, 지난 추천 응답이 배운 기록이 있다고 했을 때. 로더의 취향 단계는 이때만 보인다. */
export function tasteKnown() {
  const t = savedTaste();
  return !MOCK && (!!(t && !t.skipped && (prefsOf(t).length || pickedCount(t))) || read(LEARNED) === true);
}
/** /api/plan·상담 응답의 preference 를 보고 기억한다(다음 로더의 단계 줄을 정직하게). */
export function noteLearned(info) { if (info && typeof info.learned === 'boolean') write(LEARNED, info.applied ? info.learned : false); }

export function prefsOf(t) {
  if (!t || t.skipped) return [];
  const out = [];
  for (const m of t.mood || []) out.push(...(MOOD_PREFS[m] || []));
  for (const e of t.eat || []) if (EAT_PREFS[e] && !(t.avoid || []).includes(e)) out.push(EAT_PREFS[e]);
  const d = t.drink || [];
  if (!d.includes('none') && d.some((k) => k === 'full' || DRINK_TYPES.includes(k))) out.push('술');
  if (t.walk === 'lots') out.push('산책');
  const uniq = [...new Set(out)];
  return (t.avoid || []).includes('pub') || d.includes('none') ? uniq.filter((x) => x !== '술') : uniq;
}
/** 고른 것 수(보기 하나하나·예산·이동·주관식). */
export const pickedCount = (t) => (t && !t.skipped ? (t.mood || []).length + (t.eat || []).length + (t.drink || []).length + (t.play || []).length + (t.avoid || []).length + (t.budget ? 1 : 0) + (t.walk ? 1 : 0) + (t.note ? 1 : 0) : 0);
/** 조금만 걷기 + 루프탑·야외: 실내 위주면 바깥 장소가 뒤로 밀린다. */
export const conflict = (t) => !!(t && (t.mood || []).includes('rooftop') && t.walk === 'little');

const joinKo = (xs) => xs.join(getLang() === 'en' ? ', ' : ' · ');
const namesOf = (table, ks) => (ks || []).map((k) => nameOf(table, k)).filter(Boolean);

/** 한 줄 요약: "조용한 · 한식 · 맥주 · 3만 원 외 2개". 고른 게 없으면 ''. */
export function tasteSummary(t = savedTaste()) {
  if (!t || t.skipped) return '';
  const parts = [...namesOf(MOODS, t.mood), ...namesOf(EATS, t.eat), ...namesOf(DRINKS, t.drink), ...namesOf(PLAYS, t.play)];
  if (t.budget) parts.push(fmtWon(t.budget));
  const shown = parts.slice(0, 4);
  return joinKo(parts.length > 4 ? [...shown, tt(`외 ${parts.length - 4}개`, `+${parts.length - 4}`)] : shown);
}
/** 목록 위 줄에 쓰는 짧은 취향 이름: "조용한·한식·맥주". 고른 취향 말이 없으면 ''. */
export function tasteShort(t = savedTaste()) {
  if (!t || t.skipped) return '';
  const xs = [...namesOf(MOODS, (t.mood || []).slice(0, 1)), ...namesOf(EATS, t.eat), ...namesOf(DRINKS, (t.drink || []).filter((k) => DRINK_TYPES.includes(k)))];
  return xs.slice(0, 3).join(getLang() === 'en' ? ', ' : '·');
}

/** "이렇게 기억해 둘게요" 줄: [질문, 답]. */
export function rememberRows(t) {
  const any = tt('상관없어요', 'Any');
  const list = (table, ks, none = any) => joinKo(namesOf(table, ks)) || none;
  const rows = [[tt('분위기', 'Mood'), list(MOODS, t.mood)], [tt('먹고 싶은 것', 'Food'), list(EATS, t.eat)], [tt('마실 것', 'Drinks'), list(DRINKS, t.drink)], [tt('하고 싶은 것', 'Things to do'), list(PLAYS, t.play)],
    [tt('1인 예산', 'Budget'), t.budget ? tt(`${fmtWon(t.budget)}까지`, `Up to ${fmtWon(t.budget)}`) : any], [tt('이동', 'Getting around'), nameOf(WALKS, t.walk) || any],
    [tt('피하고 싶은 것', 'Avoid'), list(AVOIDS, t.avoid, tt('없어요', 'None'))]];
  if (t.note) rows.push([tt('그 밖에', 'Other'), t.note]);
  return rows;
}

/** 설문을 저장한다. 서버 모델에 심는 데 실패해도(목 모드·모델 없음) 이 기기 값과 조건은 남는다. {seeded}. */
export async function submitTaste(t) {
  const clean = { mood: keys(MOODS, t.mood), eat: keys(EATS, t.eat), drink: keys(DRINKS, t.drink), play: keys(PLAYS, t.play), budget: t.budget || null, walk: t.walk || null,
    avoid: keys(AVOIDS, t.avoid), note: String(t.note || '').replace(/\s+/g, ' ').trim().slice(0, NOTE_MAX), at: Date.now() };
  write(KEY, clean);
  if (MOCK) return { seeded: false, taste: clean };
  try {
    const res = await api.post('/api/preference/prefs', {
      prefs: prefsOf(clean), ...(clean.budget ? { budget_per_person: clean.budget } : {}),
      ...(clean.walk ? { indoor: clean.walk === 'little', walk: clean.walk } : {}),
      mood: clean.mood, eat: clean.eat, drink: clean.drink, play: clean.play, avoid: clean.avoid, note: clean.note,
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
function tile(name, type, value, label, on, cls = '') {
  return `<label class="tt-tile ${cls}${on ? ' on' : ''}"><input type="${type}" name="${name}" value="${esc(value)}"${on ? ' checked' : ''}>
    <span class="tt-l">${esc(label)}</span><span class="tt-on" aria-hidden="true">${icon('check', 16)}</span></label>`;
}
const group = (title, hint, body) => `<fieldset class="tt-q"><legend class="tt-qh"><span>${esc(title)}</span>${hint ? `<span class="tt-hint">${esc(hint)}</span>` : ''}</legend>${body}</fieldset>`;
// shown 개만 먼저 보이고 나머지는 "더 보기" 칸 뒤에 둔다. 접힌 칸에 고른 값이 있으면 처음부터 펼친다. 긴 이름은 두 칸을 차지한다.
const multi = (name, table, picked, shown = table.length) => {
  const open = table.slice(shown).some((r) => picked.includes(r[0]));
  const cell = (r, i) => `${i === shown && !open ? `<button type="button" class="tt-more" data-more="${name}">${esc(tt(`더 보기 ${table.length - shown}개`, `${table.length - shown} more`))}</button>` : ''}${tile(name, 'checkbox', r[0], L(r), picked.includes(r[0]), `tt-multi${L(r).length > 7 ? ' tt-wide' : ''}${i >= shown && !open ? ' tt-folded' : ''}`)}`;
  return `<div class="tt-row tt-opts" data-group="${name}">${table.map(cell).join('')}</div>`;
};

/** 질문 일곱 개. t = 처음 값. */
export function surveyHTML(t = {}) {
  const budget = t.budget || null;
  const custom = !!budget && !BUDGETS.some((r) => r[0] === budget);
  const any = tt('여러 개 골라도 돼요', 'Pick any');
  return `<div class="tt-qs">
    ${group(tt('분위기', 'Mood'), any, multi('tt-mood', MOODS, t.mood || []))}
    ${group(tt('먹고 싶은 것', 'Food'), any, multi('tt-eat', EATS, t.eat || [], EAT_SHOWN))}
    ${group(tt('마실 것', 'Drinks'), any, multi('tt-drink', DRINKS, t.drink || [], DRINK_SHOWN))}
    ${group(tt('하고 싶은 것', 'Things to do'), any, multi('tt-play', PLAYS, t.play || [], PLAY_SHOWN))}
    ${group(tt('1인 예산', 'Budget per person'), '', `<div class="tt-row tt-budgets">${BUDGETS.map((r) => tile('tt-budget', 'radio', String(r[0]), L(r), budget === r[0], 'tt-center')).join('')}${tile('tt-budget', 'radio', 'custom', tt('직접 입력', 'Other amount'), custom, 'tt-center tt-custom')}</div>
      <div class="tt-money-box" data-role="money-box"${custom ? '' : ' hidden'}>
        <label class="tt-money-l" for="tt-money">${esc(tt('1인 예산', 'Budget per person'))}</label>
        <input id="tt-money" class="tt-money" data-role="money" type="text" inputmode="numeric" autocomplete="off" enterkeyhint="done" placeholder="${esc(tt('예: 35,000원', 'e.g. 35,000'))}" value="${custom ? esc(`${budget.toLocaleString('ko-KR')}원`) : ''}" aria-describedby="tt-money-h">
        <p class="tt-money-h" id="tt-money-h" data-role="money-hint">${esc(tt('5,000원 단위로 5,000원부터 300,000원까지', 'In steps of 5,000 won, from 5,000 to 300,000'))}</p>
      </div>`)}
    ${group(tt('이동', 'Getting around'), '', `<div class="tt-row tt-list">${WALKS.map((r) => tile('tt-walk', 'radio', r[0], L(r), t.walk === r[0], 'tt-inline')).join('')}</div>`)}
    ${group(tt('피하고 싶은 것', 'Avoid'), any, multi('tt-avoid', AVOIDS, t.avoid || [], AVOID_SHOWN))}
    <fieldset class="tt-q"><legend class="tt-qh"><label for="tt-note">${esc(tt('그 밖에 원하는 것', 'Anything else'))}</label><span class="tt-hint">${esc(tt('선택', 'Optional'))}</span></legend>
      <textarea id="tt-note" class="tt-note-in" data-role="note" rows="3" maxlength="${NOTE_MAX}" placeholder="${esc(tt('예: 조용하고 안주가 맛있는 곳, 막차 전에 끝나면 좋겠어요', 'e.g. a quiet place with good snacks, done before the last train'))}">${esc(t.note || '')}</textarea>
      <p class="tt-count" data-role="count">${(t.note || '').length}/${NOTE_MAX}</p></fieldset>
  </div>`;
}

/** 방금 바뀐 칸에 맞춰 서로 어긋나는 보기를 푼다(술 안 마셔요 ↔ 다른 술, 가볍게 ↔ 제대로, 먹고 싶은 것 ↔ 피하고 싶은 것). */
export function settleSurvey(form, target) {
  if (!target || !target.name) return;
  const set = (name, val, on) => { const x = form.querySelector(`input[name="${name}"][value="${val}"]`); if (x) x.checked = on; };
  const all = (name) => [...form.querySelectorAll(`input[name="${name}"]`)];
  const v = target.value;
  if (target.name === 'tt-drink' && target.checked) {
    if (v === 'none') all('tt-drink').forEach((x) => { if (x.value !== 'none') x.checked = false; });
    else { set('tt-drink', 'none', false); set('tt-avoid', 'pub', false); }
    if (v === 'light') set('tt-drink', 'full', false);
    if (v === 'full') set('tt-drink', 'light', false);
  }
  if (target.name === 'tt-avoid' && target.checked) {
    if (v === 'pub') all('tt-drink').forEach((x) => { if (x.value !== 'none') x.checked = false; });
    if (v === 'seafood' || v === 'meat') set('tt-eat', v, false);
    if (v === 'karaoke') set('tt-play', 'karaoke', false);
    if (v === 'activity') all('tt-play').forEach((x) => { x.checked = false; });
  }
  if (target.name === 'tt-play' && target.checked) { set('tt-avoid', 'activity', false); if (v === 'karaoke') set('tt-avoid', 'karaoke', false); }
  if (target.name === 'tt-eat' && target.checked && (v === 'seafood' || v === 'meat')) set('tt-avoid', v, false);
}
/** 직접 입력 칸을 "35,000원" 꼴로 맞춘다. 숫자만 남긴다. 끝의 "원"을 지우면 마지막 숫자를 지운 것으로 본다. 숫자(없으면 null)를 돌려준다. */
export function formatMoneyInput(input, deletedUnit = false) {
  let digits = input.value.replace(/[^\d]/g, '');
  if (deletedUnit && digits) digits = digits.slice(0, -1);
  digits = digits.replace(/^0+/, '').slice(0, 7);
  input.value = digits ? `${Number(digits).toLocaleString('ko-KR')}원` : '';
  const pos = digits ? input.value.length - 1 : 0;
  try { input.setSelectionRange(pos, pos); } catch (_) { /* 일부 입력 방식은 위치를 못 옮긴다 */ }
  return digits ? Number(digits) : null;
}
/** 화면에서 고른 값. 예산이 "직접 입력"이면 입력 칸의 값(잘못됐으면 budgetBad = true). */
export function readSurvey(box) {
  const one = (n) => { const x = box.querySelector(`input[name="${n}"]:checked`); return x ? x.value : null; };
  const many = (n) => [...box.querySelectorAll(`input[name="${n}"]:checked`)].map((x) => x.value);
  const b = one('tt-budget');
  const money = box.querySelector('[data-role="money"]');
  const budget = b === 'custom' ? parseBudget(money ? money.value : '') : b ? Number(b) : null;
  const note = box.querySelector('[data-role="note"]');
  return { mood: many('tt-mood'), eat: many('tt-eat'), drink: many('tt-drink'), play: many('tt-play'), budget, budgetBad: b === 'custom' && budget === null, walk: one('tt-walk'), avoid: many('tt-avoid'), note: note ? note.value : '' };
}
/** 고른 것에 따라 달라지는 반응 한 줄. */
export function reactionText(t) {
  if (conflict(t)) return { text: tt('조금만 걸으면 루프탑·야외는 뒤로 밀려요', 'With little walking, rooftop and outdoor places move down'), warn: true };
  if (t.budgetBad) return { text: tt('예산은 5,000원 단위로 5,000~300,000원이에요', 'Budget: 5,000 to 300,000 won in steps of 5,000'), warn: true };
  const n = pickedCount(t);
  return { text: '', warn: false }; // 안내는 위 설명 한 줄이 한다. 같은 말을 한 번 더 보이지 않는다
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
