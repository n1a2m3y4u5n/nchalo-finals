// AI 상담 = 홈 밤 남색 판에서 시작하는 하나의 대화(아래 탭 "AI 상담"도 같은 상태).
// POST /api/concierge {messages, area, lang, event_id} -> {reply, packages?, request?, plan_id?, tool_calls, model, fallback}.
// AI가 계획할 만큼 알아들으면(request·packages가 오면) 대화 안에 확인 카드를 띄운다: 공연 여부·인원·1인 예산·시간·귀가지·취향,
// "이 조건으로 확정"(또는 "확정"·"이걸로 해줘"를 입력)하면 받은 패키지(plan_id)를 그대로 쓰거나 /api/plan으로 계산해 #/packages로 간다.
// /api/concierge가 실패·8초 초과·규칙 기반(fallback)이면 지금까지의 말을 /api/parse로 읽어 같은 카드를 띄운다(언제나 패키지까지 갈 수 있게).
import { t, tt, getLang } from '../i18n.js';
import { api, hasEndpoint } from '../api.js';
import { getState, setState } from '../state.js';
import { esc, won, wonHTML } from '../format.js';
import { errorBlock, ICON, rideSummary, spanText } from '../ui.js';
import { shortTitle } from './packages.js';
import { stages, enter } from '../motion.js';
import { DEFAULT_FORM, conditionRows, formFromRequest, isConfirmPhrase, openConditions, requestFromForm } from '../conditions.js';

const AI_TIMEOUT_MS = 8000;

const SUGGEST = [
  'KSPO DOME 콘서트 끝나고 둘이서, 1인 5만원, 마곡 귀가', // no date: lands on today's demo event (#59)
  '오늘 밤 석촌호수 5km 러닝, 끝나고 가볍게 먹을 곳',
  '잠실역 막차 몇 시야?',
];
const SUGGEST_EN = [
  'Two of us after the KSPO DOME concert, 50,000 won each, home to Magok',
  'A 5 km run around Seokchon Lake tonight, then a light bite',
  'When is the last train from Jamsil?',
];

const TOOL_LABEL = {
  parse_request: ['문장 해석', 'Read the request'],
  plan_packages: ['패키지 계산', 'Plan packages'],
  forecast_congestion: ['혼잡 예측', 'Crowd forecast'],
  run_course: ['러닝 코스', 'Running course'],
  list_alleys: ['골목 찾기', 'Find alleys'],
  list_events: ['행사 찾기', 'Find events'],
  simulate_dispersion: ['분산 시뮬레이션', 'Dispersion simulation'],
  get_weather: ['날씨', 'Weather'],
  subway_arrivals: ['지하철 도착·막차', 'Trains & last train'],
};
const toolName = (n) => { const l = TOOL_LABEL[n]; return l ? (getLang() === 'en' ? l[1] : l[0]) : n; };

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
  const rows = conditionRows(meta.form, meta.request);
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
  const tools = meta.tool_calls || [];
  const pkgs = meta.packages || [];
  return `<li class="msg msg-ai">
    <p class="sr-only">${esc(tt('AI 답변', 'AI reply'))}</p>
    <div class="bubble">
      ${meta.fallback ? `<p class="msg-meta"><span class="msg-rule" title="${esc(tt('계산 엔진으로 답했어요', 'Answered by the calculation engine'))}">${esc(t('chat.fallback'))}</span></p>` : ''}
      <div class="reply">${replyLines(m.content, pkgs.length > 0).map((x) => `<p>${esc(x)}</p>`).join('')}</div>
      ${pkgs.length ? `<ol class="chat-pkgs" aria-label="${esc(tt('추천 패키지', 'Suggested packages'))}">${pkgs.slice(0, 3).map((p) => pkgCard(p, i)).join('')}</ol>` : ''}
      ${tools.length || meta.model ? `<details class="tools"><summary>${esc(tools.length ? tt(`도구 ${tools.length}개 사용`, `${tools.length} tools used`) : tt('답변 정보', 'About this reply'))}${ICON.chevD}</summary>
        <ol>${tools.map((c) => `<li><b>${esc(toolName(c.name))}</b><code>${esc(c.name)}</code>${c.input_summary ? `<span class="ti">${esc(c.input_summary)}</span>` : ''}${c.ms != null ? `<span class="tm num">${esc(String(Math.round(c.ms)))}ms</span>` : ''}${c.ok === false ? `<span class="tm">${esc(tt('실패', 'failed'))}</span>` : ''}</li>`).join('')}${meta.model && !meta.fallback ? `<li><span>${esc(tt('모델', 'Model'))}</span><code>${esc(meta.model)}</code></li>` : ''}</ol></details>` : ''}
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
    '오늘 밤 계획을 편하게 말해 주세요. 인원, 1인 예산, 시간, 귀가 동네를 알려 주시면 조건을 정리해 드려요.',
    'Tell me about tonight: group size, budget per person, hours and where you head home. I will sum up the details.',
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

  /** 읽은 요청 → 카드용 조건. 어느 공연인지는 홈 "내 공연 줄"에서 고른 것을 쓴다. */
  function resolveForm(req) {
    const home = { ...DEFAULT_FORM, ...(getState().form || {}) };
    const form = formFromRequest(req, home);
    if (form.mode === 'event') form.event_id = home.event_id || (req && req.event_id) || null;
    return form;
  }

  async function askAI() {
    if (!(await hasEndpoint('/api/concierge'))) return null;
    const messages = chat.map((m) => ({ role: m.role === 'assistant' ? 'assistant' : 'user', content: m.content })).slice(-12);
    const f = getState().form || {};
    return withTimeout(api.post('/api/concierge', { messages, area: 'jamsil', lang: getLang(), event_id: f.event_id || null }), AI_TIMEOUT_MS);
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
      if (res && !res.fallback && res.reply) {
        const req = res.request || (res.packages && res.packages.length ? {} : null);
        msg = { role: 'assistant', content: res.reply, meta: { packages: res.packages || null, plan_id: res.plan_id || null, tool_calls: res.tool_calls || [], model: res.model || null, fallback: false, request: res.request || null, form: req ? resolveForm(req) : null } };
      } else {
        // 대체: 지금까지 한 말 전체를 /api/parse로 읽어 같은 확인 카드를 띄운다(엔진 규칙 답은 마지막 말만 읽으므로 쓰지 않는다)
        let parsed = null;
        try { parsed = await api.post('/api/parse', { text: userText() }); } catch (e) { if (!res) throw e; }
        const req = parsed || res.request || {};
        msg = { role: 'assistant',
          content: res ? tt('말씀을 이렇게 이해했어요. 아래 조건이 맞으면 확정해 주세요.', 'Here is what I understood. Confirm below if it looks right.')
            : tt('AI 답이 늦어 말씀을 바로 읽었어요. 아래 조건이 맞으면 확정해 주세요.', 'The AI was slow, so I read your message directly. Confirm below if it looks right.'),
          meta: { packages: null, tool_calls: (res && res.tool_calls) || [], model: null, fallback: true, request: req, form: resolveForm(req) } };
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
