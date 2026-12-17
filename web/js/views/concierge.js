// AI 상담 = 홈 밤 남색 판에서 시작하는 하나의 대화(아래 탭 "AI 상담"도 같은 상태).
// POST /api/concierge {messages, area, lang, event_id} -> {reply, packages?, request?, plan_id?, tool_calls, model, fallback}.
// 서버는 동선에 필요한 조건(공연 여부·인원·1인 예산·시간·귀가지·취향, 날씨가 나쁘면 실내 여부, 자차면 음주)을 하나씩 묻는다(#224).
// 응답에 ask가 있으면(또는 request가 없으면) 보통 AI 답으로 그리고 카드는 띄우지 않는다.
// 조건이 다 모여 request·packages가 오면 대화 안에 확인 카드를 띄운다. "이 조건으로 확정"(또는 "확정"·"이걸로 해줘"를 입력)하면
// 받은 패키지(plan_id)를 그대로 쓰거나 /api/plan으로 계산해 #/packages로 간다.
// /api/concierge 자체가 실패(네트워크 오류·25초 초과)했을 때만 지금까지의 말을 /api/parse로 읽는다. 빠진 조건이 있으면
// 같은 질문 목록(ASK_Q, server/slots.py와 같은 문장)으로 다음 질문을 하고, 다 있으면 카드를 띄운다.
import { t, tt, getLang } from '../i18n.js';
import { api, hasEndpoint } from '../api.js';
import { getState, setState } from '../state.js';
import { esc, won, wonHTML } from '../format.js';
import { errorBlock, ICON, rideSummary, spanText } from '../ui.js';
import { shortTitle } from './packages.js';
import { stages, enter } from '../motion.js';
import { DEFAULT_FORM, conditionRows, formFromRequest, isConfirmPhrase, openConditions, requestFromForm, showIntent } from '../conditions.js';

const AI_TIMEOUT_MS = 25000; // 실제 AI가 도구를 여러 번 부르면 8초를 넘기기 쉽다. 기다리는 동안 '입력 중' 표시가 계속 보인다

// 서버가 답하지 못할 때 화면이 직접 묻는 질문(server/slots.py QUESTIONS와 같은 문장, 같은 순서)
const ASK_ORDER = ['show', 'party', 'budget', 'time', 'home', 'prefs'];
const ASK_Q = {
  show: ["오늘 공연이나 경기를 보고 나서 노시나요, 아니면 공연 없이 노시나요? '잠실 콘서트 끝나고', '야구 보고 나서', '공연 없이 퇴근 후'처럼 말씀해 주세요.",
    "Are you going out after a show or game tonight, or with no show? For example 'after the concert in Jamsil', 'after the baseball game' or 'no show, after work'."],
  party: ["몇 분이서 가시나요? '혼자', '둘이', '4명'처럼 알려 주세요.", "How many of you are going? For example 'just me', 'two of us' or '4 people'."],
  budget: ["1인 예산은 어느 정도로 잡을까요? '3만 원', '5만 원', '10만 원'처럼 알려 주세요.",
    "What budget per person should I plan for? For example '30,000 won', '50,000 won' or '100,000 won'."],
  time: ["몇 시에 시작해서 얼마나 노실 건가요? '8시부터 3시간', '10시부터 2시간', '9시 반부터 4시간'처럼 알려 주세요.",
    "When do you want to start, and for how long? For example 'from 8 for 3 hours', 'from 10 for 2 hours' or 'from 9:30 for 4 hours'."],
  home: ["끝나고 어디로, 어떻게 돌아가시나요? 막차 시간을 맞추는 데 필요해요. '마곡, 대중교통', '홍대, 택시', '자차'처럼 알려 주세요.",
    "Where are you heading home afterwards, and how? I need it to time the last train. For example 'Magok by subway', 'Hongdae by taxi' or 'I drove'."],
  prefs: ["마지막으로 취향을 알려 주세요. 먹고 싶은 것, 분위기, 못 먹는 것을 '고기에 술 한잔', '조용한 카페', '매운 건 못 먹어요'처럼 말씀해 주세요.",
    "Last one: what are you in the mood for? Food, atmosphere or anything you can't eat, for example 'barbecue and a drink', 'a quiet cafe' or 'nothing spicy'."],
};

const SUGGEST = [
  'KSPO DOME 콘서트 끝나고 둘이서, 1인 5만원, 마곡 귀가', // no date: lands on today's demo event (#59)
  '공연은 안 보고 그냥 놀러 왔어요. 둘이서 1인 3만원',
  '잠실역 막차 몇 시야?',
];
const SUGGEST_EN = [
  'Two of us after the KSPO DOME concert, 50,000 won each, home to Magok',
  'No show tonight, just out for fun. Two of us, 30,000 won each',
  'When is the last train from Jamsil?',
];

function pkgCard(p, msgIndex) {
  const saving = (p.price && Number(p.price.saving)) || 0;
  return `<li class="chat-pkg">
    <a href="#/package/${encodeURIComponent(p.id)}" data-open="${esc(p.id)}" data-msg="${msgIndex}">
      <span class="cp-top"><span class="cp-title">${esc(shortTitle(p))}</span>${ICON.chevR}</span>
      <span class="cp-price"><b class="num">${wonHTML(p.price.package_total)}</b><s class="num"><span class="sr-only">${esc(t('pkg.list'))} </span>${esc(won(p.price.list_total))}</s>${saving > 0 ? `<span class="cp-save num">${esc(tt(`${won(saving)} 아껴요`, `${won(saving)} less`))}</span>` : ''}</span>
      <span class="cp-ride">${esc([spanText(p), rideSummary(p.ride_home)].filter(Boolean).join(' · '))}</span>
    </a></li>`;
}

/** Reply text as paragraphs. When cards show the packages, list lines that repeat them ("1) … 원") are dropped. */
function replyLines(text, hasCards) {
  const lines = String(text || '').split('\n').map((x) => x.trim()).filter(Boolean);
  if (!hasCards) return lines;
  const kept = lines.filter((x) => !(/^(?:\d[).]|[-•])\s/.test(x) && /(원|KRW|₩)/.test(x)));
  return kept.length ? kept : lines;
}

/** 패키지를 다시 계산하지 않고 AI가 이미 계산한 것을 쓸 수 있나: 조건을 고치지 않았고, plan_id가 있고, 공연 여부가 같을 때. */
function canReuse(meta) {
  const r = meta.request || {};
  return !meta.edited && (meta.packages || []).length > 0 && !!meta.plan_id && r.mode === meta.form.mode
    && (meta.form.mode !== 'event' || !r.event_id || !meta.form.event_id || r.event_id === meta.form.event_id);
}

function confirmHTML(m, i, events) {
  const meta = m.meta;
  const rows = conditionRows(meta.form, meta.request, { events, packages: canReuse(meta) ? meta.packages : null });
  return `<li class="msg msg-confirm"><section class="confirm" aria-labelledby="cf-h-${i}">
    <h3 class="cf-h" id="cf-h-${i}">${esc(tt('이 조건으로 동선을 만들까요?', 'Plan with these details?'))}</h3>
    <dl class="cf-rows">${rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>
    <div class="cf-acts">
      <button type="button" class="btn btn-primary btn-cta" data-confirm="${i}">${esc(tt('이 조건으로 확정', 'Confirm these details'))}</button>
      <button type="button" class="btn btn-secondary" data-edit="${i}" aria-haspopup="dialog">${esc(tt('조건 고치기', 'Edit details'))}</button>
    </div>
    <p class="cf-status" role="status" aria-live="polite" data-cf-status="${i}"></p>
  </section></li>`;
}

function messageHTML(m, i) {
  if (m.role === 'user') {
    return `<li class="msg msg-user"><p class="sr-only">${esc(tt('내 메시지', 'You said'))}</p><div class="bubble">${esc(m.content)}</div></li>`;
  }
  const meta = m.meta || {};
  const pkgs = meta.packages || [];
  return `<li class="msg msg-ai">
    <p class="sr-only">${esc(tt('AI 답변', 'AI reply'))}</p>
    <div class="bubble">
      ${meta.fallback ? `<p class="msg-meta"><span class="msg-rule" title="${esc(tt('계산 엔진으로 답했어요', 'Answered by the calculation engine'))}">${esc(t('chat.fallback'))}</span></p>` : ''}
      <div class="reply">${replyLines(m.content, pkgs.length > 0).map((x) => `<p>${esc(x)}</p>`).join('')}</div>
      ${pkgs.length ? `<ol class="chat-pkgs" aria-label="${esc(tt('추천 패키지', 'Suggested packages'))}">${pkgs.slice(0, 3).map((p) => pkgCard(p, i)).join('')}</ol>` : ''}
    </div></li>`;
}

const withTimeout = (p, ms) => Promise.race([p, new Promise((_, no) => setTimeout(() => no(Object.assign(new Error('timeout'), { kind: 'timeout' })), ms))]);

export async function render(root) {
  const en = getLang() === 'en';
  const st = getState();
  let chat = Array.isArray(st.chat) ? st.chat.slice() : [];
  let busy = false;
  let events = [];
  const eventsReady = api.events('jamsil').then((xs) => { events = xs || []; }).catch(() => { events = []; });

  const kbd = !window.matchMedia || matchMedia('(hover: hover) and (pointer: fine)').matches; // 휴대폰에는 Shift 키가 없다
  root.innerHTML = `
    <div class="chat">
      <header class="chat-head">
        <h1 class="scr-h">${esc(t('chat.title'))}</h1>
        <button type="button" class="btn-text" data-role="reset">${esc(t('chat.reset'))}</button>
      </header>
      <ol class="chat-log" data-role="log" aria-label="${esc(tt('대화', 'Conversation'))}"></ol>
      <p class="sr-only" data-role="live" aria-live="polite"></p>
      <ul class="line-list chat-suggest" data-role="suggest" aria-label="${esc(tt('이렇게 물어볼 수 있어요', 'You can ask'))}">
        ${(en ? SUGGEST_EN : SUGGEST).map((s, i) => `<li><button type="button" class="line-row" data-suggest="${i}"><span class="lr-t">${esc(s)}</span>${ICON.chevR}</button></li>`).join('')}
      </ul>
      <form class="composer" data-role="form" novalidate>
        <label class="sr-only" for="chat-in">${esc(t('chat.inputLabel'))}</label>
        <textarea id="chat-in" rows="1" maxlength="600" placeholder="${esc(tt('AI에게 말해 보세요', 'Talk to the AI'))}" enterkeyhint="send"${kbd ? ' aria-describedby="chat-hint"' : ''}></textarea>
        <button type="submit" class="btn btn-primary send" data-role="send" aria-label="${esc(t('chat.send'))}">${ICON.send}</button>
        ${kbd ? `<p class="sr-only" id="chat-hint">${esc(tt('Enter로 보내고 Shift+Enter로 줄을 바꿔요.', 'Enter sends, Shift+Enter adds a line.'))}</p>` : ''}
      </form>
      <div class="chat-err" data-role="err" aria-live="assertive"></div>
    </div>`;

  const $ = (s) => root.querySelector(s);
  const log = $('[data-role="log"]');
  const input = $('#chat-in');
  const errEl = $('[data-role="err"]');
  const live = (s) => { const el = $('[data-role="live"]'); if (el) el.textContent = s; };

  const welcome = { role: 'assistant', content: tt(
    '오늘 밤 계획을 편하게 말해 주세요. 인원, 1인 예산, 시간, 귀가 동네를 알려 주시면 조건을 정리해 드려요. 공연 없이 놀러 오셨어도 괜찮아요.',
    'Tell me about tonight: group size, budget per person, hours and where you head home. I will sum up the details. No show tonight is fine too.',
  ), meta: {} };

  // 확인 카드는 가장 최근에 조건을 알아들은 AI 답 하나에만 붙는다
  const confirmIdx = () => { for (let i = chat.length - 1; i >= 0; i -= 1) if (chat[i].role === 'assistant' && chat[i].meta && chat[i].meta.form) return i; return -1; };
  const userText = () => chat.filter((m) => m.role === 'user' && !isConfirmPhrase(m.content)).map((m) => m.content).join('\n');

  function draw() {
    const ci = confirmIdx();
    log.innerHTML = [welcome, ...chat].map((m, k) => messageHTML(m, k - 1) + (k - 1 === ci && ci >= 0 ? confirmHTML(m, ci, events) : '')).join('');
    $('[data-role="suggest"]').hidden = chat.length > 0;
  }
  eventsReady.then(() => { if (confirmIdx() >= 0) draw(); });

  function persist() {
    const chatPackages = {};
    chat.forEach((m, i) => { if (m.meta && m.meta.packages) chatPackages[i] = m.meta.packages; });
    setState({ chat, chatPackages });
  }

  function scrollEnd() {
    const last = log.lastElementChild;
    if (last) last.scrollIntoView({ block: 'end', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }

  /** 읽은 요청 → 카드용 조건. 공연 여부는 대화에서 말한 것 > 러닝·외국인 요청 > 홈에서 고른 것 순서로 정한다. */
  function resolveForm(req) {
    const home = { ...DEFAULT_FORM, ...(getState().form || {}) };
    const form = formFromRequest(req, home);
    let said = null;
    chat.forEach((m) => { if (m.role === 'user') said = showIntent(m.content) || said; });
    form.mode = said || (['running', 'foreign'].includes(req && req.mode) ? req.mode : home.mode);
    if (form.mode === 'event') form.event_id = home.event_id || (req && req.event_id) || null;
    else form.event_id = null;
    if (said && said !== home.mode) setState({ form: { ...home, mode: form.mode, event_id: form.mode === 'event' ? form.event_id : home.event_id } }); // 홈 위 줄도 같이 바뀐다
    return form;
  }

  async function askAI() {
    if (!(await hasEndpoint('/api/concierge'))) return null;
    const messages = chat.map((m) => ({ role: m.role === 'assistant' ? 'assistant' : 'user', content: m.content })).slice(-12);
    const f = getState().form || {};
    let said = null;
    chat.forEach((m) => { if (m.role === 'user') said = showIntent(m.content) || said; });
    const daily = (said || f.mode) === 'daily';
    return withTimeout(api.post('/api/concierge', { messages, area: 'jamsil', lang: getLang(), event_id: !daily && f.event_id ? f.event_id : null }), AI_TIMEOUT_MS);
  }

  /** 서버가 답하지 못했을 때: /api/parse 결과와 지금까지 답한 질문으로 다음에 물을 조건을 고른다. 다 있으면 null. */
  function localAsk(parsed) {
    const m = (parsed && parsed.parsed && parsed.parsed.matched) || {};
    const f = getState().form || {};
    let said = null;
    chat.forEach((c) => { if (c.role === 'user') said = showIntent(c.content) || said; });
    const answered = new Set();
    chat.forEach((c, i) => {
      const s = c.role === 'assistant' && c.meta && c.meta.ask && c.meta.ask.slot;
      if (s && chat[i + 1] && chat[i + 1].role === 'user') answered.add(s);
    });
    const event = said === 'event' || m.mode === 'event' || (!said && f.mode === 'event' && !!f.event_id);
    const has = {
      show: !!(said || m.mode || (f.mode === 'event' && f.event_id)), party: !!m.party_size, budget: !!m.budget_per_person,
      time: !!m.duration_min && (!!m.time || event), home: !!m.home, prefs: !!m.prefs,
    };
    const slot = ASK_ORDER.find((k) => !has[k] && !answered.has(k));
    return slot ? { slot, question: tt(...ASK_Q[slot]) } : null;
  }

  async function send(text) {
    const content = String(text || '').trim();
    if (!content || busy) return;
    errEl.innerHTML = '';
    const ci = confirmIdx();
    if (ci >= 0 && isConfirmPhrase(content)) { // "확정" 같은 말은 AI를 거치지 않고 확정 단추와 같게
      chat.push({ role: 'user', content });
      persist();
      draw();
      confirm(ci);
      return;
    }
    busy = true;
    chat.push({ role: 'user', content });
    draw();
    const pending = document.createElement('li');
    pending.className = 'msg msg-ai pending';
    pending.innerHTML = `<div class="bubble"><p class="typing"><span class="sr-only">${esc(t('chat.sending'))}</span><span class="sk sk-line" style="width:62%" aria-hidden="true"></span><span class="sk sk-line" style="width:40%" aria-hidden="true"></span></p>
      <p class="pend-s" aria-hidden="true">${esc(tt('답을 만드는 중이에요', 'Writing your answer'))}<span data-role="stage"></span></p></div>`;
    log.appendChild(pending);
    const stopStages = stages(pending.querySelector('[data-role="stage"]'), [tt('조건 읽는 중', 'Reading your conditions'), tt('동선 계산 중', 'Calculating routes'), tt('가격 맞추는 중', 'Fitting prices')]);
    scrollEnd();
    const sendBtn = $('[data-role="send"]');
    sendBtn.disabled = true;
    live(t('chat.sending'));
    try {
      let res = null;
      try { res = await askAI(); } catch (_) { res = null; } // 실패·8초 초과는 아래 문장 읽기로
      let msg;
      if (res && res.reply) {
        // 서버가 답했다(AI든 규칙 기반이든). 아직 묻는 중(ask)이면 카드 없이 보통 답으로 그린다
        const planned = !res.ask && !!(res.request || (res.packages && res.packages.length));
        const req = planned ? (res.request || {}) : null;
        msg = { role: 'assistant', content: res.reply, meta: { packages: planned ? res.packages || null : null, plan_id: res.plan_id || null, tool_calls: res.tool_calls || [], model: res.model || null, fallback: !!res.fallback, request: req, ask: res.ask || null, form: req ? resolveForm(req) : null } };
      } else {
        // 서버 실패(네트워크 오류·시간 초과): 지금까지 한 말 전체를 /api/parse로 읽어 빠진 조건은 같은 질문으로 묻고, 다 있으면 카드
        const parsed = await api.post('/api/parse', { text: userText() });
        const ask = localAsk(parsed);
        msg = ask ? { role: 'assistant', content: ask.question, meta: { packages: null, tool_calls: [], model: null, fallback: true, request: null, ask, form: null } }
          : { role: 'assistant',
            content: tt('AI 답이 늦어 말씀을 바로 읽었어요. 아래 조건이 맞으면 확정해 주세요.', 'The AI was slow, so I read your message directly. Confirm below if it looks right.'),
            meta: { packages: null, tool_calls: [], model: null, fallback: true, request: parsed || {}, form: resolveForm(parsed || {}) } };
      }
      pending.remove();
      chat.push(msg);
      persist();
      await Promise.race([eventsReady, new Promise((ok) => setTimeout(ok, 1500))]);
      draw();
      scrollEnd();
      const card = log.querySelector('.msg-confirm');
      if (card && msg.meta.form) enter(card);
      live(`${tt('AI 답변', 'AI reply')}: ${String(msg.content || '').split('\n')[0].slice(0, 200)}${msg.meta.form ? tt(' 확인할 조건이 아래에 있어요.', ' Details to confirm are below.') : ''}`);
    } catch (err) {
      pending.remove();
      chat.pop();
      input.value = content;
      draw();
      errorBlock(errEl, err, () => { input.value = ''; send(content); });
    } finally {
      stopStages();
      busy = false;
      sendBtn.disabled = false;
    }
  }

  async function confirm(i) {
    const m = chat[i];
    if (!m || !m.meta || !m.meta.form || busy) return;
    busy = true;
    const meta = m.meta;
    const statusEl = log.querySelector(`[data-cf-status="${i}"]`);
    const btns = log.querySelectorAll(`[data-confirm="${i}"], [data-edit="${i}"]`);
    btns.forEach((b) => { b.disabled = true; });
    const stop = stages(statusEl, [tt('동선 계산 중', 'Calculating routes'), tt('가격 맞추는 중', 'Fitting prices')]);
    try {
      let packages;
      let request;
      if (canReuse(meta)) { // AI가 이미 계산한 패키지를 바로 쓴다(예약에 필요한 plan_id를 붙여서)
        packages = meta.packages.map((p) => ({ ...p, plan_id: p.plan_id || meta.plan_id }));
        request = meta.request;
      } else {
        await eventsReady;
        const req = requestFromForm(meta.form, events, meta.request || {});
        const res = await api.post('/api/plan', req);
        packages = (res && res.packages) || [];
        request = (res && res.request) || req;
      }
      setState({ request, packages, text: userText().replace(/\n/g, ' '), form: { ...meta.form }, gender: meta.form.gender || null });
      location.hash = '#/packages';
    } catch (err) {
      if (statusEl) statusEl.textContent = '';
      errorBlock(errEl, err, () => confirm(i));
    } finally {
      stop();
      busy = false;
      btns.forEach((b) => { if (b.isConnected) b.disabled = false; });
    }
  }

  draw();
  if (chat.length) scrollEnd();

  // opening a package from the chat makes its plan the current one, so back/compare work
  log.addEventListener('click', async (e) => {
    const c = e.target.closest('[data-confirm]');
    if (c) { confirm(Number(c.dataset.confirm)); return; }
    const ed = e.target.closest('[data-edit]');
    if (ed) {
      const i = Number(ed.dataset.edit);
      const meta = chat[i] && chat[i].meta;
      if (!meta || !meta.form) return;
      await eventsReady;
      const form = { ...meta.form, prefs: [...(meta.form.prefs || [])] };
      openConditions({ form, events, onClose: (f) => {
        meta.form = f; meta.edited = true;
        persist(); draw();
        log.querySelector(`[data-confirm="${i}"]`)?.focus({ preventScroll: true });
      } });
      return;
    }
    const a = e.target.closest('[data-open]');
    if (!a) return;
    const m = chat[Number(a.dataset.msg)];
    if (m && m.meta && m.meta.packages) setState({ packages: m.meta.packages.map((p) => ({ ...p, plan_id: p.plan_id || m.meta.plan_id || null })), request: m.meta.request || getState().request });
  });

  $('[data-role="form"]').addEventListener('submit', (e) => {
    e.preventDefault();
    const v = input.value;
    input.value = '';
    autoSize();
    send(v);
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('[data-role="form"]').requestSubmit(); }
  });
  const autoSize = () => { input.style.height = 'auto'; input.style.height = `${Math.min(160, input.scrollHeight)}px`; };
  input.addEventListener('input', autoSize);
  root.querySelectorAll('[data-suggest]').forEach((b) => b.addEventListener('click', () => send((en ? SUGGEST_EN : SUGGEST)[Number(b.dataset.suggest)])));
  $('[data-role="reset"]').addEventListener('click', () => { chat = []; persist(); draw(); input.focus(); });

  // 홈 밤 남색 판에서 보낸 첫 말: 바로 보낸다
  const first = st.pendingAsk;
  if (first) { setState({ pendingAsk: null }); send(first); }
}
