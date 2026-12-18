// 인원을 성인·청소년·어린이로 나눠 세는 공용 도구(#379). 극장·연극 예매처럼 연령별 스테퍼를 세 줄로 쌓는다.
// 조건 시트와 결과의 "인원 바꾸기" 시트가 같은 줄을 쓴다. party_size 는 늘 합계다.
import { tt, getLang } from './i18n.js';
import { esc, people } from './format.js';

export const AGE_KEYS = ['adult', 'teen', 'child'];
export const MAX_PARTY = 8;
const ROWS = {
  adult: [['성인', 'Adult'], ['만 19세 이상', '19 and over']],
  teen: [['청소년', 'Teen'], ['만 13~18세', 'Ages 13 to 18']],
  child: [['어린이', 'Child'], ['만 12세 이하', '12 and under']],
};

export const totalOf = (a) => AGE_KEYS.reduce((s, k) => s + (Number(a && a[k]) || 0), 0);

/** 폼·요청에서 연령 구성을 읽는다. party_ages 가 없으면 전원 성인(옛 요청과 같다). */
export function agesOf(src) {
  const pa = src && src.party_ages;
  if (pa && totalOf(pa) >= 1) return { adult: Number(pa.adult) || 0, teen: Number(pa.teen) || 0, child: Number(pa.child) || 0 };
  return { adult: Math.max(1, Math.min(MAX_PARTY, Number(src && src.party_size) || 2)), teen: 0, child: 0 };
}

export const hasMinor = (a) => ((a && a.teen) || 0) + ((a && a.child) || 0) > 0;

/** 어린이는 보호자(성인 또는 청소년) 없이 밤 일정을 짤 수 없다. 합계는 1~8명. */
export function canStep(a, key, delta) {
  const n = { ...a, [key]: (a[key] || 0) + delta };
  if (n[key] < 0) return false;
  const total = totalOf(n);
  if (total < 1 || total > MAX_PARTY) return false;
  return !(n.child > 0 && n.adult + n.teen === 0);
}

/** "성인 2 · 청소년 1". 어른만이면 지금처럼 "2명". */
export function partyLabel(a) {
  if (!hasMinor(a)) return people(totalOf(a));
  const en = getLang() === 'en';
  const names = { adult: ['성인', (n) => `${n} adult${n === 1 ? '' : 's'}`], teen: ['청소년', (n) => `${n} teen${n === 1 ? '' : 's'}`], child: ['어린이', (n) => `${n} child${n === 1 ? '' : 'ren'}`] };
  return AGE_KEYS.filter((k) => a[k]).map((k) => (en ? names[k][1](a[k]) : `${names[k][0]} ${a[k]}`)).join(' · ');
}

/** 폼에 연령 구성을 저장하고 합계를 party_size 에 맞춘다. */
export function setAges(form, a) {
  form.party_ages = { adult: a.adult || 0, teen: a.teen || 0, child: a.child || 0 };
  form.party_size = totalOf(form.party_ages);
  return form;
}

/** 요청에 실을 값. 어른만이어도 보낸다(서버가 합계를 party_size 로 맞춘다). */
export const agesPayload = (form) => { const a = agesOf(form); return { party_ages: a, party_size: totalOf(a) }; };

/** 세 줄 스테퍼. root 안의 [data-age] 줄을 bindParty 가 움직인다. */
export function partyRowsHTML(a, labelId = 'party-l') {
  return `<div class="party-rows" role="group" aria-labelledby="${esc(labelId)}">${AGE_KEYS.map((k) => `
    <div class="party-row" data-age="${k}">
      <span class="party-name" id="${esc(labelId)}-${k}">${esc(tt(...ROWS[k][0]))}<span class="party-age">${esc(tt(...ROWS[k][1]))}</span></span>
      <div class="stepper" role="group" aria-labelledby="${esc(labelId)}-${k}">
        <button type="button" data-delta="-1" aria-label="${esc(tt(`${ROWS[k][0][0]} 한 명 줄이기`, `One fewer ${ROWS[k][0][1].toLowerCase()}`))}">−</button>
        <output aria-live="polite" class="num">${a[k] || 0}</output>
        <button type="button" data-delta="1" aria-label="${esc(tt(`${ROWS[k][0][0]} 한 명 늘리기`, `One more ${ROWS[k][0][1].toLowerCase()}`))}">+</button>
      </div>
    </div>`).join('')}</div>`;
}

export function bindParty(root, a, onChange) {
  const paint = () => root.querySelectorAll('[data-age]').forEach((row) => {
    const k = row.dataset.age;
    row.querySelector('output').textContent = String(a[k] || 0);
    row.querySelectorAll('[data-delta]').forEach((b) => { b.disabled = !canStep(a, k, Number(b.dataset.delta)); });
  });
  root.querySelectorAll('[data-age] [data-delta]').forEach((b) => b.addEventListener('click', () => {
    const k = b.closest('[data-age]').dataset.age;
    const d = Number(b.dataset.delta);
    if (!canStep(a, k, d)) return;
    a[k] = (a[k] || 0) + d;
    paint();
    if (onChange) onChange(a);
  }));
  paint();
}
