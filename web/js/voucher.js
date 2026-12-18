// 금액권(#698): 식당·술집·카페·디저트 정거장은 정해진 메뉴 대신 금액권 한 장. 액면 안에서 메뉴는 가게에서 자유롭게.
// 고른 액면은 state.vouchers[패키지 id][정거장 번호]. 계산은 서버 engine/voucher.apply_faces 와 같은 규칙
// (할인율·가게 몫은 그대로, 액면만 바꾸고 합계는 바뀐 만큼만 옮긴다). 예약할 때 같은 값을 vouchers 로 보낸다.
import { getLang, tt } from './i18n.js';
import { esc, won } from './format.js';
import { getState, setState } from './state.js';

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);

/** "금액권 1.5만 원" / "금액권 8,000원". */
export function faceLabel(face) {
  if (getLang() === 'en') return `Voucher ${won(face)}`;
  if (face >= 10000) return `금액권 ${String(+(face / 10000).toFixed(1)).replace(/\.0$/, '')}만 원`;
  return `금액권 ${won(face)}`;
}

export const LINE = () => tt('금액권 · 메뉴는 가게에서 자유롭게 골라요', 'Voucher · pick any menu at the shop');

/** 손님이 내는 값(서버 voucher.pay_of): 액면 × (1 − 할인율), 100원 단위. */
export const payOf = (face, rate) => Math.round((face * (1 - (Number(rate) || 0))) / 100) * 100;

function splitOf(face, rate, shopRate) {
  const pk = payOf(face, rate);
  const shop = Math.min(face - pk, Math.round((face * (Number(shopRate) || 0)) / 100) * 100);
  return { shop, partner: face - pk - shop };
}

/** 이 패키지에서 고른 액면들 {정거장 번호: 액면}. */
export const facesOf = (pkg) => (pkg && (getState().vouchers || {})[pkg.id]) || {};

export function setFace(pkg, order, face) {
  const all = { ...(getState().vouchers || {}) };
  all[pkg.id] = { ...(all[pkg.id] || {}), [order]: face };
  setState({ vouchers: all });
}

/** 고른 액면을 반영한 사본(서버 apply_faces 와 같은 계산). 선택지에 없는 값은 무시. */
export function withFaces(pkg, faces = facesOf(pkg)) {
  if (!pkg || !faces || !Object.keys(faces).length) return pkg;
  let dl = 0;
  let dp = 0;
  const rows = new Map();
  const stops = (pkg.stops || []).map((s) => {
    const it = s && s.item;
    const vc = it && it.voucher;
    const face = vc ? Number(faces[s.order]) : NaN;
    if (!vc || !isNum(face) || !(vc.options || []).includes(face) || face === it.list) return s;
    const pk = payOf(face, it.discount_rate);
    const ni = { ...it, list: face, package: pk, split: splitOf(face, it.discount_rate, it.shop_rate), name: faceLabel(face), voucher: { ...vc, face } };
    dl += face - (Number(it.list) || 0);
    dp += pk - (Number(it.package) || 0);
    rows.set(s.order, { name: `${s.name} · ${ni.name}`, list: face, package: pk, split: ni.split, voucher: ni.voucher });
    return { ...s, item: ni, list_price: face };
  });
  if (!dl && !dp) return pkg;
  const pr = { ...(pkg.price || {}) };
  if (Array.isArray(pr.breakdown)) pr.breakdown = pr.breakdown.map((b) => (b && b.voucher && rows.has(b.order) ? { ...b, ...rows.get(b.order) } : b));
  if (isNum(pr.list_total)) pr.list_total += dl;
  if (isNum(pr.package_total)) pr.package_total += dp;
  if (isNum(pr.list_total) && isNum(pr.package_total)) {
    pr.saving = pr.list_total - pr.package_total;
    pr.saving_rate = pr.list_total > 0 ? Math.round((pr.saving / pr.list_total) * 1000) / 1000 : 0;
  }
  return { ...pkg, stops, price: pr };
}

/** 예약 요청에 붙일 값: {vouchers: {"2": 20000}} 또는 {}. */
export function vouchersForBooking(pkg) {
  const f = facesOf(pkg);
  return Object.keys(f).length ? { vouchers: Object.fromEntries(Object.entries(f).map(([k, v]) => [String(k), Number(v)])) } : {};
}

/** 상세 정거장의 금액권 고르기: 기본 select(글자처럼 보이게, 15px 이상). */
export function faceSelectHTML(s) {
  const vc = s.item && s.item.voucher;
  if (!vc || !(vc.options || []).length) return '';
  const cur = Number(s.item.list) || vc.face;
  const opts = vc.options.map((v) => `<option value="${v}"${v === cur ? ' selected' : ''}>${esc(faceLabel(v))}</option>`).join('');
  return `<select class="vc-pick" data-voucher="${esc(String(s.order))}" aria-label="${esc(tt(`${s.name} 금액권 액면`, `${s.name} voucher amount`))}">${opts}</select>`;
}
