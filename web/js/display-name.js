// 지도 알약에 쓰는 가게 이름 줄이기. 말줄임표(…)로 자르지 않고, 지점 꼬리를 떼고 긴 업종 말을 줄여 쓴다.
// 실행 테스트: node --test tests/display_name.test.mjs
const KIND_WORDS = [[/코인노래연습장|코인노래연습실/g, '코인노래방'], [/노래연습장|노래연습실/g, '노래방'], [/피씨방|피시방/g, 'PC방'], [/휴게음식점/g, '']];
const TAIL_KINDS = ['코인노래방', '노래방', 'PC방', '보드게임카페', '방탈출카페', '방탈출', '당구장', '볼링장', '스터디카페', '찜질방', '오락실', '뽑기방', '만화카페', '북카페', '카페', '식당', '주점', '포차'];
const NOT_BRANCH = /^(?:서점|상점|전문점|판매점|식료품점|편의점|문구점|백화점|잡화점|양품점|가맹점)$/; // 지점이 아니라 업종인 말
const BRANCH = /^(?:본점|[0-9]+호점|[가-힣A-Za-z0-9]{2,8}점)$/;
const MAX = 12; // 이름 한 줄에 이만큼(글자)까지, 넘으면 띄어쓰기에서 끊는다

/** 업종 말을 줄이고 괄호·법인 표기를 뺀다. */
export function normalizeKind(s) {
  let t = String(s == null ? '' : s).replace(/\([^)]*\)|주식회사|\(주\)/g, ' ');
  KIND_WORDS.forEach(([re, to]) => { t = t.replace(re, to); });
  return t.replace(/\s+/g, ' ').trim();
}

/** 이름에서 지점 꼬리(대학로점·혜화역점·본점·2호점)를 떼고 브랜드만 남긴다. 떼고 나면 비면 그대로 둔다. */
export function stripBranch(name) {
  const parts = String(name || '').split(' ');
  if (parts.length > 1 && BRANCH.test(parts[parts.length - 1]) && !NOT_BRANCH.test(parts[parts.length - 1])) parts.pop();
  let t = parts.join(' ');
  const g = /^(.{2,}?)(?:본점|[0-9]+호점|[가-힣]{1,6}역점)$/.exec(t); // 붙여 쓴 꼬리는 분명한 것만
  if (g) t = g[1];
  return t || String(name || '');
}

/** 브랜드와 끝 업종 말 사이를 띄운다: "지르고코인노래방" -> "지르고 코인노래방". */
function splitTail(t) {
  if (t.includes(' ')) return t;
  const k = TAIL_KINDS.find((w) => t.length > w.length + 1 && t.endsWith(w));
  return k ? `${t.slice(0, -k.length)} ${k}` : t;
}

/** 띄어쓰기에서 끊어 max 안에 넣는다(한 단어가 더 길면 그대로 둔다). 말줄임표는 쓰지 않는다. */
export function cutWords(t, max = MAX) {
  if (t.length <= max) return t;
  const w = t.split(' ');
  let out = w[0];
  for (let i = 1; i < w.length && (out + ' ' + w[i]).length <= max; i += 1) out = `${out} ${w[i]}`;
  return out;
}

/** 알약 이름: 지점 꼬리 제거 + 업종 말 줄이기 + 단어 끊기. */
export function displayName(name, max = MAX) {
  return cutWords(splitTail(stripBranch(normalizeKind(name))), max);
}

/** 알약 글: { name, kind }. 이름이 업종을 이미 말하거나 너무 길어지면 kind 는 ''. */
export function pillText(name, kind) {
  const nm = displayName(name);
  const k = normalizeKind(kind);
  if (!nm) return { name: k, kind: '' };
  const last = nm.split(' ').pop();
  const implied = !k || k === nm || nm.includes(k) || k.includes(last) || TAIL_KINDS.some((w) => nm.endsWith(w) && (k.includes(w) || w.includes(k)));
  const tooWide = nm.length + k.length > 14;
  return { name: nm, kind: implied || tooWide ? '' : k };
}
