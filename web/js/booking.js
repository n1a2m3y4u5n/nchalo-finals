// 예약 API 클라이언트 (contracts/api.md 1절). 실제 서버에 예약 경로가 없으면 fake-server.js로 대신한다.
import { api, MOCK, hasEndpoint } from './api.js';
import { tt } from './i18n.js';
import { esc } from './format.js';

let localMode = null;
/** true면 예약이 이 기기에만 저장된다(목 모드이거나, 서버에 예약 API가 아직 없음). */
export async function isLocal() {
  if (localMode === null) localMode = MOCK || !(await hasEndpoint('/api/bookings', true));
  return localMode;
}

async function raw(method, path, body, headers) {
  if (!MOCK && await isLocal()) return api.fake(method, path, body);
  return method === 'GET' ? api.get(path) : api.post(path, body || {}, headers);
}

let sessionPromise = null;
/** 서버가 익명 세션 쿠키를 준다. 예약 API는 이 쿠키가 있어야 하므로 모든 호출이 먼저 이것을 기다린다. */
export function ensureSession() {
  if (!sessionPromise) sessionPromise = raw('POST', '/api/session', {}).catch(() => { sessionPromise = null; return null; });
  return sessionPromise;
}

async function call(method, path, body, headers) {
  await ensureSession();
  for (let i = 0; ; i += 1) {
    try {
      return await raw(method, path, body, headers);
    } catch (err) {
      if (err.code !== 'no_session') throw err;
      // 쿠키가 지워졌거나, 배포 중이라 세션 받기가 잠깐 실패함: 조금 기다렸다 다시 받아 3번까지 해 본다
      if (i >= 3) { err.message = tt('잠깐 연결이 끊겼어요. 다시 시도를 눌러 주세요.', 'Connection dropped for a moment. Please try again.'); throw err; }
      sessionPromise = null;
      await new Promise((r) => setTimeout(r, 1000 * (i + 1)));
      await ensureSession();
    }
  }
}

/** 예약 버튼을 누를 때 만든 키 하나를 재시도에도 그대로 쓴다. 같은 키·같은 내용이면 서버가 새로 만들지 않는다(contracts/api.md, #128). */
export const newIdempotencyKey = () => (globalThis.crypto && crypto.randomUUID ? crypto.randomUUID() : `k${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`);
export const createBooking = (body, key) => call('POST', '/api/bookings', body, key ? { 'Idempotency-Key': key } : undefined);
export const payBooking = (id) => call('POST', `/api/bookings/${encodeURIComponent(id)}/pay`, { method: 'virtual' });
export const myBookings = () => call('GET', '/api/bookings/me');
export const planSeats = (planId, party) => call('GET', `/api/plans/${encodeURIComponent(planId)}/seats?party_size=${encodeURIComponent(party)}`);
export const lookupBooking = (code) => call('GET', `/api/bookings/lookup?code=${encodeURIComponent(code)}`);
export const cancelBooking = (id) => call('POST', `/api/bookings/${encodeURIComponent(id)}/cancel`);
// 예약 뒤 시간 변경 요청 (#670): 손님 → 가게 사장님. 예약 자체는 바뀌지 않는다.
export const askChange = (id, body) => call('POST', `/api/bookings/${encodeURIComponent(id)}/change-requests`, body);
export const myChangeRequests = (id) => call('GET', `/api/bookings/${encodeURIComponent(id)}/change-requests`);
export const shopChangeRequests = () => call('GET', '/api/shop/change-requests');
export const answerChange = (rid, accept) => call('POST', `/api/shop/change-requests/${encodeURIComponent(rid)}`, { accept: !!accept });

// 취향 모델 (contracts/api.md 1절, #127). 모두 일행(세션) 단위다.
export const noneOfThese = (planId) => call('POST', `/api/plans/${encodeURIComponent(planId)}/none`, {});
export const preferenceExplain = (planId, lang) => call('GET', `/api/preference/explain?plan_id=${encodeURIComponent(planId)}${lang === 'en' ? '&lang=en' : ''}`);
export const postReview = (bookingId, stopIndex, liked) => call('POST', '/api/reviews', { booking_id: bookingId, stop_index: stopIndex, liked: !!liked });

// 거점 (contracts/api.md 2절). 거점 쿠키(nc_shop)는 로그인이 준다.
export const listShops = (eventId) => call('GET', eventId ? `/api/shops?event_id=${encodeURIComponent(eventId)}` : '/api/shops');
export const shopLogin = (shop_id, pin) => call('POST', '/api/shop/login', { shop_id, pin });
export const shopToday = () => call('GET', '/api/shop/today');
export const shopClose = () => call('POST', '/api/shop/close');
/** input: QR 주소(또는 <ticket>.<sig>)나 6자리 예약 번호. */
export const checkin = (input) => call('POST', '/api/checkins', /^[A-Z0-9]{6}$/i.test(input.trim()) ? { code: input.trim().toUpperCase() } : { qr: input.trim() });

// 주최사 (contracts/api.md 3절). 주최사 쿠키(nc_org)는 로그인이 준다.
export const orgLogin = (code) => call('POST', '/api/organizer/login', { code });
export const orgLive = (eventId) => call('GET', `/api/organizer/live?event_id=${encodeURIComponent(eventId)}`);
export const orgDepartures = (eventId, sections = 6) => call('POST', '/api/organizer/departures', { event_id: eventId, sections });
export const demoReset = (endInMin = 20) => call('POST', '/api/organizer/demo/reset', { end_in_min: endInMin });
export const demoAdvance = (to) => call('POST', '/api/organizer/demo/advance', { to });
/** 취향 시연: 시연 일행 3팀을 만들고(seed), 이 브라우저를 그중 하나로 바꾼다(party: dessert | pub | new). 주최사 로그인 필요. */
export const prefSeed = () => call('POST', '/api/demo/preference-seed', {});
export const prefParty = (party) => call('POST', '/api/demo/preference-party', { party });

// 데모로 둘러보기: 코드 없이 시연 거점·콘솔을 여는 2시간짜리 세션. 실제 상태를 바꾸는 동작은 서버가 막는다.
export const demoShops = () => call('GET', '/api/demo/shops');
export const demoShopLogin = (shopId) => call('POST', '/api/demo/shop', shopId ? { shop_id: shopId } : {});
export const demoOrgLogin = () => call('POST', '/api/demo/org', {});
export const demoWhoami = () => call('GET', '/api/demo/whoami');
export const demoExit = (kind) => call('POST', '/api/demo/exit', { kind });

/** 화면에 보여 줄 상태 이름과 색. */
export function statusOf(b) {
  switch (b.status) {
    case 'pending_payment': return { label: tt('결제 대기', 'Awaiting payment'), tone: 'warn' };
    case 'confirmed': return b.departure ? { label: tt('출발 배정됨', 'Departure set'), tone: 'good' } : { label: tt('배정 대기', 'Waiting for a slot'), tone: '' };
    case 'in_progress': return { label: tt('진행 중', 'In progress'), tone: 'good' };
    case 'completed': return { label: tt('완료', 'Done'), tone: '' };
    case 'cancelled': return { label: tt('취소됨', 'Cancelled'), tone: '' };
    default: return { label: b.status, tone: '' };
  }
}

/** 서버 예약 기능이 없을 때 보여 주는 안내. 목 모드에서는 상단 표시가 이미 있어 생략한다. */
export async function localNoteHTML() {
  if (MOCK || !(await isLocal())) return '';
  return `<div class="notice"><p>${esc(tt('서버 예약 기능을 준비하고 있어요. 지금은 예약이 이 기기에만 저장돼요.', 'Server bookings are not ready yet. For now a booking is kept on this device only.'))}</p></div>`;
}
