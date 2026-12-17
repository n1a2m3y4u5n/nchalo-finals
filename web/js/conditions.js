// 조건(인원·예산·시간·귀가지·취향) 공용 도구: 홈과 AI 상담이 같은 조건 시트와 같은 /api/plan 요청을 쓴다.
// 홈의 문장 입력과 AI 상담을 하나로 합치면서 start.js에서 옮겨 왔다.
import { t, tt, getLang } from './i18n.js';
import { HOMES, nearestHome } from './state.js';
import { esc, won, dateLabel, hm, people } from './format.js';
import { modeLabel, openSheet } from './ui.js';

export const MODES = ['event', 'running', 'daily', 'foreign'];
export const PREFS = [['야경', 'Night view'], ['음식', 'Food'], ['디저트', 'Dessert'], ['조용한 곳', 'Quiet'], ['플로깅', 'Plogging']];
// event_id is picked once the event list arrives: the demo event (시연 행사, /api/events top) when there is one,
// otherwise FALLBACK_EVENT, otherwise the first event (#54).
export const DEFAULT_FORM = { mode: 'event', event_id: null, party_size: 2, budget_per_person: 50000, home: 'magok', prefs: [], gender: null };
export const FALLBACK_EVENT = 'ev-002';

export function tonightIso(hour = 20) {
  const f = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' });
  return `${f.format(new Date())}T${String(hour).padStart(2, '0')}:00:00+09:00`;
}

const EV_EN = [[/\s*\((?:가상|샘플)\)\s*/g, ' '], [/콘서트/g, 'concert'], [/공연/g, 'show'], [/경기/g, 'game'], [/페스티벌/g, 'festival'], [/팬미팅/g, 'fan meeting'], [/e스포츠/g, 'esports'], [/연말/g, 'year-end'], [/결승전/g, 'finals'], [/결승/g, 'final']];
export const evTitle = (e) => {
  const s = String(e.title || '').replace(/^\s*\[(?:샘플|시연|가상)\]\s*/, '');
  return getLang() === 'en' ? EV_EN.reduce((a, [re, to]) => a.replace(re, to), s).trim() : s;
};

/** 문장·AI가 읽은 요청을 폼에 옮긴다. 어느 공연인지는 "내 공연 줄"에서 고른 값을 그대로 둔다. */
export function formFromRequest(req, base) {
  const form = { ...DEFAULT_FORM, ...(base || {}) };
  if (!req) return form;
  if (MODES.includes(req.mode)) form.mode = req.mode;
  if (req.party_size) form.party_size = Math.max(1, Math.min(8, req.party_size));
  if (req.budget_per_person) form.budget_per_person = req.budget_per_person;
  const h = nearestHome(req.home);
  form.customHome = null;
  if (h) form.home = h.id;
  else if (req.home && typeof req.home.lat === 'number') {
    form.home = 'custom';
    form.customHome = { lat: req.home.lat, lng: req.home.lng, name: req.home.name || req.home_name || null };
  } else form.home = '';
  form.prefs = (req.prefs || []).filter((p) => PREFS.some(([ko]) => ko === p));
  if (req.gender === 'F' || req.gender === 'M') form.gender = req.gender;
  if (req.duration_min) form.duration_min = req.duration_min;
  return form;
}

export function homeName(form) {
  const h = HOMES.find((x) => x.id === form.home);
  if (h) return (getLang() === 'en' ? h.en : h.ko).replace(/\s*\(.*\)$/, '');
  if (form.home === 'custom' && form.customHome) return form.customHome.name || tt('문장 속 위치', 'from your sentence');
  return null;
}

/** 확인 카드에 쓰는 줄: [이름, 값]. 시간은 폼이나 읽은 요청에서. */
export function conditionRows(form, req) {
  const en = getLang() === 'en';
  const min = form.duration_min || (req && req.duration_min) || null;
  const prefs = (form.prefs || []).map((p) => (en ? (PREFS.find(([k]) => k === p) || [p, p])[1] : p));
  return [
    [tt('인원', 'Group'), people(form.party_size)],
    [tt('1인 예산', 'Budget per person'), won(form.budget_per_person)],
    [tt('시간', 'Time'), min ? tt(`${Math.round(min / 6) / 10}시간`, `${Math.round(min / 6) / 10} h`) : tt('3시간 안팎', 'About 3 h')],
    [tt('귀가지', 'Heading home to'), homeName(form) || tt('정하지 않음', 'Not set')],
    [tt('취향', 'Likes'), prefs.length ? prefs.join(', ') : tt('특별히 없음', 'No preference')],
  ];
}

/** 폼 → POST /api/plan 요청. base는 문장·AI가 읽은 원래 요청(시간·러닝 거리 등). */
export function requestFromForm(form, events, base = {}) {
  const home = HOMES.find((h) => h.id === form.home);
  const ev = (events || []).find((x) => x.id === form.event_id);
  return {
    area: form.mode === 'event' && ev ? (ev.area || 'jamsil') : (base.area || 'jamsil'), // 문장에서 읽은 동네가 고른 공연 동네를 바꾸지 않게
    mode: form.mode,
    event_id: form.mode === 'event' ? (form.event_id || base.event_id || null) : null,
    start: form.mode === 'event' && ev ? ev.end : (base.start && base.mode === form.mode ? base.start : tonightIso(20)),
    duration_min: form.duration_min || base.duration_min || (form.mode === 'running' ? 150 : 180),
    party_size: form.party_size,
    budget_per_person: form.budget_per_person,
    prefs: [...new Set([...(form.prefs || []), ...((base.prefs || []).filter((p) => /km$/i.test(p)))])],
    home: home ? { lat: home.lat, lng: home.lng } : (form.home === 'custom' && form.customHome ? { lat: form.customHome.lat, lng: form.customHome.lng } : null),
    gender: form.gender || null,
    lang: form.mode === 'foreign' ? 'en' : getLang(),
  };
}

/** 조건 고치기 시트. form을 그 자리에서 바꾸고, 닫히면 onClose(form). */
export function openConditions({ form, events = [], onClose }) {
  const en = getLang() === 'en';
  const real = (e) => e.source === 'kopis' || e.source === 'seoul-culture';
  const label = (e) => `${dateLabel(e.start)} ${e.times_known === false ? '' : `${hm(e.end)} ${en ? 'ends' : '종료'} · `}${evTitle(e)}`;
  const groups = [[tt('실제 공연', 'Real shows'), events.filter(real)], [tt('샘플 행사', 'Sample events'), events.filter((e) => !real(e))]].filter(([, xs]) => xs.length);
  const evOpts = `<option value="">${esc(t('start.noEvent'))}</option>` + groups.map(([g, xs]) => `<optgroup label="${esc(g)}">${xs.map((e) => `<option value="${esc(e.id)}" ${e.id === form.event_id ? 'selected' : ''}>${esc(label(e))}</option>`).join('')}</optgroup>`).join('');
  const customOpt = form.home === 'custom' && form.customHome ? `<option value="custom" selected>${esc(form.customHome.name || tt('문장에서 찾은 위치', 'From your sentence'))}</option>` : '';
  const dlg = openSheet({
    title: t('start.details'),
    body: `
      <fieldset class="field"><legend>${esc(t('start.mode'))}</legend>
        <div class="seg seg-4">${MODES.map((m) => `<label><input type="radio" name="c-mode" value="${m}" ${form.mode === m ? 'checked' : ''}><span>${esc(m === 'running' ? t('nav.runShort') : m === 'foreign' ? tt('외국인', 'Visitor') : modeLabel(m))}</span></label>`).join('')}</div></fieldset>
      <div class="field" data-role="c-event" ${form.mode === 'event' ? '' : 'hidden'}>
        <label for="c-ev">${esc(t('start.event'))}</label>
        <select id="c-ev" class="input">${evOpts}</select>
      </div>
      <div class="field-grid two">
        <div class="field">
          <span class="label" id="c-party-l">${esc(t('start.party'))}</span>
          <div class="stepper" role="group" aria-labelledby="c-party-l">
            <button type="button" data-step="-1" aria-label="${esc(tt('한 명 줄이기', 'One fewer'))}">−</button>
            <output id="c-party" aria-live="polite" class="num">${esc(people(form.party_size))}</output>
            <button type="button" data-step="1" aria-label="${esc(tt('한 명 늘리기', 'One more'))}">+</button>
          </div>
        </div>
        <div class="field">
          <label for="c-budget">${esc(t('start.budget'))}</label>
          <div class="input-suffix"><input id="c-budget" class="input num" type="number" inputmode="numeric" min="5000" max="500000" step="5000" value="${form.budget_per_person}"><span>${en ? 'KRW' : '원'}</span></div>
        </div>
      </div>
      <div class="field">
        <label for="c-home">${esc(t('start.home'))}</label>
        <select id="c-home" class="input">
          <option value="">${esc(t('start.homeNone'))}</option>${customOpt}
          ${HOMES.map((h) => `<option value="${h.id}" ${form.home === h.id ? 'selected' : ''}>${esc(en ? h.en : h.ko)}</option>`).join('')}
        </select>
      </div>
      <fieldset class="field"><legend>${esc(t('start.gender'))}</legend>
        <div class="seg">${[['F', t('gender.F')], ['M', t('gender.M')], ['', t('start.genderNone')]].map(([v, l]) => `<label><input type="radio" name="c-gender" value="${v}" ${(form.gender || '') === v ? 'checked' : ''}><span>${esc(l)}</span></label>`).join('')}</div>
        <p class="hint" style="margin-top:8px">${esc(tt('동승 택시는 같은 성별끼리만 묶어요.', 'Shared taxis pair the same gender only.'))}</p></fieldset>
      <fieldset class="field"><legend>${esc(t('start.prefs'))}</legend>
        <div class="chip-wrap">${PREFS.map(([ko, enL]) => `<label class="chip chip-check"><input type="checkbox" name="c-prefs" value="${esc(ko)}" ${(form.prefs || []).includes(ko) ? 'checked' : ''}><span>${esc(en ? enL : ko)}</span></label>`).join('')}</div></fieldset>
      ${events.some((e) => e.source === 'sample') ? `<p class="caption">${esc(tt('샘플 행사는 서버에 공연 일정 키가 없을 때 쓰는 가상 일정이에요.', 'Sample events are made-up dates used when the server has no showtime key.'))}</p>` : ''}`,
    foot: `<button type="button" class="btn btn-primary" data-close>${esc(t('start.done'))}</button>`,
    onClose: () => { if (onClose) onClose(form); },
  });
  const setParty = (n) => { form.party_size = Math.max(1, Math.min(8, n)); dlg.querySelector('#c-party').textContent = people(form.party_size); };
  dlg.querySelectorAll('input[name="c-mode"]').forEach((r) => r.addEventListener('change', () => { form.mode = r.value; dlg.querySelector('[data-role="c-event"]').hidden = r.value !== 'event'; }));
  dlg.querySelector('#c-ev').addEventListener('change', (e) => { form.event_id = e.target.value || null; });
  dlg.querySelectorAll('[data-step]').forEach((b) => b.addEventListener('click', () => setParty(form.party_size + Number(b.dataset.step))));
  dlg.querySelector('#c-budget').addEventListener('change', (e) => { form.budget_per_person = Math.max(5000, Number(e.target.value) || 50000); });
  dlg.querySelector('#c-home').addEventListener('change', (e) => { form.home = e.target.value; });
  dlg.querySelectorAll('input[name="c-gender"]').forEach((r) => r.addEventListener('change', () => { form.gender = r.value || null; }));
  dlg.querySelectorAll('input[name="c-prefs"]').forEach((c) => c.addEventListener('change', () => {
    form.prefs = [...dlg.querySelectorAll('input[name="c-prefs"]:checked')].map((x) => x.value);
  }));
  return dlg;
}

// "확정", "이걸로 해줘", "좋아 확정", "confirm" 같은 말은 AI에 보내지 않고 확인 카드의 확정 단추와 같게 처리한다.
const CONFIRM_RE = [
  /^(좋아요?|좋습니다|좋네요?|네|넵|예|응|그래요?|오케이|ㅇㅇ|ok|okay)?(이걸로|이거로|이것으로|이대로|그걸로|그거로|그대로|이조건으로|그조건으로)?(확정|결정|진행|ㄱㄱ|고고)(해|해요|해줘|해줘요|해주세요|할게|할게요|합니다|이요|요|할래|할래요)?$/,
  /^(좋아요?|네|넵|응|그래|오케이|ok)?(이걸로|이거로|이것으로|이대로|그걸로|그거로|그대로|이조건으로|그조건으로)(해|해요|해줘|해줘요|해주세요|할게|할게요|갈게|갈게요|요|진행해줘|예약해줘|할래|할래요)?$/,
  /^(yes|ok|okay|sure|great|looksgood|soundsgood)?(confirm|confirmed|confirmit|goahead|gowiththis|gowiththat|letsgowiththis|letsdoit|bookit|lockitin|thisone|thatsit)(please)?$/,
];
export function isConfirmPhrase(text) {
  const s = String(text || '').toLowerCase().replace(/[\s.,!?~'"’`·…]+/g, '');
  return !!s && s.length <= 24 && CONFIRM_RE.some((re) => re.test(s));
}
