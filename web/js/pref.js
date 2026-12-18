// 취향 모델 화면 (#164 → 확인 14 · 2차 #368). 목록 위 한 줄(260:1601) + "원래 순서로 보기", 순서가 바뀌는 움직임(260:1440→1545),
// "왜?" 시트(262:1368, PC는 오른쪽 패널 262:1723), "다 별로예요", 다녀온 곳 후기 버튼, 말랑이 토스트.
// 값은 모두 서버 응답에서 온다. 모델이 없으면(preference가 null) 아무것도 그리지 않는다. 정확도 숫자는 보여 주지 않는다.
import { tt, getLang } from './i18n.js';
import { esc } from './format.js';
import { MOCK } from './api.js';
import { openSheet, closeSheet, toast, errorBlock } from './ui.js';
import { preferenceExplain, noneOfThese, postReview, isLocal } from './booking.js';
import { shortTitle } from './views/packages.js';
import { tasteShort, tasteSummary, tasteToast } from './taste.js';
import { waveOpen } from './wave.js';

const KEY_NONE = 'nchalo.pref.none';
const KEY_REV = 'nchalo.pref.reviews';
const read = (k) => { try { return JSON.parse(localStorage.getItem(k) || '{}') || {}; } catch (_) { return {}; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* blocked storage: keep this page view only */ } };
const noneMem = {};
const revMem = {};
const reduced = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);

/** 이 목록에 취향 모델이 쓰였는지. 화면은 이 값이 없으면 취향 관련 칸을 모두 숨긴다. */
export function prefOf(packages) {
  const p = packages && packages[0] && packages[0].preference;
  const planId = packages && packages[0] && packages[0].plan_id;
  return !MOCK && p && p.applied && planId ? { ...p, plan_id: planId } : null;
}
const idsOf = (packages) => (packages || []).map((x) => String(x.id));
const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
/** 지금 목록이 엔진 원래 순서로 놓였는지(취향이 순서를 바꾼 목록에서 "원래 순서로 보기"를 누른 상태). */
export function isBaseView(packages) {
  const p = prefOf(packages);
  return !!(p && p.order_changed && Array.isArray(p.baseline_ids) && same(idsOf(packages), p.baseline_ids.map(String)));
}
/** packages 를 mode('base' = 엔진 순서, 'taste' = 취향 순서)로 다시 놓는다. 후보는 그대로. */
export function reorderTo(packages, mode) {
  const p = prefOf(packages);
  const want = p && (mode === 'base' ? p.baseline_ids : p.shown_ids);
  if (!Array.isArray(want)) return packages;
  const by = new Map(packages.map((x) => [String(x.id), x]));
  const out = want.map((id) => by.get(String(id))).filter(Boolean);
  return out.length === packages.length ? out : packages;
}

// ------------------------------------------------------------------ 목록 위 한 줄 + 원래 순서로 보기
const MALANG = (w = 28) => `<img class="pl-m" src="assets/mascot/malang-home.svg" alt="" width="${w}" height="${w}">`;
const CHEV = '<svg class="pl-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>';
function lineText(p, packages) {
  if (isBaseView(packages)) return tt('원래 순서로 보고 있어요', 'Showing the original order');
  const short = p.survey ? tasteShort() : '';
  if (p.order_changed) return short ? tt(`${short} 취향 반영`, `Ordered for ${short}`) : tt('지난 선택과 후기로 순서를 바꿨어요', 'Reordered from your past picks and reviews');
  return short ? tt(`${short} 취향으로 봐도 이 순서예요`, `Same order for ${short}`) : tt('취향으로 봐도 이 순서예요', 'Your taste keeps this order');
}
/** 순서를 정할 근거(설문·선택·후기)가 있는 일행에게만 한 줄. */
export function prefLineHTML(packages) {
  const p = prefOf(packages);
  if (!p || !(p.learned || p.order_changed)) return '';
  return `<button type="button" class="pref-line" data-role="pref-why" aria-haspopup="dialog">${MALANG()}<span class="pl-t" data-role="pl-t">${esc(lineText(p, packages))}</span><b>${esc(tt('왜?', 'Why?'))}${CHEV}</b></button>`;
}
/** 순서가 바뀐 목록 아래: "원래 순서로 보기" ↔ "취향 순서로 보기". */
export function origToggleHTML(packages) {
  const p = prefOf(packages);
  if (!p || !p.order_changed || !Array.isArray(p.baseline_ids)) return '';
  const base = isBaseView(packages);
  return `<button type="button" class="pref-orig" data-role="pref-orig" data-to="${base ? 'taste' : 'base'}">${esc(base ? tt('취향 순서로 보기', 'Show taste order') : tt('원래 순서로 보기', 'Show original order'))}</button>`;
}

// ------------------------------------------------------------------ 순서 움직임 (FLIP: transform 만)
/** list 안 li[data-pid] 의 지금 위치. */
export function rectsOf(list) {
  const m = new Map();
  list?.querySelectorAll('li[data-pid]').forEach((li) => m.set(li.dataset.pid, li.getBoundingClientRect().top));
  return m;
}
/** before(위치표)에서 지금 자리로 미끄러진다. 움직임 줄이기면 바로 놓는다. */
export function flipFrom(list, before, { delay = 0, dur = 520 } = {}) {
  if (!list || reduced() || typeof Element.prototype.animate !== 'function') return Promise.resolve();
  const runs = [];
  list.querySelectorAll('li[data-pid]').forEach((li) => {
    const y0 = before.get(li.dataset.pid);
    if (y0 == null) return;
    const dy = y0 - li.getBoundingClientRect().top;
    if (Math.abs(dy) < 1) return;
    li.classList.add('pl-moving');
    const a = li.animate([{ transform: `translateY(${dy}px)` }, { transform: 'translateY(0)' }], { duration: dur, delay, easing: 'cubic-bezier(.2,0,0,1)', fill: 'backwards' });
    runs.push(a.finished.catch(() => {}).then(() => li.classList.remove('pl-moving')));
  });
  return Promise.all(runs);
}
const played = new Set();
/**
 * 새 목록을 처음 그릴 때 한 번: 엔진 원래 순서 자리에서 취향 순서 자리로 옮겨 간다(260:1440→1490→1545).
 * 파도 로딩이 다 걷힌 뒤에 시작한다. 그동안 한 줄은 "취향대로 순서를 바꿨어요".
 */
export function playReorder(root, packages) {
  const p = prefOf(packages);
  const list = root.querySelector('.ps-list');
  if (!p || !p.order_changed || isBaseView(packages) || played.has(p.plan_id) || !list) return;
  played.add(p.plan_id);
  if (reduced()) return;
  const lis = [...list.querySelectorAll('li[data-pid]')];
  const slot = lis.map((li) => li.getBoundingClientRect().top);       // 지금(취향 순서) 자리 = 슬롯
  const base = p.baseline_ids.map(String);
  const before = new Map();
  lis.forEach((li) => { const b = base.indexOf(li.dataset.pid); if (b >= 0 && slot[b] != null) before.set(li.dataset.pid, slot[b]); });
  // 시작 전에는 원래 자리에 둔다(파도가 걷히는 동안 보이는 모습)
  lis.forEach((li) => { const y = before.get(li.dataset.pid); if (y != null) li.style.transform = `translateY(${y - li.getBoundingClientRect().top}px)`; });
  const t = root.querySelector('[data-role="pl-t"]');
  const final = t && t.textContent;
  if (t) t.textContent = tt('취향대로 순서를 바꾸고 있어요', 'Reordering for your taste');
  const go = () => {
    lis.forEach((li) => { li.style.transform = ''; });
    flipFrom(list, before, { delay: 120 }).then(() => {
      if (t && t.isConnected) t.textContent = tt('취향대로 순서를 바꿨어요', 'Reordered for your taste');
      setTimeout(() => { if (t && t.isConnected && final) t.textContent = final; }, 1600);
    });
  };
  const wait = () => (waveOpen() ? setTimeout(wait, 80) : setTimeout(go, 320));
  wait();
}

// ------------------------------------------------------------------ "왜?" 시트 · PC 오른쪽 패널
const arrow = (up) => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">${up ? '<path d="M12 19V5M6 11l6-6 6 6"/>' : '<path d="M12 5v14M6 13l6 6 6-6"/>'}</svg>`;
const barW = (w) => Math.max(12, Math.min(96, Math.round(100 * (1 - Math.exp(-Math.abs(w) * 0.9)))));
function surveyLine(sv) {
  if (!sv) return '';
  const words = { 조용: tt('조용한 곳', 'quiet'), 술: tt('술', 'drinks'), 맛집: tt('식사', 'meals'), 디저트: tt('디저트', 'dessert'), 카페: tt('카페', 'café'), 야경: tt('야경', 'night views'), 산책: tt('많이 걷기', 'walking') };
  const xs = (sv.prefs || []).map((x) => words[x] || x);
  const local = tasteSummary();
  if (local) return local;
  if (sv.budget_per_person) xs.push(tt(`${sv.budget_per_person / 10000}만 원`, `₩${sv.budget_per_person / 1000}k`));
  return xs.join(' · ');
}
function explainBody(d, packages, base) {
  const nameOf = (x) => { const own = (packages || []).find((q) => String(q.id) === String(x.id)); return own ? shortTitle(own) : x.title; };
  const shown = d.shown_order || [];
  const party = d.party || {};
  const feats = d.top_features || [];
  const moved = (x) => (x.moved > 0 ? `<b class="up">${arrow(true)}${esc(tt(`${x.rank + x.moved}위에서`, `from #${x.rank + x.moved}`))}</b>`
    : x.moved < 0 ? `<b class="down">${arrow(false)}${esc(tt(`${x.rank + x.moved}위에서`, `from #${x.rank + x.moved}`))}</b>` : '');
  const sv = surveyLine(party.survey);
  const seen = [
    sv ? [tt('설문', 'Survey'), sv] : null,
    [tt('고른 코스', 'Courses picked'), tt(`${party.n_choices || 0}번`, `${party.n_choices || 0}`)],
    [tt('남긴 후기', 'Reviews'), tt(`${party.n_reviews || 0}개`, `${party.n_reviews || 0}`)],
  ].filter(Boolean);
  const taste = feats.length
    ? `<ul class="px-bars">${feats.map((f) => {
      const up = f.direction === 'like';
      return `<li class="${up ? 'up' : 'down'}"><span class="px-bl">${esc(f.label)}</span><span class="px-track" aria-hidden="true"><i style="width:${barW(f.weight)}%"></i></span><b>${esc(up ? tt('좋아해요', 'Likes') : tt('덜 좋아해요', 'Likes less'))}</b></li>`;
    }).join('')}</ul>`
    : `<p class="px-none">${esc(tt('아직 쌓인 기록이 없어요. 고른 코스와 남긴 후기가 쌓이면 여기에 나타나요.', 'No history yet. Your picks and reviews will show here.'))}</p>`;
  return `<p class="px-lead">${esc(tt('후보 3개는 막차와 동선으로 먼저 골랐어요.', 'The three options were picked by last train and route first.'))}<br>${esc(tt('AI는 그 안에서 순서만 바꿨어요.', 'AI only changed their order.'))}</p>
    <section class="px-sec"><h3>${esc(d.changed ? tt('바뀐 순서', 'New order') : tt('순서', 'Order'))}</h3>
      <ol class="px-ord">${shown.map((x) => `<li class="${x.moved ? 'mv' : ''}"><i class="num">${x.rank}</i><span>${esc(nameOf(x))}</span>${moved(x)}</li>`).join('')}</ol>
      ${d.changed ? '' : `<p class="px-note">${esc(tt('취향으로 봐도 엔진이 고른 순서가 가장 잘 맞았어요.', 'Your taste kept the engine order.'))}</p>`}
      ${d.explore_slot != null ? `<p class="px-note">${esc(tt('한 자리는 새로운 곳을 알아보려고 섞어 둔 자리예요.', 'One slot is kept for trying something new.'))}</p>` : ''}</section>
    <details class="px-seen"><summary><h3>${esc(tt('AI가 본 것', 'What the AI looked at'))}</h3><svg class="px-sv" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></summary>
      <dl>${seen.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl></details>
    <section class="px-sec"><h3>${esc(tt('지금까지 알게 된 취향', 'Taste so far'))}</h3>${taste}</section>
    <p class="px-honest">${esc(tt('기록이 아직 적어서 틀릴 수 있어요.', 'With little history this can be wrong.'))}<br>${esc(tt('막차 시간과 가격은 AI가 바꾸지 않아요.', 'AI never changes last-train times or prices.'))}</p>
    <div class="px-btns"><button type="button" class="px-b2" data-role="px-orig">${esc(base ? tt('취향 순서로', 'Taste order') : tt('원래 순서로', 'Original order'))}</button><button type="button" class="px-b1" data-role="px-retaste">${esc(tt('취향 바꾸기', 'Change taste'))}</button></div>`;
}

/** "왜?" 시트: 서버가 계산한 설명(GET /api/preference/explain)을 그대로 그린다. PC(1024px~)는 오른쪽 패널. */
export async function openExplain(packages, { onOrder, onRetaste } = {}) {
  const p = prefOf(packages);
  if (!p) return;
  const base = isBaseView(packages);
  const dlg = openSheet({ key: 'why', title: tt('왜 이 순서인가요?', 'Why this order?'), body: '<div class="px" data-role="px"><span class="sk sk-line" style="width:60%" aria-hidden="true"></span></div>' });
  dlg.classList.add('px-panel');
  const box = dlg.querySelector('[data-role="px"]');
  const load = async () => {
    try {
      const d = await preferenceExplain(p.plan_id, getLang());
      if (!box.isConnected) return;
      if (!d || !d.enabled || !(d.shown_order || []).length) {
        box.innerHTML = `<p class="px-none">${esc(tt('이 목록의 기록을 찾지 못했어요. 동선을 다시 찾으면 보여 드려요.', 'No record for this list. Search again to see it.'))}</p>`;
        return;
      }
      box.innerHTML = explainBody(d, packages, base);
      const orig = box.querySelector('[data-role="px-orig"]');
      if (!p.order_changed || !onOrder) orig.hidden = true;
      orig.addEventListener('click', () => { closeSheet('why', { go: true }); onOrder(base ? 'taste' : 'base'); });
      box.querySelector('[data-role="px-retaste"]').addEventListener('click', () => { closeSheet('why', { go: true }); if (onRetaste) onRetaste(); });
    } catch (err) { if (box.isConnected) errorBlock(box, err, load); }
  };
  await load();
}

/** 목록 아래 "다 별로예요". plan 하나에 한 번만 보낸다. */
export function noneHTML(packages) {
  const p = prefOf(packages);
  if (!p) return '';
  const done = noneMem[p.plan_id] || read(KEY_NONE)[p.plan_id];
  return done
    ? `<p class="pref-none-done" role="status">${esc(tt('다 별로라고 기록했어요. 다음엔 다르게 보여 드릴게요.', 'Noted that none of these fit. We will show different ones next time.'))}</p>`
    : `<button type="button" class="btn-text pref-none" data-role="pref-none">${esc(tt('다 별로예요', 'None of these'))}</button>`;
}

/** 목록의 취향 칸을 잇는다. onOrder(mode): 원래 순서 ↔ 취향 순서, onRetaste(): 설문 다시 하기. */
export function bindPref(root, packages, { onOrder, onRetaste } = {}) {
  root.querySelector('[data-role="pref-why"]')?.addEventListener('click', () => openExplain(packages, { onOrder, onRetaste }));
  root.querySelector('[data-role="pref-orig"]')?.addEventListener('click', (e) => { if (onOrder) onOrder(e.currentTarget.dataset.to); });
  const btn = root.querySelector('[data-role="pref-none"]');
  if (!btn) return;
  btn.addEventListener('click', async () => {
    const p = prefOf(packages);
    if (!p) return;
    btn.disabled = true;
    try {
      await noneOfThese(p.plan_id);
      noneMem[p.plan_id] = true;
      write(KEY_NONE, { ...read(KEY_NONE), [p.plan_id]: true });
      btn.outerHTML = `<p class="pref-none-done" role="status">${esc(tt('다 별로라고 기록했어요. 다음엔 다르게 보여 드릴게요.', 'Noted that none of these fit. We will show different ones next time.'))}</p>`;
      tasteToast(tt('다음 추천 순서에 반영할게요', 'We will use this for the next order'));
    } catch (err) {
      btn.disabled = false;
      toast(err && err.code === 'not_found' ? tt('이 목록은 기록할 수 없어요. 다시 찾아 주세요.', 'This list cannot be recorded. Search again.') : (err && err.message) || tt('기록하지 못했어요. 다시 눌러 주세요.', 'Could not save. Try again.'));
    }
  });
}

// ------------------------------------------------------------------ 내 예약: 다녀온 곳 좋았어요 / 별로예요
/** 후기 칸을 그릴 수 있는 기기인지: 서버 예약이 있을 때만(목·로컬 모드에는 /api/reviews가 없다). */
export async function reviewsAvailable() { return !MOCK && !(await isLocal()); }

const revKey = (b, i) => `${b.booking_id}:${i}`;
const revOf = (b, i) => revMem[revKey(b, i)] || read(KEY_REV)[revKey(b, i)] || null;

function revDone(r) {
  if (r.liked === true) return tt('좋았어요로 남겼어요', 'You marked it good');
  if (r.liked === false) return tt('별로예요로 남겼어요', 'You marked it not for you');
  return tt('이미 후기를 남겼어요', 'Already reviewed');
}

/** 체크인한 거점마다 한 줄. 체크인한 곳이 없으면 그리지 않는다. */
export function reviewsHTML(b) {
  const done = new Set((b.checkins || []).map((c) => c.stop_index));
  const stops = (b.package.stops || []).filter((s) => done.has(s.index));
  if (!stops.length) return '';
  return `<section class="rv" data-booking="${esc(b.booking_id)}" aria-labelledby="rv-h-${esc(b.booking_id)}">
    <h2 id="rv-h-${esc(b.booking_id)}">${esc(tt('다녀온 곳은 어땠나요?', 'How was it?'))}</h2>
    <ul class="rv-list">${stops.map((s) => {
    const r = revOf(b, s.index);
    return `<li data-stop="${s.index}"><b class="rv-name">${esc(s.name)}</b>
        ${r ? `<p class="rv-done" role="status">${esc(revDone(r))}</p>`
    : `<div class="rv-btns"><button type="button" class="btn btn-secondary" data-rv="1">${esc(tt('좋았어요', 'Good'))}</button><button type="button" class="btn btn-secondary" data-rv="0">${esc(tt('별로예요', 'Not for me'))}</button></div><p class="rv-err" role="alert" hidden></p>`}</li>`;
  }).join('')}</ul></section>`;
}

const eun = (w) => { const c = String(w || '').slice(-1).charCodeAt(0); return c >= 0xac00 && c <= 0xd7a3 && (c - 0xac00) % 28 !== 0 ? '은' : '는'; };
const KO_N = ['', '한', '두', '세', '네', '다섯', '여섯'];
const KO_O = ['', '첫', '두', '세', '네', '다섯', '여섯'];
const lonely = (n) => KO_N[n] || String(n);

/** 끝난 뒤 후기(확인 18 · 278:1006): 다녀온 곳을 한 곳씩 묻는다. 답하면 다음 곳이 나오고, 다 답했으면 한 줄로 끝낸다. */
export function reviewOneHTML(b) {
  const done = new Set((b.checkins || []).map((c) => c.stop_index));
  const stops = (b.package.stops || []).filter((s) => done.has(s.index));
  if (!stops.length) return '';
  const left = stops.filter((s) => !revOf(b, s.index));
  const nth = stops.length - left.length + 1;
  const bid = esc(b.booking_id);
  if (!left.length) return `<section class="rv rv-one" data-booking="${bid}"><p class="rv-fin">${esc(tt('후기를 모두 남겼어요', 'Thanks, all reviewed'))}</p><p class="rv-sub">${esc(tt('누른 답은 다음 추천 순서에만 반영해요.', 'Your answers only change the order of the next suggestions.'))}</p></section>`;
  const s = left[0];
  const sub = stops.length > 1 ? tt(`${lonely(stops.length)} 곳 중 ${KO_O[nth] || nth} 번째예요.`, `${nth} of ${stops.length}.`) : '';
  return `<section class="rv rv-one" data-booking="${bid}"><ul class="rv-list"><li data-stop="${s.index}">
    <h2 class="rv-q">${esc(tt(`${s.name}${eun(s.name)} 어땠나요?`, `How was ${s.name}?`))}</h2>
    <p class="rv-sub">${esc([sub, tt('누른 답은 다음 추천 순서에만 반영해요.', 'Your answer only changes the order of the next suggestions.')].filter(Boolean).join(' '))}</p>
    <div class="rv-btns"><button type="button" class="rv-b" data-rv="0">${'<svg class="ico" viewBox="0 0 22 22" aria-hidden="true"><path d="M15.6 12.8v-11H5.1a2 2 0 0 0-1.8 1.6L2 10.7a2 2 0 0 0 1.9 2.1h5.3l-.9 3.8a2.7 2.7 0 0 0 3.7 3.1z"/></svg>'}<b>${esc(tt('별로예요', 'Not for me'))}</b></button><button type="button" class="rv-b yes" data-rv="1">${'<svg class="ico" viewBox="0 0 22 22" aria-hidden="true"><path d="M6.4 9.2v11h10.5a2 2 0 0 0 1.8-1.6L20 11.3a2 2 0 0 0-1.9-2.1h-5.3l.9-3.8a2.7 2.7 0 0 0-3.7-3.1z"/></svg>'}<b>${esc(tt('좋았어요', 'Good'))}</b></button></div>
    <p class="rv-err" role="alert" hidden></p></li></ul></section>`;
}

/** 화면 안의 후기 버튼 전부(티켓·다른 예약 카드)를 한 번에 잇는다. */
export function bindReviews(root) {
  root.addEventListener('click', async (e) => {
    const btn = e.target.closest && e.target.closest('[data-rv]');
    if (!btn || btn.disabled) return;
    const sec = btn.closest('[data-booking]');
    const li = btn.closest('li[data-stop]');
    if (!sec || !li) return;
    const bookingId = sec.dataset.booking;
    const stop = Number(li.dataset.stop);
    const liked = btn.dataset.rv === '1';
    const err = li.querySelector('.rv-err');
    li.querySelectorAll('button').forEach((x) => { x.disabled = true; });
    if (err) err.hidden = true;
    const finish = (res) => {
      const r = { liked: res === 'already' ? null : liked };
      revMem[`${bookingId}:${stop}`] = r;
      write(KEY_REV, { ...read(KEY_REV), [`${bookingId}:${stop}`]: r });
      li.querySelector('.rv-btns')?.remove();
      err?.remove();
      li.insertAdjacentHTML('beforeend', `<p class="rv-done" role="status">${esc(revDone(r))}</p>`);
      sec.dispatchEvent(new CustomEvent('nchalo:review', { bubbles: true, detail: { booking: bookingId } })); // 한 곳씩 묻는 화면이 다음 곳을 그린다
    };
    try {
      const res = await postReview(bookingId, stop, liked);
      if (res && res.recorded === false && res.reason === 'already_reviewed') finish('already');
      else {
        finish('ok');
        if (res && res.recorded) tasteToast(tt('후기 1개를 다음 추천에 반영할게요', 'We will use this review for the next order'));
      } // model_unavailable / model_error: 후기는 받았고 모델 갱신만 못 한 경우라 화면에는 남긴 것으로 보인다
    } catch (ex) {
      li.querySelectorAll('button').forEach((x) => { x.disabled = false; });
      if (err) {
        err.textContent = ex && ex.code === 'not_visited' ? tt('체크인한 곳만 후기를 남길 수 있어요.', 'You can review places you checked in at.') : (ex && ex.message) || tt('후기를 남기지 못했어요. 다시 눌러 주세요.', 'Could not save. Try again.');
        err.hidden = false;
      }
    }
  });
}

