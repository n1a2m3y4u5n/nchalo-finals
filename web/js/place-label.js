// 장소 이름을 탑승권 큰 글씨용 짧은 이름으로 줄인다. 큰 칸에는 짧은 이름, 전체 이름은 작은 줄에 둔다.
// 순서: 이름이 이미 짧으면 그대로 → 가까운 지하철역(서울) → 주소의 시·구 → 이름 앞부분.

const METRO = /^(서울|부산|대구|인천|광주|대전|울산|세종)/;
const lastCode = (w) => String(w).trim().slice(-1).charCodeAt(0);
const jong = (w) => { const c = lastCode(w); return c >= 0xac00 && c <= 0xd7a3 ? (c - 0xac00) % 28 : -1; };

/** 을/를: 받침이 있으면 을. 한글이 아니면 를. */
export const josaEul = (w) => (jong(w) > 0 ? '을' : '를');
/** 으로/로: 받침이 없거나 ㄹ 받침이면 로. 한글이 아니면 로. */
export const josaRo = (w) => { const j = jong(w); return j <= 0 || j === 8 ? '로' : '으로'; };

/** "대학로스타릿홀 5층", "서면역 부산1호선" 같은 이름의 괄호·층·노선 꼬리를 뗀다. */
export function cleanPlace(name) {
  const s = String(name || '').replace(/\([^)]*\)/g, ' ').replace(/\s+(?:지하\s*)?\d+층.*$/, '').replace(/\s+\S*\d*호선.*$/, '').replace(/\s+[·,].*$/, '').replace(/\s+/g, ' ').trim();
  return s || '';
}

/** 주소("경기 수원시 장안구 화산로 85") → "수원". 서울·광역시는 구("강남구"), 군은 "양평군". 읽을 수 없으면 ''. */
export function regionLabel(addr) {
  const tk = String(addr || '').split(/\s+/).filter(Boolean);
  if (tk.length < 2) return '';
  const isUnit = (x) => /[가-힣]+(시|군|구)$/.test(x);
  const city = (x) => x.replace(/특별자치시$|특별시$|광역시$/, '').replace(/시$/, '');
  if (METRO.test(tk[0])) {
    if (/^세종/.test(tk[0])) return '세종';
    return isUnit(tk[1]) ? tk[1] : city(tk[0]);
  }
  if (!isUnit(tk[1])) return '';
  return /군$/.test(tk[1]) ? tk[1] : city(tk[1]);
}

/**
 * 큰 칸용 짧은 이름. p = {name, addr?, lat?, lng?}, station(p, maxM) = 가까운 역 찾기(선택, Promise).
 * 이름이 5자 이하면 그대로 쓴다.
 */
export async function placeLabel(p, station) {
  const name = cleanPlace(p && p.name);
  if (name && name.replace(/\s/g, '').length <= 5) return name;
  if (station && p && typeof p.lat === 'number') {
    try { const st = await station(p, 1000); if (st && st.name) return st.name; } catch (_) { /* 역 목록 없음 */ }
  }
  return regionLabel(p && p.addr) || name || '';
}

/** 저장된 집의 큰 칸 이름. 저장할 때 label을 붙여 두고, 옛 값은 이름을 다듬어 쓴다(길면 칸에서 ...로 줄어든다). */
export function homeLabel(h) {
  if (!h) return '';
  return h.label || cleanPlace(h.name) || '';
}

/** 큰 글씨 하나가 한 줄에 들어가도록 글자 크기를 줄인다(40px부터 2px씩, 최소 18px). els 모두 같은 크기로. */
export function fitBig(els, { max = 40, min = 18 } = {}) {
  const list = Array.from(els).filter(Boolean);
  if (!list.length) return;
  let size = max;
  for (; size > min; size -= 2) {
    list.forEach((el) => { el.style.fontSize = `${size}px`; });
    if (list.every((el) => el.scrollWidth <= el.clientWidth + 0.5)) break;
  }
  list.forEach((el) => { el.style.fontSize = `${size}px`; el.style.lineHeight = '1.25'; });
}

/** 이름 문자열만 있을 때(예약 탑승권 등): 저장한 집과 이름이 같으면 그 짧은 이름, 아니면 다듬은 이름. */
export function labelForName(name) {
  try {
    const h = JSON.parse(localStorage.getItem('nchalo.home.v1'));
    if (h && h.label && h.name === name) return h.label;
  } catch (_) { /* 저장소를 못 읽음 */ }
  return cleanPlace(name) || String(name || '');
}
