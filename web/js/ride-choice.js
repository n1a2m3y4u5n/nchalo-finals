// 가는 길에 지쿠 킥보드를 타겠다고 고른 구간(#710). 이 기기에만 남긴다(localStorage nchalo.ride.v1 = {booking_id: [구간 번호]}).
// 구간 번호 k 는 my-night legMin(b, k) 와 같다(0 = 출발지→1차, k = k차→k+1차).
// 고르면 그 구간 분을 킥보드 분으로 바꿔 타임라인이 줄고, 그만큼 앞 가게에 더 머문다(가게 도착 시각은 예약 그대로).
// 요금은 예상: 지쿠 공식 누리집에 요금표가 없어 2023-06 보도의 분당 요금제(1분 180원)로 어림하고, 화면에 출처를 적는다.
const KEY = 'nchalo.ride.v1';
export const WALK_M_PER_MIN = 70;    // 걷기 어림(legMin 과 같음)
export const SCOOTER_M_PER_MIN = 250; // 킥보드 약 15km/h
export const FARE_PER_MIN = 180;     // 원/분. 출처: 이투데이 2023-06 "지바이크 분당 요금제 1분 180원"(지쿠 앱 요금과 다를 수 있음)

/** 걷는 분 → 킥보드 분(타고 내리는 2분 포함). */
export const rideMin = (walk) => Math.max(2, Math.round((walk * WALK_M_PER_MIN) / SCOOTER_M_PER_MIN) + 2);
/** 킥보드 예상 요금(원): 사람마다 한 대. */
export const rideFare = (ride, party = 1) => Math.round((ride * FARE_PER_MIN * Math.max(1, party || 1)) / 100) * 100;

function all() {
  try { return JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (_) { return {}; }
}
export function rideLegs(id) { const v = all()[id]; return Array.isArray(v) ? v : []; }
export const isRide = (id, k) => rideLegs(id).includes(k);
/** 구간 k 를 타기/걷기로 바꾼다. 돌려줌: 이제 타는지. */
export function toggleRide(id, k) {
  const a = all();
  const cur = new Set(Array.isArray(a[id]) ? a[id] : []);
  if (cur.has(k)) cur.delete(k); else cur.add(k);
  a[id] = [...cur];
  try { localStorage.setItem(KEY, JSON.stringify(a)); } catch (_) { /* 저장이 막혀도 화면은 이어 간다 */ }
  return cur.has(k);
}

/** 예약 전에 고른 구간을 만든 예약으로 옮긴다(#715). */
export function moveRides(from, to) {
  const a = all();
  if (!Array.isArray(a[from])) return;
  a[to] = a[from];
  delete a[from];
  try { localStorage.setItem(KEY, JSON.stringify(a)); } catch (_) { /* 무시 */ }
}
