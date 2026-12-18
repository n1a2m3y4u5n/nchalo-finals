// 코스 고치기 대화의 상태(#641): 되돌리기 쌓기(버전 스택)와 대화 기록. 화면(DOM)을 모르는 순수 함수라 node 로 시험한다.
// 한 코스(패키지) 줄기마다 스택이 하나이고, 고칠 때마다 새 plan_id·패키지 id 가 생겨도 같은 스택에 쌓인다.
// 스택: { id, versions: [{ planId, pkg }], msgs: [{ role: 'user'|'ai', text, changed?, order?, refs? }] }  (versions 의 마지막이 지금 코스)
export const MAX_VERSIONS = 8;
export const MAX_MSGS = 30;

export function createStack(pkg, planId) {
  return { id: String(pkg.id), versions: [{ planId: planId || pkg.plan_id || null, pkg }], msgs: [] };
}

export const current = (s) => s.versions[s.versions.length - 1];
export const canUndo = (s) => !!s && s.versions.length > 1;
/** 이 스택이 지금까지 가졌던 패키지 id 전부(주소의 옛 id 로 들어와도 같은 줄기로 찾는다). */
export const idsOf = (s) => s.versions.map((v) => String(v.pkg.id));

/** 고친 코스를 쌓는다. 같은 패키지 id 가 또 오면(바뀐 게 없음) 쌓지 않는다. 가장 오래된 것부터 버려 MAX_VERSIONS 를 지킨다. */
export function pushVersion(s, pkg, planId) {
  if (String(current(s).pkg.id) === String(pkg.id)) return s;
  const versions = [...s.versions, { planId: planId || pkg.plan_id || null, pkg }].slice(-MAX_VERSIONS);
  return { ...s, versions };
}

/** 한 단계 되돌린다. 더 되돌릴 게 없으면 그대로. -> { stack, version } (version 은 되돌아간 코스) */
export function undo(s) {
  if (!canUndo(s)) return { stack: s, version: current(s) };
  const versions = s.versions.slice(0, -1);
  const stack = { ...s, versions };
  return { stack, version: current(stack) };
}

export function addMsg(s, msg) {
  return { ...s, msgs: [...s.msgs, msg].slice(-MAX_MSGS) };
}

/** 서버로 보낼 앞선 대화: 마지막 6개의 {role, content}. role 'ai' 는 'assistant' 로, 비어 있는 말은 뺀다. */
export function historyForServer(s, limit = 6) {
  return s.msgs.filter((m) => m && m.text && !m.pending).slice(-limit).map((m) => ({ role: m.role === 'ai' ? 'assistant' : 'user', content: String(m.text).slice(0, 400) }));
}

/** 마지막으로 고친 정거장 번호('그거 말고'가 가리키는 곳). */
export function lastOrder(s) {
  for (let i = s.msgs.length - 1; i >= 0; i -= 1) if (s.msgs[i].role === 'ai' && s.msgs[i].changed && s.msgs[i].order) return s.msgs[i].order;
  return null;
}

/** 앞에서 이미 바꿔 내보낸(싫다고 한) 가게 ref 모음. */
export function avoidRefs(s) {
  const out = [];
  s.msgs.forEach((m) => { if (m.role === 'ai' && Array.isArray(m.refs)) m.refs.forEach((r) => { if (!out.includes(r)) out.push(r); }); });
  return out.slice(-20);
}

/** 서버 응답 하나를 스택에 반영한다. 바뀌었으면 새 버전을 쌓고, 아니면 말만 남긴다. -> { stack, changed, flash } */
export function applyReply(s, res, userText) {
  let stack = addMsg(s, { role: 'user', text: userText });
  const ch = Array.isArray(res.changes) ? res.changes : [];
  const orders = ch.map((c) => (c.to ? c.new_order || c.order : null)).filter((o) => Number.isInteger(o)); // 새 가게의 번호(뺀 가게는 보여 줄 줄이 없다)
  const refs = ch.map((c) => c.from && c.from.ref).filter(Boolean);
  const changed = !!(res.changed && res.package);
  stack = addMsg(stack, { role: 'ai', text: String(res.reply || ''), changed, order: orders[0] || (ch[0] && ch[0].order) || null, refs: changed ? refs : [] });
  if (changed) stack = pushVersion(stack, { ...res.package, plan_id: res.plan_id }, res.plan_id);
  return { stack, changed, flash: changed ? orders : [] };
}

/** 패키지 목록에서 id 가 oldId 인 것을 새 패키지로 바꾼다(자리 그대로). 없으면 원래 목록. */
export function replaceIn(packages, oldId, next) {
  const list = Array.isArray(packages) ? packages : [];
  let hit = false;
  const out = list.map((p) => { if (!hit && String(p.id) === String(oldId)) { hit = true; return next; } return p; });
  return hit ? out : list;
}

/** 저장된 스택 모음에서 패키지 id 로 스택을 찾는다. -> 스택 또는 null */
export function findStack(all, pkgId) {
  return Object.values(all || {}).find((s) => s && Array.isArray(s.versions) && idsOf(s).includes(String(pkgId))) || null;
}

/** 저장소(sessionStorage 같은 getItem/setItem)에 넣고 꺼낸다. 깨진 값은 빈 모음. */
export function loadAll(store, key) {
  try { const v = JSON.parse(store.getItem(key) || '{}'); return v && typeof v === 'object' ? v : {}; } catch (_) { return {}; }
}
export function saveAll(store, key, all) {
  const ids = Object.keys(all);
  const keep = ids.slice(-6); // 오래된 줄기는 버린다
  const next = {};
  keep.forEach((k) => { next[k] = all[k]; });
  try { store.setItem(key, JSON.stringify(next)); } catch (_) { /* 저장소가 막히거나 가득 차도 화면은 계속 */ }
  return next;
}
