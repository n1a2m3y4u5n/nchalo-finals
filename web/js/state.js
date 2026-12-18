// Tiny app store. The last request, its packages, the chat and the ride-share gender survive a reload
// (sessionStorage) so a package link keeps working within the session.
const KEY = 'nchalo.state.v2';

function load() {
  try {
    const raw = sessionStorage.getItem(KEY);
    return raw ? JSON.parse(raw) : {};
  } catch (_) { return {}; }
}

const state = { request: null, packages: null, planAt: 0, text: '', form: null, gender: null, chat: [], chatPackages: {}, ...load() };

export function getState() { return state; }

export function setState(patch) {
  // 코스가 새로 만들어진(바뀐) 시각: 홈의 '고르던 코스 이어서 보기'가 쓴다. 호출한 쪽이 planAt 을 직접 주면 그 값을 따른다.
  if (patch && patch.packages && patch.packages.length && !('planAt' in patch)) patch = { ...patch, planAt: Date.now() };
  Object.assign(state, patch);
  try { window.dispatchEvent(new Event('nchalo:state')); } catch (_) { /* no window */ }
  try {
    sessionStorage.setItem(KEY, JSON.stringify({
      request: state.request, packages: state.packages, planAt: state.planAt, text: state.text, form: state.form,
      gender: state.gender, chat: (state.chat || []).slice(-20), chatPackages: state.chatPackages || {},
    }));
  } catch (_) { /* storage blocked or full; keep in memory */ }
}

/** A package from the current plan, or one the concierge showed. */
export function findPackage(id) {
  const fromPlan = (state.packages || []).find((p) => p.id === id);
  if (fromPlan) return fromPlan;
  for (const list of Object.values(state.chatPackages || {})) {
    const hit = (list || []).find((p) => p.id === id);
    if (hit) return hit;
  }
  return null;
}

/** Home presets for the "귀가 동네" picker. Coordinates are approximate station points. */
export const HOMES = [
  { id: 'magok', ko: '마곡 (강서)', en: 'Magok (Gangseo)', lat: 37.56, lng: 126.825, kw: ['마곡', '강서'] },
  { id: 'gangnam', ko: '강남역', en: 'Gangnam Stn.', lat: 37.4979, lng: 127.0276, kw: ['강남'] },
  { id: 'sillim', ko: '신림 (관악)', en: 'Sillim (Gwanak)', lat: 37.4842, lng: 126.9297, kw: ['신림', '관악'] },
  { id: 'hongdae', ko: '홍대입구', en: 'Hongik Univ. Stn.', lat: 37.5572, lng: 126.9245, kw: ['홍대', '연남', '마포'] },
  { id: 'nowon', ko: '노원', en: 'Nowon', lat: 37.6542, lng: 127.0568, kw: ['노원', '상계'] },
  { id: 'bundang', ko: '분당 정자', en: 'Bundang Jeongja', lat: 37.367, lng: 127.108, kw: ['분당', '정자', '판교'] },
  { id: 'ilsan', ko: '일산', en: 'Ilsan', lat: 37.6584, lng: 126.77, kw: ['일산'] },
  { id: 'hanam', ko: '하남 미사', en: 'Hanam Misa', lat: 37.563, lng: 127.193, kw: ['하남', '미사'] },
  { id: 'myeongdong', ko: '명동 (숙소)', en: 'Myeongdong (hotel)', lat: 37.5609, lng: 126.986, kw: ['명동', '숙소', '호텔', 'hotel'] },
  { id: 'jamsil', ko: '잠실 (걸어서 귀가)', en: 'Jamsil (walk home)', lat: 37.5133, lng: 127.1001, kw: ['잠실 집', '잠실 귀가'] },
];

export function nearestHome(home) {
  if (!home || typeof home.lat !== 'number') return null;
  let best = null;
  let bestD = Infinity;
  for (const h of HOMES) {
    const d = Math.hypot(h.lat - home.lat, (h.lng - home.lng) * 0.8);
    if (d < bestD) { bestD = d; best = h; }
  }
  return bestD < 0.03 ? best : null; // about 3 km
}
