// "AI에게 바꿔 달라고 하기"(#641): 코스 고르기·코스 상세에서 말로 코스를 한 곳씩 고친다.
// PC 는 오른쪽 패널(코스 요약 아래)에 작은 대화창, 휴대폰은 단추 → 아래에서 올라오는 대화 시트.
// POST /api/plan/revise {plan_id, package_id, message, history, last_order, avoid_refs} -> {changed, plan_id, package, reply, changes, ...}
// 고친 코스는 새 plan_id 로 서버에 저장되어 예약이 그대로 쓴다. 되돌리기는 버전 스택(revise-state.js)에서 이전 코스를 꺼낸다.
import { tt } from './i18n.js';
import { api, MOCK } from './api.js';
import { getState, setState } from './state.js';
import { esc } from './format.js';
import * as RS from './revise-state.js';

const KEY = 'nchalo.revise.v1';
const FLASH_MS = 1800;
let ALL = null;
let sheet = null; // 열려 있는 휴대폰 시트 { el, stackId, rerender }
let busy = false;
let pending = null; // 화면을 새로 그리는 길(상세)에서 다시 그린 뒤 보여 줄 것 { flash, y }

const all = () => { if (!ALL) ALL = RS.loadAll(window.sessionStorage, KEY); return ALL; };
const persist = (stack) => { ALL = RS.saveAll(window.sessionStorage, KEY, { ...all(), [stack.id]: stack }); };
const wide = () => window.matchMedia('(min-width: 1024px)').matches;

/** 이 패키지가 속한 줄기의 스택(없으면 새로 만든다). */
function stackFor(pkg) {
  return RS.findStack(all(), pkg.id) || RS.createStack(pkg, pkg.plan_id);
}

/** 화면 틀에 넣는 자리. 목소리는 서버가 mock 이면 없다. */
export function reviseSlotHTML() {
  return MOCK ? '' : '<div class="rvs" data-role="revise"></div>';
}

const SEND = '<svg class="rvs-ic" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M5 12h13M13 6l6 6-6 6" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const AVA = (n) => `<span class="rvs-ava" aria-hidden="true"><img src="assets/mascot/${n}.svg" alt="" width="40" height="40"></span>`;

function logHTML(stack, pending) {
  const rows = stack.msgs.map((m) => (m.role === 'user'
    ? `<li class="rvs-me"><p class="rvs-mine">${esc(m.text)}</p></li>`
    : `<li class="rvs-ai">${AVA('malang-base')}<p class="rvs-say">${esc(m.text)}</p></li>`)).join('');
  const wait = pending ? `<li class="rvs-ai" data-role="wait">${AVA('malang-thinking')}<p class="rvs-say rvs-wait">${esc(tt('코스를 고치는 중이에요', 'Adjusting your course'))}</p></li>` : '';
  return rows + wait;
}

/** 대화창 하나(PC 패널 또는 시트 안)의 마크업. */
export function chatHTML(stack, pending = false) {
  const head = `<div class="rvs-head"><h2 class="rvs-h">${esc(tt('AI에게 바꿔 달라고 하기', 'Ask AI to change it'))}</h2>
    <button type="button" class="rvs-undo" data-role="undo"${RS.canUndo(stack) && !pending ? '' : ' disabled'}>${esc(tt('되돌리기', 'Undo'))}</button></div>`;
  const log = `<ol class="rvs-log" data-role="log" aria-live="polite"${stack.msgs.length || pending ? '' : ' hidden'}>${logHTML(stack, pending)}</ol>`;
  const form = `<form class="rvs-form" data-role="form" novalidate>
    <label class="sr-only" for="rvs-in">${esc(tt('어디를 바꿀까요?', 'What should change?'))}</label>
    <textarea id="rvs-in" rows="1" maxlength="300" placeholder="${esc(tt('어디를 바꿀까요?', 'What should change?'))}" data-role="input"${pending ? ' disabled' : ''}></textarea>
    <button type="submit" class="rvs-send" data-role="send" aria-label="${esc(tt('보내기', 'Send'))}"${pending ? ' disabled' : ''}>${SEND}</button></form>`;
  const eg = stack.msgs.length ? '' : `<p class="rvs-eg">${esc(tt('예) 2차는 카페로 · 좀 더 싸게 · 11시 전에 집에 가고 싶어', 'e.g. make stop 2 a cafe · cheaper · home by 11'))}</p>`;
  return head + log + form + eg;
}

function errorText(err) {
  if (err && (err.status === 404 || err.status === 410)) return tt('이 코스 목록이 만료됐어요. 코스를 다시 찾아 주세요.', 'This list has expired. Please search again.');
  if (err && err.status === 429) return tt('너무 빨리 요청하고 있어요. 잠시 뒤에 다시 말해 주세요.', 'Too many requests. Try again shortly.');
  return tt('지금은 코스를 바꾸지 못했어요. 잠시 뒤에 다시 말해 주세요.', 'Could not change the course right now. Please try again.');
}

/** 바뀐 정거장 줄을 잠깐 테두리로 보여 준다. */
export function flashStops(root, orders) {
  const els = [];
  (orders || []).forEach((o) => root.querySelectorAll(`[data-place="${o}"], [data-order="${o}"]`).forEach((el) => els.push(el)));
  els.forEach((el) => el.classList.add('rvs-flash'));
  const shown = els.find((el) => el.getBoundingClientRect().height > 0); // 접힌 쪽 복사본은 건너뛴다
  if (shown && !wide() && shown.scrollIntoView) { try { shown.scrollIntoView({ block: 'nearest' }); } catch (_) { /* 오래된 브라우저 */ } } // PC 는 대화창이 밀려나지 않게 움직이지 않는다
  setTimeout(() => els.forEach((el) => el.classList.remove('rvs-flash')), FLASH_MS);
}

/**
 * host 에 대화창을 그리고 묶는다. ctl = { pkg(): 지금 코스, apply(packages, {flash, pkg}): 화면 갱신 }
 * 상태는 모두 스택에 있어서 화면이 다시 그려져도(draw) 다시 묶으면 이어진다.
 */
function mountChat(host, ctl, stackId) {
  const get = () => (all()[stackId] || stackFor(ctl.pkg()));
  const render = (pending = false) => {
    const st = get();
    host.innerHTML = chatHTML(st, pending);
    const log = host.querySelector('[data-role="log"]');
    if (log) log.scrollTop = log.scrollHeight;
    bind();
  };
  const post = (stack, text) => api.post('/api/plan/revise', {
    plan_id: RS.current(stack).planId || RS.current(stack).pkg.plan_id,
    package_id: RS.current(stack).pkg.id, message: text, history: RS.historyForServer(stack),
    ...(RS.lastOrder(stack) ? { last_order: RS.lastOrder(stack) } : {}), avoid_refs: RS.avoidRefs(stack),
  });
  async function send(text) {
    const msg = String(text || '').trim();
    if (!msg || busy) return;
    const stack0 = get();
    if (!(RS.current(stack0).planId || RS.current(stack0).pkg.plan_id)) {
      persist(RS.addMsg(RS.addMsg(stack0, { role: 'user', text: msg }), { role: 'ai', text: tt('이 코스는 다시 찾은 뒤에 바꿀 수 있어요.', 'Please search again to change this course.') }));
      render();
      return;
    }
    busy = true;
    // 말풍선은 바로 보여 주고 답을 기다린다
    host.querySelector('[data-role="log"]').hidden = false;
    host.querySelector('[data-role="log"]').insertAdjacentHTML('beforeend', `<li class="rvs-me"><p class="rvs-mine">${esc(msg)}</p></li><li class="rvs-ai">${AVA('malang-thinking')}<p class="rvs-say rvs-wait">${esc(tt('코스를 고치는 중이에요', 'Adjusting your course'))}</p></li>`);
    host.querySelectorAll('[data-role="input"],[data-role="send"],[data-role="undo"]').forEach((e) => { e.disabled = true; });
    const lg = host.querySelector('[data-role="log"]');
    lg.scrollTop = lg.scrollHeight;
    try {
      const res0 = await post(stack0, msg);
      const res = (res0 && res0.data) || res0 || {};
      const { stack, changed, flash } = RS.applyReply(stack0, res, msg);
      persist(stack);
      busy = false;
      if (changed) commit(stack, flash);
      else render();
    } catch (err) {
      busy = false;
      persist(RS.addMsg(RS.addMsg(stack0, { role: 'user', text: msg }), { role: 'ai', text: errorText(err) }));
      render();
    }
  }
  function commit(stack, flash) {
    const cur = RS.current(stack);
    const old = ctl.pkg();
    const next = { ...cur.pkg, plan_id: cur.planId || cur.pkg.plan_id, preference: old.preference != null ? old.preference : cur.pkg.preference };
    const pkgs = RS.replaceIn(getState().packages, old.id, next);
    setState({ packages: pkgs });
    ctl.apply(pkgs, { flash, pkg: next });
  }
  function undoOnce() {
    if (busy) return;
    const stack0 = get();
    if (!RS.canUndo(stack0)) return;
    const { stack: s1, version } = RS.undo(stack0);
    const stack = RS.addMsg(s1, { role: 'ai', text: tt('이전 코스로 되돌렸어요.', 'Went back to the previous course.') });
    persist(stack);
    const old = ctl.pkg();
    const prev = { ...version.pkg, plan_id: version.planId || version.pkg.plan_id, preference: old.preference != null ? old.preference : version.pkg.preference };
    const pkgs = RS.replaceIn(getState().packages, old.id, prev);
    setState({ packages: pkgs });
    ctl.apply(pkgs, { flash: [], pkg: prev });
  }
  function bind() {
    const form = host.querySelector('[data-role="form"]');
    const input = host.querySelector('[data-role="input"]');
    const grow = () => { input.style.height = 'auto'; input.style.height = `${Math.min(input.scrollHeight, 96)}px`; };
    input.addEventListener('input', grow);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
    form.addEventListener('submit', (e) => { e.preventDefault(); const v = input.value; input.value = ''; grow(); send(v); });
    host.querySelector('[data-role="undo"]').addEventListener('click', undoOnce);
  }
  render();
  return { rerender: render };
}

/**
 * 화면을 그린 뒤 부른다. root 안의 [data-role="revise"] 자리에 PC 는 대화창, 휴대폰은 단추를 둔다.
 * ctl = { pkg(): 지금 보는 코스, apply(packages, {flash, pkg}): 코스가 바뀐 뒤 화면을 다시 그리는 함수 }
 */
export function bindRevise(root, ctl) {
  const host = root.querySelector('[data-role="revise"]');
  const pkg = ctl.pkg();
  if (pending) { const p = pending; pending = null; window.scrollTo(0, p.y); setTimeout(() => flashStops(root, p.flash), 50); }
  if (sheet && (!pkg || RS.findStack(all(), pkg.id) == null || RS.findStack(all(), pkg.id).id !== sheet.stackId)) closeSheet();
  if (!host || !pkg) return;
  const stack = stackFor(pkg);
  if (!all()[stack.id]) persist(stack);
  if (wide()) {
    mountChat(host, ctl, stack.id);
    return;
  }
  host.innerHTML = `<button type="button" class="rvs-open" data-role="revise-open">${esc(tt('AI에게 바꿔 달라고 하기', 'Ask AI to change it'))}</button>`;
  host.querySelector('[data-role="revise-open"]').addEventListener('click', () => openSheet(ctl, stack.id));
  if (sheet) sheet.chat = mountChat(sheet.body, ctl, sheet.stackId); // 코스가 바뀐 뒤 다시 그려도 시트는 열어 둔다
}

function closeSheet() {
  if (!sheet) return;
  sheet.el.remove();
  document.removeEventListener('keydown', sheet.onKey);
  const back = sheet.opener;
  sheet = null;
  if (back && back.isConnected) back.focus({ preventScroll: true });
}

function openSheet(ctl, stackId) {
  if (sheet) return;
  const el = document.createElement('div');
  el.className = 'rvs-sheet';
  el.setAttribute('role', 'dialog');
  el.setAttribute('aria-label', tt('AI에게 바꿔 달라고 하기', 'Ask AI to change it'));
  el.innerHTML = `<button type="button" class="rvs-x" data-role="revise-close" aria-label="${esc(tt('닫기', 'Close'))}"><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" fill="none"/></svg></button><div class="rvs rvs-in-sheet" data-role="sheet-body"></div>`;
  document.body.appendChild(el);
  const body = el.querySelector('[data-role="sheet-body"]');
  const onKey = (e) => { if (e.key === 'Escape') closeSheet(); };
  document.addEventListener('keydown', onKey);
  sheet = { el, body, stackId, onKey, opener: document.activeElement, chat: null };
  el.querySelector('[data-role="revise-close"]').addEventListener('click', closeSheet);
  sheet.chat = mountChat(body, ctl, stackId);
  body.querySelector('[data-role="input"]')?.focus({ preventScroll: true });
}

/** 상세처럼 주소를 바꿔 화면을 통째로 다시 그리는 쪽: 다시 그린 뒤 스크롤 자리를 되찾고 바뀐 줄을 보여 준다. */
export function queueFlash(flash, y) { pending = { flash: flash || [], y: y || 0 }; }

/** 화면을 떠날 때 시트를 닫는다. 같은 화면이 바로 다시 그려지는 경우(자리가 다시 생김)에는 열어 둔다. */
export function disposeRevise() { busy = false; setTimeout(() => { if (!document.querySelector('[data-role="revise"]')) closeSheet(); }, 0); }
