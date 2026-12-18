import { getLang, tt } from './i18n.js';

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
/** Escape any API-provided text before it goes into innerHTML. */
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);

const isNum = (n) => typeof n === 'number' && Number.isFinite(n);

export function num(n, digits = 0) {
  if (!isNum(n)) return '—';
  return n.toLocaleString('ko-KR', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** 41700 -> "41,700원" (ko) / "₩41,700" (en). Negative uses a real minus sign. */
export function won(n, { sign = false } = {}) {
  if (!isNum(n)) return '—';
  const abs = Math.abs(Math.round(n)).toLocaleString('ko-KR');
  const pre = n < 0 ? '−' : (sign && n > 0 ? '+' : '');
  return getLang() === 'en' ? `${pre}₩${abs}` : `${pre}${abs}원`;
}

/** 동승 성사 가능성(모의 구매자 기준, #170). p_match가 없으면 ''. 5% 미만은 '5% 미만'. */
export function matchChance(r) {
  if (!r || !isNum(r.p_match)) return '';
  const n = Math.round(r.p_match * 100);
  return n < 5 ? tt('동승 성사 가능성 5% 미만 (모의)', 'Shared-ride chance under 5% (simulated)') : tt(`동승 성사 가능성 약 ${n}% (모의)`, `Shared-ride chance about ${n}% (simulated)`);
}

export function pct(r, digits = 0) {
  if (!isNum(r)) return '—';
  return `${(r * 100).toFixed(digits)}%`;
}

export function signedPct(r, digits = 0) {
  if (!isNum(r)) return '—';
  const v = (r * 100).toFixed(digits);
  return `${r > 0 ? '+' : r < 0 ? '−' : ''}${v.replace('-', '')}%`;
}

function parts(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const f = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Seoul', hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric',
    hour: '2-digit', minute: '2-digit', weekday: 'short',
  });
  const o = {};
  for (const p of f.formatToParts(d)) o[p.type] = p.value;
  return o;
}

/** "21:45" in Seoul time. */
export function hm(iso) {
  const p = iso && parts(iso);
  if (!p) return '—';
  return `${p.hour === '24' ? '00' : p.hour}:${p.minute}`;
}

const WD_KO = { Sun: '일', Mon: '월', Tue: '화', Wed: '수', Thu: '목', Fri: '금', Sat: '토' };
const MON_EN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
/** "12월 12일 (토)" / "Sat, Dec 12". */
export function dateLabel(iso) {
  const p = iso && parts(iso);
  if (!p) return '—';
  if (getLang() === 'en') return `${p.weekday}, ${MON_EN[Number(p.month) - 1]} ${p.day}`;
  return `${p.month}월 ${p.day}일 (${WD_KO[p.weekday] ?? p.weekday})`;
}

export function km(n) {
  if (!isNum(n)) return '—';
  return `${n < 10 ? n.toFixed(1) : Math.round(n)}km`;
}

/** 분 -> 길이 표기. 59 -> "59분", 64 -> "1시간 4분", 120 -> "2시간" (en: "1 h 4 min"). 시각이 아니라 길이에만 쓴다. */
export function fmtDur(min) {
  const t = Math.round(Number(min));
  if (!Number.isFinite(t)) return '—';
  const en = getLang() === 'en';
  const sign = t < 0 ? '-' : '';
  const a = Math.abs(t);
  const h = Math.floor(a / 60);
  const m = a % 60;
  if (!h) return en ? `${sign}${m} min` : `${sign}${m}분`;
  if (en) return `${sign}${h} h${m ? ` ${m} min` : ''}`;
  return `${sign}${h}시간${m ? ` ${m}분` : ''}`;
}

export function mins(n) {
  if (!isNum(n)) return '—';
  return fmtDur(n);
}

export function people(n) {
  if (!isNum(n)) return '—';
  return getLang() === 'en' ? `${n.toLocaleString('en-US')} ${n === 1 ? 'person' : 'people'}` : `${n.toLocaleString('ko-KR')}명`;
}

/** Current time as ISO 8601 in Seoul time with +09:00 (SPEC §4). */
export function nowKstIso() {
  const p = parts(new Date().toISOString());
  const pad = (v) => String(v).padStart(2, '0');
  const sec = pad(new Date().getUTCSeconds());
  return `${p.year}-${pad(p.month)}-${pad(p.day)}T${p.hour === '24' ? '00' : p.hour}:${p.minute}:${sec}+09:00`;
}

/** Minutes between two ISO times. */
export function diffMin(a, b) {
  const x = new Date(a).getTime();
  const y = new Date(b).getTime();
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
  return Math.round((y - x) / 60000);
}

/** Price as HTML with the unit set smaller: 41,700<span class="u">원</span> (ko) / ₩41,700 (en). */
export function wonHTML(n, { sign = false } = {}) {
  if (!isNum(n)) return '<span class="dash" aria-label="값 없음">—</span>';
  const abs = Math.abs(Math.round(n)).toLocaleString('ko-KR');
  const pre = n < 0 ? '−' : (sign && n > 0 ? '+' : '');
  return getLang() === 'en' ? `${pre}<span class="u">₩</span>${abs}` : `${pre}${abs}<span class="u">원</span>`;
}

/** 할인율(정수 %, 소수 버림). 정가보다 싸지 않으면 0. */
export function discountPct(list, pay) {
  if (!isNum(list) || !isNum(pay) || !(list > pay)) return 0;
  return Math.floor(((Math.round(list) - Math.round(pay)) * 100) / Math.round(list));
}

/**
 * 할인이 한눈에 보이는 가격 표시: "31,650원"(취소선, 회색) → "27,150원"(가장 크고 굵게) → "14% 할인 · 4,500원 아껴요"(할인율은 파랑).
 * 정가가 없거나 결제가 이하이면 결제가만 그린다. 값은 서버가 준 정가·결제가에서 셈하고 만들어 내지 않는다.
 * opts: list(정가), pay(결제가), per('1인 기준' 같은 기준 문구), big(큰 글씨), off(할인액 문구 보이기, 기본 true), cls(바깥 span 클래스),
 *   save(코스·패키지 합계용: 서비스 이용료가 들어 있는 결제가라 정가 − 결제가는 가게 할인이 아니라 순절약액이므로 "N원 아껴요"로 쓴다. 가게 하나의 값은 "N원 할인").
 * 퍼센트는 정가·결제가 실제 금액에서만 셈하고 소수는 버린다(discountPct). 어느 화면이든 같은 값이다.
 */
export function priceHTML({ list, pay, per = '', big = false, off = true, save = false, cls = '', arrow = false } = {}) {
  if (!isNum(pay)) return '<span class="dash" aria-label="값 없음">—</span>';
  const has = isNum(list) && list > pay;
  const diff = has ? Math.round(list) - Math.round(pay) : 0;
  const rate = has ? discountPct(list, pay) : 0;
  const en = getLang() === 'en';
  const perHTML = per ? `<span class="pv-per">${esc(per)}</span>` : '';
  const klass = `pv num${big ? ' pv-big' : ''}${arrow ? ' pv-arrow' : ''}${cls ? ` ${cls}` : ''}`;
  if (!has) return `<span class="${klass}"><b class="pv-pay">${esc(won(pay))}</b>${perHTML}</span>`;
  const offTxt = save ? (en ? `Save ${won(diff)}` : `${won(diff)} 아껴요`) : (en ? `${won(diff)} off` : `${won(diff)} 할인`);
  const rateTxt = rate >= 1 ? (en ? `${rate}% off` : `${rate}% 할인`) : '';
  const sr = en
    ? `list price ${won(list)}, now ${won(pay)}, ${rateTxt ? `${rateTxt}, ` : ''}${offTxt}`
    : `정가 ${won(list)}, 할인 가격 ${won(pay)}, ${rateTxt ? `${rateTxt}, ` : ''}${offTxt}`;
  // arrow: 가게마다 한 줄(확인 25 C): "6,500원 → 5,200원 20% 할인"
  if (arrow) {
    return `<span class="${klass}"><span class="sr-only">${esc(sr)}</span><span class="pv-was" aria-hidden="true">${esc(won(list))}</span><span class="pv-to" aria-hidden="true">→</span>`
      + `<b class="pv-pay">${esc(won(pay))}</b>${perHTML}${rate >= 1 ? `<b class="pv-rate" aria-hidden="true">${esc(rateTxt)}</b>` : ''}</span>`;
  }
  const dealParts = [
    rate >= 1 ? `<b class="pv-rate" aria-hidden="true">${esc(off ? rateTxt : `${rate}%`)}</b>` : '',
    off ? `<span class="pv-off" aria-hidden="true">${esc(offTxt)}</span>` : '',
  ].filter(Boolean);
  const dealHTML = dealParts.length
    ? `<span class="pv-deal${big && off ? ' pv-deal-line' : ''}">${dealParts.join('<span class="pv-dot" aria-hidden="true">·</span>')}</span>`
    : '';
  return `<span class="${klass}"><span class="sr-only">${esc(sr)}</span>`
    + `<s class="pv-list" aria-hidden="true">${esc(won(list))}</s>`
    + `<b class="pv-pay">${esc(won(pay))}</b>${perHTML}`
    + `${dealHTML}</span>`;
}

/** "21:10–00:19" in Seoul time. */
export function hmRange(a, b) {
  return `${hm(a)}–${hm(b)}`;
}

/** Seoul calendar date key (YYYY-MM-DD) of an ISO time. */
export function dayKey(iso) {
  const p = iso && parts(iso);
  if (!p) return '';
  return `${p.year}-${String(p.month).padStart(2, '0')}-${String(p.day).padStart(2, '0')}`;
}

/** 받침 없는 숫자 읽기(0 영, 1 일 …)에서 '로'를 쓰는 자리: 1·2·4·5·7·8·9. */
const DIGIT_RO = new Set('1245789');
/** 단어 뒤 조사 "으로/로". 받침이 없거나 ㄹ 받침이면 "로". 끝의 괄호 덧말은 건너뛴다. */
export function euro(word) {
  const w = String(word ?? '').replace(/\s*\([^)]*\)\s*$/, '').trim();
  const ch = w.slice(-1);
  if (!ch) return '로';
  const c = ch.charCodeAt(0);
  if (c >= 0xac00 && c <= 0xd7a3) {
    const jong = (c - 0xac00) % 28;
    return jong === 0 || jong === 8 ? '로' : '으로';
  }
  if (/[0-9]/.test(ch)) return DIGIT_RO.has(ch) ? '로' : '으로';
  return '로';
}
/** 서버 문장 속 "X(으)로"를 받침에 맞춰 고친다. 화면 표시 전용. */
export const fixJosa = (text) => String(text ?? '').replace(/(\S+?)\(으\)로/g, (_, w) => `${w}${euro(w)}`);

/** 따릉이 구간의 빌리는 곳 한 줄: "○○ 대여소 · 지금 자전거 7대". 대수는 서버가 알 때만(as_of 가 15분 안일 때) 붙인다. */
export function bikeDockText(leg) {
  if (!leg || leg.mode !== 'bike' || !leg.bike_from) return '';
  const fresh = isNum(leg.bike_from_avail) && leg.as_of && Date.now() - new Date(leg.as_of).getTime() <= 15 * 60000;
  const base = tt(`${leg.bike_from} 대여소`, `${leg.bike_from} dock`);
  return fresh ? `${base}${tt(` · 지금 자전거 ${leg.bike_from_avail}대`, ` · ${leg.bike_from_avail} bikes now`)}` : base;
}
