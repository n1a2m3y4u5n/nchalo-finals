import { getLang } from './i18n.js';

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

export function mins(n) {
  if (!isNum(n)) return '—';
  return getLang() === 'en' ? `${Math.round(n)} min` : `${Math.round(n)}분`;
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
