// 같은 세션에서 최근 본 코스(#354). 상세 화면을 열면 기록하고, /api/plan 요청에 recent_views 로 실어 보낸다.
// 서버가 취향 순위(ml rank 의 recent, #353)에 넘기면 비슷한 코스가 앞으로 온다. 넘기기 전까지는 서버가 무시한다(extra=allow).
// 거점 id·업종·가격·골목·좌표만 담는다(이름·사용자 정보 없음). sessionStorage 라 탭을 닫으면 사라진다.
const KEY = 'nchalo.recentViews';
const MAX = 5;
const WINDOW_MIN = 60;

const load = () => { try { const v = JSON.parse(sessionStorage.getItem(KEY) || '[]'); return Array.isArray(v) ? v : []; } catch (_) { return []; } };
const save = (v) => { try { sessionStorage.setItem(KEY, JSON.stringify(v)); } catch (_) { /* 저장 막힘: 기록 안 함 */ } };

function itemsOf(pkg) {
  return (pkg.stops || []).filter((s) => s && s.poi_kind).map((s) => ({
    id: String(s.ref || `${s.lat},${s.lng}`), poi_kind: s.poi_kind, list_price: s.list_price ?? null, potential: s.potential ?? null,
    alley_type: s.alley_type ?? null, alley_code: s.alley_code ?? null, lat: s.lat ?? null, lng: s.lng ?? null,
  }));
}

/** 상세 화면에서 패키지를 봤다. 같은 패키지는 맨 앞으로 옮긴다. */
export function recordView(pkg, now = Date.now()) {
  if (!pkg) return;
  const items = itemsOf(pkg);
  if (!items.length) return;
  const id = String(pkg.id || items.map((i) => i.id).join('|'));
  save([{ id, at: now, items }, ...load().filter((r) => r.id !== id)].slice(0, MAX));
}

/** /api/plan 에 실을 값: 최근 60분, 최대 5개, 새것부터, age_min 포함. 없으면 null. */
export function recentViews(now = Date.now()) {
  const v = load().filter((r) => r && Array.isArray(r.items) && now - r.at <= WINDOW_MIN * 60000)
    .slice(0, MAX).map((r) => ({ id: r.id, age_min: Math.round((now - r.at) / 6000) / 10, items: r.items }));
  return v.length ? v : null;
}
