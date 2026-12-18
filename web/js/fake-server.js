// 화면용 가짜 서버. contracts/api.md의 예약 API를 브라우저 안에서 흉내 낸다.
// `?mock=1`일 때와, 실제 서버에 예약 API가 아직 없을 때 쓴다. 기록은 이 기기의 localStorage에만 남는다.
// 응답 모양은 contracts/api.md 5절 Booking 객체를 그대로 따른다. 규격이 바뀌면 여기도 함께 고친다.
import { findPackage, getState } from './state.js';
import { hm } from './format.js';

const KEY = 'nchalo.fake.v1';
const CODE_CHARS = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'; // 0, O, 1, I 제외
const ID_CHARS = 'abcdefghijklmnopqrstuvwxyz0123456789';
const AUTO_DEPART_MS = 20000; // 결제 20초 뒤 출발 배정을 흉내 낸다(실서버에서는 주최사가 실행)

let mem = { bookings: [] };
function read() {
  try { const raw = localStorage.getItem(KEY); if (raw) mem = JSON.parse(raw); } catch (_) { /* 저장소가 막혀 있으면 메모리만 */ }
  return mem;
}
function write() { try { localStorage.setItem(KEY, JSON.stringify(mem)); } catch (_) { /* 무시 */ } }

const rand = (n, chars = ID_CHARS) => Array.from(crypto.getRandomValues(new Uint8Array(n)), (b) => chars[b % chars.length]).join('');
const iso = (d = new Date()) => `${new Date(d.getTime() + 9 * 3600e3).toISOString().slice(0, 19)}+09:00`;
const fail = (status, code, message) => { throw { status, code, message }; };
/** '송리단길' -> '송리단길로', '방이동' -> '방이동으로' */
function toward(word) {
  const last = String(word).charCodeAt(String(word).length - 1);
  const jong = last >= 0xac00 && last <= 0xd7a3 ? (last - 0xac00) % 28 : 0;
  return `${word}${jong === 0 || jong === 8 ? '로' : '으로'}`;
}

function touch(b) { b.updated_at = iso(); write(); return b; }
function find(id) { return read().bookings.find((b) => b.booking_id === id) || fail(404, 'not_found', '예약을 찾지 못했어요.'); }

function createBooking(body) {
  const pkg = findPackage(body && body.package_id);
  if (!pkg) fail(410, 'plan_expired', '패키지 계산 결과가 만료됐어요. 홈에서 다시 계산해 주세요.');
  const party = Number(body.party_size);
  const nickname = String(body.nickname || '').trim();
  if (!Number.isInteger(party) || party < 1 || party > 8 || !nickname || nickname.length > 12) fail(422, 'validation', '인원은 1~8명, 닉네임은 1~12자로 넣어 주세요.');
  const price = pkg.price || {};
  const stops = (pkg.stops || []).filter((s) => s.kind === 'alley')
    .map((s, i) => ({ index: i, shop_id: `sh_${String(s.ref || i).slice(-8)}`, name: s.name, alley_name: s.alley_name || null, eta: s.arrive, lat: s.lat, lng: s.lng }));
  const now = iso();
  const b = {
    booking_id: `b_${rand(10)}`, code: rand(6, CODE_CHARS), status: 'pending_payment', nickname, party_size: party,
    event_id: (getState().request && getState().request.event_id) || null,
    package: { package_id: pkg.id, title: pkg.title, stops, ride_home: pkg.ride_home || pkg.home_plan ? { ...(pkg.ride_home || {}), home_plan: pkg.home_plan || (pkg.ride_home && pkg.ride_home.home_plan) || null } : null },
    price: { list_total: (price.list_total || 0) * party, package_total: (price.package_total || 0) * party, saving: (price.saving || 0) * party, per_person: price.package_total || 0 },
    paid_at: null, qr: null, departure: null, checkins: [], created_at: now, updated_at: now,
  };
  read().bookings.unshift(b);
  write();
  return b;
}

function pay(id) {
  const b = find(id);
  if (b.status !== 'pending_payment') return b;
  const ticket = `t_${rand(16)}`;
  b.status = 'confirmed';
  b.paid_at = iso();
  b.qr = { ticket_id: ticket, url: `${location.origin}${location.pathname}${location.search}#/checkin/${ticket}.${rand(12)}` };
  return touch(b);
}

function mine() {
  const { bookings } = read();
  for (const b of bookings) {
    if (b.status === 'confirmed' && !b.departure && Date.now() - new Date(b.paid_at).getTime() > AUTO_DEPART_MS) {
      const at = iso(new Date(Date.now() + 10 * 60000));
      const first = (b.package.stops[0] && (b.package.stops[0].alley_name || b.package.stops[0].name)) || '첫 거점';
      b.departure = { section_id: 'B', depart_at: at, gate: 'B구역 출구', first_stop: first, message: `${hm(at)}에 B구역 출구로 나와 ${toward(first)} 가세요` };
      touch(b);
    }
  }
  return { bookings, server_time: iso() };
}

function lookup(code) {
  const c = String(code || '').trim().toUpperCase();
  return read().bookings.find((b) => b.code === c) || fail(404, 'not_found', '그 번호의 예약이 없어요. 번호를 다시 확인해 주세요.');
}

function cancel(id) {
  const b = find(id);
  if (b.status !== 'confirmed' || b.checkins.length) fail(409, 'validation', '체크인 전의 확정된 예약만 취소할 수 있어요.');
  b.status = 'cancelled';
  return touch(b);
}

// ------------------------------------------------------------------ 거점 (가짜 서버의 PIN은 모두 000000)
const FAKE_PIN = '000000';
function shopRows() {
  const out = new Map();
  for (const b of read().bookings) for (const s of b.package.stops) if (!out.has(s.shop_id)) out.set(s.shop_id, { shop_id: s.shop_id, name: s.name, alley_name: s.alley_name, closed_at: (mem.closed || {})[s.shop_id] || null });
  return [...out.values()];
}
function myShop() {
  const shop = shopRows().find((s) => s.shop_id === read().shop);
  return shop || fail(403, 'forbidden', '거점 로그인이 필요합니다.');
}
function shopLogin(body) {
  const shop = shopRows().find((s) => s.shop_id === body.shop_id);
  if (!shop || body.pin !== FAKE_PIN) fail(403, 'forbidden', '가게 또는 인증번호가 맞지 않습니다. (목 데이터의 인증번호는 000000)');
  mem.shop = shop.shop_id;
  write();
  return { shop_id: shop.shop_id, name: shop.name };
}
function shopToday() {
  const shop = myShop();
  const items = [];
  for (const b of mem.bookings) {
    const s = b.package.stops.find((x) => x.shop_id === shop.shop_id);
    if (!s || !['confirmed', 'in_progress', 'completed'].includes(b.status)) continue;
    const c = b.checkins.find((x) => x.stop_index === s.index);
    items.push({ booking_id: b.booking_id, code: b.code, nickname: b.nickname, party_size: b.party_size, stop_index: s.index, eta: s.eta, checked_in_at: c ? c.at : null });
  }
  return { shop, items, counts: { expected: items.length, checked_in: items.filter((i) => i.checked_in_at).length } };
}
function checkin(body) {
  const shop = myShop();
  if (shop.closed_at) fail(409, 'closed', '오늘 마감한 거점입니다.');
  const ticket = body.qr ? (String(body.qr).split('#/checkin/').pop().split('.')[0]) : null;
  const b = mem.bookings.find((x) => (ticket ? x.qr && x.qr.ticket_id === ticket : x.code === String(body.code || '').toUpperCase()));
  if (!b) fail(ticket ? 400 : 404, ticket ? 'invalid_qr' : 'not_found', ticket ? 'QR이 올바르지 않습니다.' : '예약을 찾을 수 없습니다.');
  const stop = b.package.stops.find((s) => s.shop_id === shop.shop_id);
  if (!stop) fail(409, 'wrong_shop', '이 거점이 들어 있지 않은 예약입니다.');
  const prev = b.checkins.find((c) => c.stop_index === stop.index);
  if (prev) throw { status: 409, code: 'already_checked_in', message: '이미 체크인한 예약입니다.', at: prev.at };
  if (!['confirmed', 'in_progress'].includes(b.status)) fail(409, b.status, '체크인할 수 없는 예약입니다.');
  b.checkins.push({ stop_index: stop.index, shop_id: shop.shop_id, at: iso(), discount_won: 0 });
  b.status = b.checkins.length >= b.package.stops.length ? 'completed' : 'in_progress';
  touch(b);
  return { ok: true, booking: b, stop_index: stop.index, discount_won: 0 };
}
function shopClose() {
  const shop = myShop();
  mem.closed = { ...(mem.closed || {}), [shop.shop_id]: shop.closed_at || iso() };
  write();
  return { closed_at: mem.closed[shop.shop_id] };
}

/** 맡은 경로면 응답을 돌려주고(실패는 {status, code, message}를 던짐), 아니면 undefined. */
export async function fakeServer(method, fullPath, body) {
  const url = new URL(fullPath, location.origin);
  const p = url.pathname;
  let m;
  if (method === 'POST' && p === '/api/session') return { session_id: 's_local', nickname: (body && body.nickname) || null, created_at: iso() };
  if (method === 'POST' && p === '/api/bookings') return createBooking(body || {});
  if (method === 'GET' && p === '/api/bookings/me') return mine();
  if (method === 'GET' && p === '/api/bookings/lookup') return lookup(url.searchParams.get('code'));
  if (method === 'POST' && (m = p.match(/^\/api\/bookings\/([^/]+)\/pay$/))) return pay(m[1]);
  if (method === 'POST' && (m = p.match(/^\/api\/bookings\/([^/]+)\/cancel$/))) return cancel(m[1]);
  if (method === 'GET' && p === '/api/demo/whoami') return { shop_demo: false, org_demo: false, org: false, shop: !!shopRows().find((s) => s.shop_id === read().shop) };
  if (method === 'GET' && p === '/api/shops') return { shops: shopRows() };
  if (method === 'POST' && p === '/api/shop/login') return shopLogin(body || {});
  if (method === 'GET' && p === '/api/shop/today') return shopToday();
  if (method === 'POST' && p === '/api/checkins') return checkin(body || {});
  if (method === 'POST' && p === '/api/shop/close') return shopClose();
  return undefined;
}
