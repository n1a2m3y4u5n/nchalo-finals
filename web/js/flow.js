// 코스 고르기(#/packages)는 탭이 아니라 흐름의 한 단계다. 이 파일은 그 단계를 드러내는 두 가지를 맡는다.
//  - stepSummary: 단계 화면 위 요청 요약 "12월 19일 · 2명 · 1인 3만 원 · 마곡 귀가"
//  - resumeRowHTML: 홈 맨 위 "고르던 코스 이어서 보기" 줄. 최근 6시간 안에 만든 코스가 세션에 남아 있을 때만(state.planAt).
import { tt, getLang } from './i18n.js';
import { getState, nearestHome } from './state.js';
import { esc, dateLabel } from './format.js';
import { agesOf, partyLabel } from './party.js';
import { fmtWon } from './taste.js';
import { ICON } from './ui.js';

export const RESUME_MS = 6 * 60 * 60 * 1000;
const AREA = { jamsil: ['잠실', 'Jamsil'] };

/** 집 동네 이름(괄호 설명 뺀 것). 없으면 ''. */
function homeName(req) {
  const h = nearestHome(req.home);
  const en = getLang() === 'en';
  return h ? (en ? h.en : h.ko).replace(/\s*\(.*\)$/, '') : (req.home_name || (req.home && req.home.name) || '');
}

/** "12월 19일 · 2명 · 1인 3만 원 · 마곡 귀가". 요청이 없으면 ''. */
export function stepSummary(req) {
  if (!req) return '';
  const h = homeName(req);
  return [
    req.start ? dateLabel(req.start).replace(/\s*\(.*\)$/, '') : null,
    req.party_size ? partyLabel(agesOf(req)) : null,
    req.budget_per_person ? tt(`1인 ${fmtWon(req.budget_per_person)}`, `${fmtWon(req.budget_per_person)} each`) : null,
    h ? tt(`${h} 귀가`, `home: ${h}`) : null,
  ].filter(Boolean).join(' · ');
}

/** 이어 볼 코스가 있으면 { from, to, n }, 없으면 null. */
export function resumeInfo(now = Date.now()) {
  const st = getState();
  const pk = st.packages || [];
  if (!pk.length || !st.planAt || now - st.planAt > RESUME_MS || now < st.planAt) return null;
  const req = st.request || {};
  const en = getLang() === 'en';
  const a = AREA[req.area];
  const s0 = (pk[0].stops || [])[0];
  const from = a ? a[en ? 1 : 0] : String((s0 && (s0.name_ko && !en ? s0.name_ko : s0.name)) || '').replace(/\s*\(.*\)\s*$/, '').trim();
  const to = homeName(req);
  return { from, to, n: Math.min(3, pk.length) };
}

export function resumeRowHTML() {
  const r = resumeInfo();
  if (!r) return '';
  const route = [r.from, r.to].filter(Boolean).join(' → ');
  const sub = tt(`${route ? `${route} ` : ''}${r.n}개 코스`, `${route ? `${route} · ` : ''}${r.n} route${r.n > 1 ? 's' : ''}`);
  return `<a class="resume-row" href="#/packages" data-role="resume"><span class="rr-t"><b>${esc(tt('고르던 코스 이어서 보기', 'Resume your route'))}</b><span class="rr-s">${esc(sub)}</span></span>${ICON.chevR}</a>`;
}
