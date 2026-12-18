// 한 예약이 화면마다 같은 말을 하게 하는 공용 값: 차수, 출발지 이름, 출발·귀가 시각, 소요 시간, 결제 전 탑승권용 예약 모양.
// 탑승권(결제 전)·결제 완료·내 예약·지난 예약이 모두 이 파일의 값을 쓴다. 화면 파일에서 따로 셈하지 않는다.
import { tt } from './i18n.js';
import { diffMin, fmtDur } from './format.js';
import { ACT_KO, actLabel } from './activity-kinds.js';

/**
 * 차수: 공연장(출발지)은 차수가 아니고, 가게를 1차부터 센다. i는 가게 순번(0부터).
 * 예) 공연 끝 → 올림픽공원 공연장(차수 없음) → 비스트로 1차 → 플러디 2차 → 귀가.
 */
export const ordinal = (i) => tt(`${i + 1}차`, `Stop ${i + 1}`);

const NAME_KEY = 'nchalo.start-name.v1';
const AREA = { jamsil: ['잠실', 'Jamsil'], mapo: ['마포', 'Mapo'], yeouido: ['여의도', 'Yeouido'] };
const readNames = () => { try { return JSON.parse(localStorage.getItem(NAME_KEY)) || {}; } catch (_) { return {}; } };

/** 홈(start.js)이 공연마다 한 번 정한 출발지 큰 글씨를 기억해 두면, 탑승권마다 그 이름을 그대로 쓴다. */
export function rememberStartName(eventId, name) {
  if (!eventId || !name) return;
  const all = readNames();
  if (all[eventId] === name) return;
  all[eventId] = name;
  try { localStorage.setItem(NAME_KEY, JSON.stringify(all)); } catch (_) { /* 무시 */ }
}

/** "대학로스타릿홀 5층", "서면역 부산1호선" 같은 이름을 줄인다(괄호·층·노선 꼬리 떼기). start.js와 같은 규칙. */
export function shortPlace(name) {
  const s = String(name || '').replace(/\([^)]*\)/g, ' ').replace(/\s+(?:지하\s*)?\d+층.*$/, '').replace(/\s+\S*\d*호선.*$/, '').replace(/\s+[·,].*$/, '').trim();
  return s || null;
}

/** 탑승권 출발지 이름: 홈에서 정한 이름 → 공연 동네 → 공연장 줄임 이름. 동·골목 이름은 쓰지 않는다. */
export function startNameOf({ event_id: eventId, area, venue } = {}) {
  const saved = eventId ? readNames()[eventId] : null;
  if (saved) return saved;
  if (AREA[area]) return tt(AREA[area][0], AREA[area][1]);
  return shortPlace(venue) || tt('출발', 'Start');
}

const okT = (iso) => !!iso && !Number.isNaN(new Date(iso).getTime());

/** 출발 시각: 주최 측이 배정한 출발 → 계획한 공연 끝(leave_at) → 첫 가게 도착. 결제 전과 후가 같은 값을 가리킨다. */
export function departOf(b) {
  const p = b.package || {};
  const d = b.departure;
  const first = (p.stops || [])[0];
  if (d && okT(d.depart_at)) return d.depart_at;
  if (okT(p.leave_at)) return p.leave_at;
  return first && okT(first.eta) ? first.eta : null;
}

/** 집 도착 시각(ISO): 서버가 계획의 집 정거장 도착으로 정한 한 값. 없으면 null. */
export function homeArriveOf(b) {
  const h = (b.package || {}).home;
  return h && okT(h.arrive_iso) ? h.arrive_iso : null;
}

/** 소요 시간 = 공연 끝(출발)에서 집 도착까지. 분(없으면 null)과 화면 문구. */
export function tripSpan(b) {
  const t0 = departOf(b);
  const t1 = homeArriveOf(b);
  const m = t0 && t1 ? diffMin(t0, t1) : null;
  if (m === null || m <= 0) return { min: null, text: '' };
  return { min: m, text: tt(`공연 끝에서 집까지 ${fmtDur(m)}`, `Show end to home: ${fmtDur(m)}`) };
}

const KIND_KO = { restaurant: '식당', bar: '주점', pub: '주점', cafe: '카페', dessert: '디저트 가게', bakery: '빵집', karaoke: '노래방', game: '오락실', culture: '문화 공간', ...ACT_KO };
const VAGUE = new Set(['기타', '기타 휴게음식점', '일반조리판매', '식품소분업', '편의점']);
function categoryOf(s) {
  if (actLabel(s)) return actLabel(s);   // 놀거리: '코인노래방 1시간'(#activities)
  for (const v of [s.biz, (s.real_place || {}).category]) {
    const c = String(v || '').split('>').pop().trim();
    if (c && !VAGUE.has(c)) return c;
  }
  return KIND_KO[s.poi_kind] || null;
}

/**
 * 결제 전 패키지(/api/plan)를 예약(Booking)과 같은 모양으로 바꾼다. 결제 전 탑승권도 결제 후와 같은 ticketHTML 하나로 그린다.
 * 공연장(anchor)은 가게가 아니라 출발지(origin)로, 집 정거장은 home 으로 옮긴다. 가게만 1차부터 센다.
 */
export function bookingFromPackage(pkg, { party = 0, homeName = '', eventId = null, mode = '' } = {}) {
  const raw = pkg.stops || [];
  const anchor = raw.find((s) => s.kind === 'anchor');
  const homeStop = raw.find((s) => s.kind === 'home');
  const shops = raw.filter((s) => s.kind !== 'anchor' && s.kind !== 'home').map((s, i) => ({
    index: i, name: s.name, category: categoryOf(s), alley_name: s.alley_name, eta: s.arrive || s.eta, lat: s.lat, lng: s.lng,
  }));
  const generic = /^(집|home)$/i;
  const name = [homeName, homeStop && homeStop.name].find((n) => n && !generic.test(String(n).trim())) || '';
  const home = homeStop || homeName ? { name: name || '집', arrive_iso: homeStop ? (homeStop.arrive_iso || homeStop.arrive) : null } : null;
  return {
    booking_id: 'pre', status: 'pending_payment', party_size: party, code: '', event_id: eventId, checkins: [], departure: null, qr: null,
    package: {
      package_id: pkg.id, area: pkg.area, mode, stops: shops, home, home_plan: pkg.home_plan || (pkg.ride_home && pkg.ride_home.home_plan) || null, home_choice: pkg.home_choice || null,
      ride_home: pkg.ride_home || null, after_last_train: pkg.after_last_train,
      leave_at: anchor ? (anchor.depart || anchor.arrive) : null,
      origin: anchor ? { name: anchor.name, lat: anchor.lat, lng: anchor.lng } : null,
    },
  };
}
