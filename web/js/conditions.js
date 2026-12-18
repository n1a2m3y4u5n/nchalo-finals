// 조건(인원·예산·시간·귀가지·취향) 공용 도구: 홈과 AI 상담이 같은 조건 시트와 같은 /api/plan 요청을 쓴다.
// 홈의 문장 입력과 AI 상담을 하나로 합치면서 start.js에서 옮겨 왔다.
import { t, tt, getLang } from './i18n.js';
import { HOMES, nearestHome } from './state.js';
import { esc, won, dateLabel, hm, people, dayKey } from './format.js';
import { activeDate, isFuture, startIso, defaultTime, clampTime, whenText } from './date-pick.js';
import { modeLabel, openSheet } from './ui.js';
import { agesOf, agesPayload, bindParty, partyLabel, partyRowsHTML, setAges } from './party.js';

export const MODES = ['event', 'daily', 'foreign'];
// 값은 엔진 어휘(engine/router.py PREF_KINDS)만: 예전 '음식'·'조용한 곳'은 엔진이 모르는 말이라 아무 효과가 없었다(#368).
// [값, 한국어 이름, 영어 이름].
export const PREFS = [['야경', '야경', 'Night view'], ['맛집', '식사', 'Food'], ['술', '술', 'Drinks'], ['디저트', '디저트', 'Dessert'], ['카페', '카페', 'Café'], ['조용', '조용한 곳', 'Quiet'], ['산책', '산책', 'Walk']];
const PREF_OLD = { 음식: '맛집', '조용한 곳': '조용' }; // 저장된 예전 값
export const prefLabel = (v) => { const r = PREFS.find(([k]) => k === v); return r ? r[getLang() === 'en' ? 2 : 1] : v; };
// event_id is picked once the event list arrives: the demo event (시연 행사, /api/events top) when there is one,
// otherwise FALLBACK_EVENT, otherwise the first event (#54).
export const DEFAULT_FORM = { mode: 'event', event_id: null, party_size: 2, party_ages: { adult: 2, teen: 0, child: 0 }, budget_per_person: 50000, home: '', prefs: [], gender: null }; // 집 미정이 기본(#757): 예시 동네(마곡)를 확정값처럼 보내지 않는다
export const FALLBACK_EVENT = 'ev-002';

// 공연 없이 이용(daily): 서버 /api/plan(server/main.py)은 시작 시각이 없으면 지금 시각(10분 올림)으로 채우고, 엔진은 출발점을
// 동네 명소(한강공원·석촌호수 등, 동선마다 다름)로 잡는다. 분산 보상(pigouvian)과 출발 시각 배정 설명은 행사 모드에만 있다.
export const NO_SHOW = '__none';
export const isNoShow = (form) => !!form && form.mode === 'daily';
function kstNow() {
  const [h, m] = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date()).split(':').map(Number);
  return h * 60 + m;
}
/** 공연 없이 고른 날짜·시작 시각의 한국 시각 ISO. 오늘이고 시각도 안 골랐으면 undefined(서버가 지금으로 채운다). */
export function dailyStart(form) {
  const d = activeDate(form);
  return isFuture(d) || form.startTime ? startIso(d, clampTime(d, form.startTime || defaultTime(d))) : undefined;
}
export function dailyStartText(form) {
  const st = form && dailyStart(form);
  if (st) return tt(`${whenText(activeDate(form))} ${hm(st)} 시작`, `${whenText(activeDate(form))}, from ${hm(st)}`);
  const s = (Math.ceil(kstNow() / 10) * 10) % 1440;
  const at = `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
  return tt(`지금 시작 (${at})`, `starting now (${at})`);
}
const NO_SHOW_RE = /(공연|콘서트|경기|행사|팬미팅)\s*(은|는|을|를)?\s*(안|않|없|말고)|(공연|콘서트|경기)\s*없이|안\s*봐|안\s*보고|그냥\s*(놀러|나왔|왔|산책|한잔|술)|놀러\s*(왔|나왔)|no\s+(show|event|concert|game)|not\s+(at|from|going\s+to)\s+(a|the)?\s*(show|concert|game)|just\s+(hanging|visiting|out|here)/i;
const SHOW_RE = /(공연|콘서트|경기|팬미팅|결승)\s*(끝나고|끝난|보고|본\s*뒤|뒤에|후에)|after\s+the\s+(show|concert|game)/i;
/** 대화에서 공연 여부를 읽는다: 'daily' | 'event' | null(말 없음). */
export function showIntent(text) {
  const s = String(text || '');
  if (NO_SHOW_RE.test(s)) return 'daily';
  if (SHOW_RE.test(s)) return 'event';
  return null;
}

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
  if (req.party_ages) setAges(form, agesOf(req));   // 성인·청소년·어린이(#379). party_size 는 합계
  else if (req.party_size) setAges(form, { adult: Math.max(1, Math.min(8, req.party_size)), teen: 0, child: 0 });
  if (req.budget_per_person) form.budget_per_person = req.budget_per_person;
  // 내가 말한 귀가지 이름은 가까운 대표 지점 이름(공덕→홍대입구)으로 바꾸지 않는다(#649): 대표 지점 이름과 안 맞으면 내 좌표 그대로 쓴다
  const hn = (req.home && req.home.name) || req.home_name || '';
  const near = nearestHome(req.home);
  const h = near && (!hn || near.kw.some((k) => hn.includes(k)) || near.ko.includes(hn) || hn.includes(near.ko.replace(/\s*\(.*\)$/, ''))) ? near : null;
  form.customHome = null;
  if (h) form.home = h.id;
  else if (req.home && typeof req.home.lat === 'number') {
    form.home = 'custom';
    form.customHome = { lat: req.home.lat, lng: req.home.lng, name: req.home.name || req.home_name || null };
  } else form.home = '';
  form.prefs = [...new Set((req.prefs || []).map((p) => PREF_OLD[p] || p).filter((p) => PREFS.some(([ko]) => ko === p)))];
  if (req.gender === 'F' || req.gender === 'M') form.gender = req.gender;
  if (req.duration_min) form.duration_min = req.duration_min;
  // 문장에서 읽은 날짜(내일·토요일·12월 20일 → date 또는 start)는 오늘 이후 13일 안일 때만 따른다(#633)
  const d = req.date || (req.start ? dayKey(req.start) : null);
  if (d && activeDate({ date: d }) === d) {
    form.date = d;
    if (form.mode === 'daily' && isFuture(d) && req.start) form.startTime = hm(req.start);
  }
  return form;
}

export function homeName(form) {
  const h = HOMES.find((x) => x.id === form.home);
  if (h) return (getLang() === 'en' ? h.en : h.ko).replace(/\s*\(.*\)$/, '');
  if (form.home === 'custom' && form.customHome) return form.customHome.name || tt('문장 속 위치', 'from your sentence');
  return null;
}

/** 확인 카드에 쓰는 줄: [이름, 값]. 시간은 폼이나 읽은 요청에서. */
/** 공연 없이 놀 때 "어디서 시작하나" 문구(#649). 고른 출발지·요청 중심·실제 첫 코스의 첫 가게 동네 순으로 쓰고, 모르면 동네 이름을 지어내지 않는다. */
function startAreaText(form, req, packages) {
  const first = packages && packages[0] && (packages[0].stops || []).find((x) => x && x.role !== 'home');
  const spot = first && first.alley_name ? String(first.alley_name).replace(/\s*\d+번.*$/, '') : null;
  const name = (form.startPlace && form.startPlace.name) || (req && req.center && req.center.name) || spot;
  return name ? tt(`, ${name} 일대 명소에서 (동선마다 달라요)`, `, from landmarks around ${name} (varies by route)`) : tt(', 가까운 동네에서 (동선마다 달라요)', ', from a nearby area (varies by route)');
}

export function conditionRows(form, req, { events = [], packages = null } = {}) {
  const en = getLang() === 'en';
  const min = form.duration_min || (req && req.duration_min) || null;
  const prefs = (form.prefs || []).map((p) => prefLabel(PREF_OLD[p] || p));
  const ev = events.find((e) => e.id === form.event_id);
  const first = packages && packages[0] && packages[0].stops && packages[0].stops[0];
  const at = first && (first.arrive || first.depart) ? hm(first.arrive || first.depart) : null;
  const day = isNoShow(form) ? activeDate(form) : (ev && ev.end ? dayKey(ev.end) : null);
  const dayRow = day && isFuture(day) ? [[tt('날짜', 'Date'), whenText(day)]] : [];   // 오늘이 아니면 날짜를 맨 위에(#633)
  const head = isNoShow(form)
    ? [...dayRow, [tt('공연', 'Show'), tt('공연 없이', 'No show')],
      [tt('시작', 'Start'), `${at ? tt(`${at} 시작`, `from ${at}`) : dailyStartText(form)}${startAreaText(form, req, packages)}`]]
    : form.mode === 'event'
      ? [...dayRow, [tt('공연', 'Show'), ev ? tt(`${evTitle(ev)} 끝나고${ev.end ? ` (${hm(ev.end)})` : ''}`, `After ${evTitle(ev)}${ev.end ? ` (${hm(ev.end)})` : ''}`) : tt('공연 끝나고', 'After the show')]]
      : [];
  return [
    ...head,
    [tt('인원', 'Group'), partyLabel(agesOf(form))],
    [tt('1인 예산', 'Budget per person'), won(form.budget_per_person)],
    [tt('시간', 'Time'), min ? tt(`${Math.round(min / 6) / 10}시간`, `${Math.round(min / 6) / 10} h`) : tt('3시간 안팎', 'About 3 h')],
    [tt('귀가지', 'Heading home to'), homeName(form) || tt('정하지 않음', 'Not set')],
    [tt('취향', 'Likes'), prefs.length ? prefs.join(', ') : tt('특별히 없음', 'No preference')],
  ];
}

/** 전체 기능(분산 배정·골목 점수·행사)이 도는 지역. 밖이면 서버가 기본 모드로 짠다(#226). */
export const CORE_AREAS = ['jamsil', 'mapo', 'yeouido'];

/**
 * 공연 → 요청 지역(#308). 3개 지역 안이면 그 id, 밖이거나 'auto'면 {area:'auto', center: 공연장 좌표}.
 * 좌표도 지역도 없으면 null(부르는 쪽이 기본값을 쓴다).
 */
export function eventArea(ev) {
  if (!ev) return null;
  if (CORE_AREAS.includes(ev.area)) return { area: ev.area };
  if (typeof ev.lat === 'number' && typeof ev.lng === 'number') {
    // 이름을 같이 보내야 서버가 출발지를 '○○동 근처' 대신 공연장 이름으로 적는다(#343)
    const name = ev.venue_name || ev.place || null;
    return { area: 'auto', center: { lat: ev.lat, lng: ev.lng, ...(name ? { name } : {}) } };
  }
  return null;
}

/**
 * 예약한 패키지 → 후속 요청(컨시어지 등)의 지역(#343). 3개 지역 밖 패키지의 area 는 임시 id(g_…)라 서버가 받지 않으므로
 * area:'auto' + 패키지 center 로 보낸다. center 도 없으면 null(부르는 쪽 기본값).
 */
export function packageArea(pkg) {
  if (!pkg) return null;
  if (CORE_AREAS.includes(pkg.area)) return { area: pkg.area };
  const c = pkg.center;
  if (c && typeof c.lat === 'number' && typeof c.lng === 'number') return { area: 'auto', center: c };
  return null;
}

/** 폼 → POST /api/plan 요청. base는 문장·AI가 읽은 원래 요청(시간등). */
export function requestFromForm(form, events, base = {}) {
  const home = HOMES.find((h) => h.id === form.home);
  const ev = (events || []).find((x) => x.id === form.event_id);
  const sp = form.startPlace; // 공연 없이: 전국 어디서나 고른 출발지(#375)
  const at = form.mode === 'event' ? eventArea(ev)
    : form.mode === 'daily' && sp && typeof sp.lat === 'number' && typeof sp.lng === 'number' ? { area: 'auto', center: { lat: sp.lat, lng: sp.lng, ...(sp.name ? { name: sp.name } : {}) } } : null;
  return {
    // 문장에서 읽은 동네가 고른 공연 동네를 바꾸지 않게. 공연 없이(daily)도 이 앱의 동네(잠실)에서 시작한다("홍대 귀가"의 홍대는 귀가지)
    // 3개 지역 밖 공연은 area:'auto' + center(공연장 좌표)로 보낸다(#308, 서버 #309)
    area: at ? at.area : form.mode === 'daily' ? 'jamsil' : (base.area || 'jamsil'),
    ...(at && at.center ? { center: at.center } : {}),
    mode: form.mode,
    ...(form.mode === 'daily' && dailyStart(form) ? { date: activeDate(form) } : {}), // 코스 날짜(#633)
    event_id: form.mode === 'event' ? (form.event_id || base.event_id || null) : null,
    // 공연 없이(daily)는 시작 시각을 비워 엔진 규칙(21시 전 21:00, 뒤면 지금)을 그대로 쓴다
    start: form.mode === 'event' && ev ? ev.end : form.mode === 'daily' ? dailyStart(form) : (base.start && base.mode === form.mode ? base.start : tonightIso(20)),
    duration_min: form.duration_min || base.duration_min || 180,
    ...agesPayload(form),   // party_size(합계) + party_ages(#379)
    budget_per_person: form.budget_per_person,
    prefs: [...new Set([...(form.prefs || []).map((p) => PREF_OLD[p] || p).filter((p) => PREFS.some(([k]) => k === p)), ...((base.prefs || []).filter((p) => /km$/i.test(p)))])],
    ...(form.indoor ? { indoor: true } : {}), // 취향 설문 "걷기 조금만"(#368): 바깥 장소 빼고 가게 사이 도보 600m 이하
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
  const groups = [[tt('실제 공연', 'Real shows'), events.filter(real)], [tt('행사', 'Events'), events.filter((e) => !real(e))]].filter(([, xs]) => xs.length);
  const evOpts = `<option value="">${esc(t('start.noEvent'))}</option>` + groups.map(([g, xs]) => `<optgroup label="${esc(g)}">${xs.map((e) => `<option value="${esc(e.id)}" ${e.id === form.event_id ? 'selected' : ''}>${esc(label(e))}</option>`).join('')}</optgroup>`).join('');
  const customOpt = form.home === 'custom' && form.customHome ? `<option value="custom" selected>${esc(form.customHome.name || tt('문장에서 찾은 위치', 'From your sentence'))}</option>` : '';
  const dlg = openSheet({
    title: t('start.details'),
    body: `
      <fieldset class="field"><legend>${esc(t('start.mode'))}</legend>
        <div class="seg seg-4">${MODES.map((m) => `<label><input type="radio" name="c-mode" value="${m}" ${form.mode === m ? 'checked' : ''}><span>${esc(m === 'foreign' ? tt('외국인', 'Visitor') : modeLabel(m))}</span></label>`).join('')}</div></fieldset>
      <div class="field" data-role="c-event" ${form.mode === 'event' ? '' : 'hidden'}>
        <label for="c-ev">${esc(t('start.event'))}</label>
        <select id="c-ev" class="input">${evOpts}</select>
      </div>
      <div class="field">
        <span class="label" id="c-party-l">${esc(t('start.party'))}</span>
        ${partyRowsHTML(agesOf(form), 'c-party-l')}
      </div>
      <div class="field">
        <label for="c-budget">${esc(t('start.budget'))}</label>
        <div class="input-suffix"><input id="c-budget" class="input num" type="text" inputmode="numeric" autocomplete="off" value="${Number(form.budget_per_person).toLocaleString('en-US')}"><span>${en ? 'KRW' : '원'}</span></div>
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
        <div class="chip-wrap">${PREFS.map(([v, koL, enL]) => `<label class="chip chip-check"><input type="checkbox" name="c-prefs" value="${esc(v)}" ${(form.prefs || []).map((p) => PREF_OLD[p] || p).includes(v) ? 'checked' : ''}><span>${esc(en ? enL : koL)}</span></label>`).join('')}</div></fieldset>
      `,
    foot: `<button type="button" class="btn btn-primary" data-close>${esc(t('start.done'))}</button>`,
    onClose: () => { if (onClose) onClose(form); },
  });
  const ages = agesOf(form);
  bindParty(dlg, ages, () => setAges(form, ages));
  dlg.querySelectorAll('input[name="c-mode"]').forEach((r) => r.addEventListener('change', () => { form.mode = r.value; dlg.querySelector('[data-role="c-event"]').hidden = r.value !== 'event'; }));
  dlg.querySelector('#c-ev').addEventListener('change', (e) => { form.event_id = e.target.value || null; });
  const budget = dlg.querySelector('#c-budget');   // 화면에는 50,000처럼 쉼표를 넣고, 저장하는 값은 숫자 그대로
  const digits = () => Number(String(budget.value).replace(/\D/g, '')) || 0;
  budget.addEventListener('input', () => { const n = digits(); budget.value = n ? Math.min(n, 500000).toLocaleString('en-US') : ''; });
  budget.addEventListener('change', () => { form.budget_per_person = Math.max(5000, digits() || 50000); budget.value = form.budget_per_person.toLocaleString('en-US'); });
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
