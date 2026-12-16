// 취향 모델 화면 (#164, contracts/api.md 1절). 목록 위 한 줄 + "왜?" 시트, "다 별로예요", 다녀온 곳 후기 버튼.
// 값은 모두 서버 응답에서 온다. 모델이 없으면(preference가 null) 아무것도 그리지 않는다.
import { tt, getLang } from './i18n.js';
import { esc } from './format.js';
import { MOCK } from './api.js';
import { openSheet, toast, errorBlock } from './ui.js';
import { preferenceExplain, noneOfThese, postReview, isLocal } from './booking.js';
import { shortTitle } from './views/packages.js';

const KEY_NONE = 'nchalo.pref.none';
const KEY_REV = 'nchalo.pref.reviews';
const read = (k) => { try { return JSON.parse(localStorage.getItem(k) || '{}') || {}; } catch (_) { return {}; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* blocked storage: keep this page view only */ } };
const noneMem = {};
const revMem = {};

/** 이 목록에 취향 모델이 쓰였는지. 화면은 이 값이 없으면 취향 관련 칸을 모두 숨긴다. */
export function prefOf(packages) {
  const p = packages && packages[0] && packages[0].preference;
  const planId = packages && packages[0] && packages[0].plan_id;
  return !MOCK && p && p.applied && planId ? { ...p, plan_id: planId } : null;
}

// ------------------------------------------------------------------ 패키지 목록: 한 줄 + 시트 + 다 별로예요
/** 순서가 바뀌었을 때만 한 줄. */
export function prefLineHTML(packages) {
  const p = prefOf(packages);
  if (!p || !p.order_changed) return '';
  return `<button type="button" class="pref-line" data-role="pref-why" aria-haspopup="dialog"><span>${esc(tt('지난 선택과 후기로 순서를 바꿨어요', 'Reordered using your past picks and reviews'))}</span><b>${esc(tt('왜?', 'Why?'))}</b></button>`;
}

const arrow = (up) => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">${up ? '<path d="M12 19V5M6 11l6-6 6 6"/>' : '<path d="M12 5v14M6 13l6 6 6-6"/>'}</svg>`;

function explainBody(d, packages) {
  const nameOf = (x) => { const own = (packages || []).find((q) => q.id === x.id); return own ? shortTitle(own) : x.title; };
  const feats = d.top_features || [];
  const shown = d.shown_order || [];
  const base = d.baseline_order || [];
  const taste = feats.length
    ? `<ul class="px-feat">${feats.map((f) => {
      const up = f.direction === 'like';
      return `<li class="${up ? 'up' : 'down'}"><span>${esc(f.label)}</span><b>${arrow(up)}${esc(up ? tt('좋아해요', 'Likes') : tt('덜 좋아해요', 'Likes less'))}</b></li>`;
    }).join('')}</ul>`
    : `<p class="px-none">${esc(tt('이 일행은 아직 쌓인 기록이 없어요. 고른 동선과 남긴 후기가 쌓이면 여기에 나타나요.', 'This party has no history yet. What you pick and review will show up here.'))}</p>`;
  const moved = (x) => (x.moved > 0 ? `<b class="up">${esc(tt(`${x.rank + x.moved}위에서 올라왔어요`, `up from #${x.rank + x.moved}`))}</b>` : x.moved < 0 ? `<b class="down">${esc(tt(`${x.rank + x.moved}위에서 내려갔어요`, `down from #${x.rank + x.moved}`))}</b>` : '');
  return `<section class="px-sec"><h3>${esc(tt('이 일행이 배운 취향', 'What this party has taught it'))}</h3>${taste}</section>
    <section class="px-sec"><h3>${esc(tt('엔진이 먼저 고른 순서', 'Engine order'))}</h3>
      <ol class="px-ord">${base.map((x) => `<li><i class="num">${x.rank}</i><span>${esc(nameOf(x))}</span></li>`).join('')}</ol></section>
    <section class="px-sec"><h3>${esc(tt('보여 드린 순서', 'Order shown'))}</h3>
      <ol class="px-ord">${shown.map((x) => `<li class="${x.moved ? 'mv' : ''}"><i class="num">${x.rank}</i><span>${esc(nameOf(x))}</span>${moved(x)}</li>`).join('')}</ol>
      ${d.explore_slot != null ? `<p class="px-note">${esc(tt('목록 한 자리는 새로운 곳을 알아보려고 섞어 둔 자리예요.', 'One slot is kept for trying something new.'))}</p>` : ''}</section>
    ${d.note ? `<p class="px-note">${esc(d.note)}</p>` : ''}`;
}

/** "왜?" 시트: 서버가 계산한 설명(GET /api/preference/explain)을 그대로 그린다. */
export async function openExplain(packages) {
  const p = prefOf(packages);
  if (!p) return;
  const dlg = openSheet({ title: tt('왜 이 순서인가요?', 'Why this order?'), body: '<div class="px" data-role="px"><span class="sk sk-line" style="width:60%" aria-hidden="true"></span></div>' });
  const box = dlg.querySelector('[data-role="px"]');
  const load = async () => {
    try {
      const d = await preferenceExplain(p.plan_id, getLang());
      if (!box.isConnected) return;
      if (!d || !d.enabled || !(d.shown_order || []).length) {
        box.innerHTML = `<p class="px-none">${esc(tt('이 목록의 기록을 찾지 못했어요. 동선을 다시 찾으면 보여 드려요.', 'No record for this list. Search again to see it.'))}</p>${d && d.note ? `<p class="px-note">${esc(d.note)}</p>` : ''}`;
        return;
      }
      box.innerHTML = explainBody(d, packages);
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

export function bindPref(root, packages) {
  root.querySelector('[data-role="pref-why"]')?.addEventListener('click', () => openExplain(packages));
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
      toast(tt('기록했어요.', 'Noted.'));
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
    };
    try {
      const res = await postReview(bookingId, stop, liked);
      if (res && res.recorded === false && res.reason === 'already_reviewed') finish('already');
      else finish('ok'); // model_unavailable / model_error: 후기는 받았고 모델 갱신만 못 한 경우라 화면에는 남긴 것으로 보인다
    } catch (ex) {
      li.querySelectorAll('button').forEach((x) => { x.disabled = false; });
      if (err) {
        err.textContent = ex && ex.code === 'not_visited' ? tt('체크인한 곳만 후기를 남길 수 있어요.', 'You can review places you checked in at.') : (ex && ex.message) || tt('후기를 남기지 못했어요. 다시 눌러 주세요.', 'Could not save. Try again.');
        err.hidden = false;
      }
    }
  });
}

