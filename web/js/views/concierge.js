// AI 컨시어지: POST /api/concierge {messages, area, lang} -> {reply, packages?, tool_calls, model, fallback}.
// Replies render as plain text with line breaks, packages as compact inline cards that open the detail
// screen, a quiet "도구 사용" trace, and a plain "규칙 기반 응답" line when the server answered without the model.
// A안 (#81): title without a grey line, suggestions as a line list, packages as selection-style tiles.
import { t, tt, getLang } from '../i18n.js';
import { api, hasEndpoint } from '../api.js';
import { getState, setState } from '../state.js';
import { esc, won, wonHTML } from '../format.js';
import { errorBlock, ICON, rideSummary, spanText } from '../ui.js';
import { shortTitle } from './packages.js';
import { stages, enter } from '../motion.js';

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

export async function render(root) {
  const en = getLang() === 'en';
  const st = getState();
  let chat = Array.isArray(st.chat) ? st.chat.slice() : [];
  let busy = false;

  const kbd = !window.matchMedia || matchMedia('(hover: hover) and (pointer: fine)').matches; // 휴대폰에는 Shift 키가 없다
  root.innerHTML = `
    <div class="chat">
      <header class="chat-head">
        <h1 class="scr-h">${esc(t('chat.title'))}</h1>
        <button type="button" class="btn-text" data-role="reset">${esc(t('chat.reset'))}</button>
      </header>
      <div data-role="avail"></div>
      <ol class="chat-log" data-role="log" aria-label="${esc(tt('대화', 'Conversation'))}"></ol>
      <p class="sr-only" data-role="live" aria-live="polite"></p>
      <ul class="line-list chat-suggest" data-role="suggest" aria-label="${esc(tt('이렇게 물어볼 수 있어요', 'You can ask'))}">
        ${(en ? SUGGEST_EN : SUGGEST).map((s, i) => `<li><button type="button" class="line-row" data-suggest="${i}"><span class="lr-t">${esc(s)}</span>${ICON.chevR}</button></li>`).join('')}
      </ul>
      <form class="composer" data-role="form" novalidate>
        <label class="sr-only" for="chat-in">${esc(t('chat.inputLabel'))}</label>
        <textarea id="chat-in" rows="1" maxlength="600" placeholder="${esc(t('chat.placeholder'))}" enterkeyhint="send"${kbd ? ' aria-describedby="chat-hint"' : ''}></textarea>
        <button type="submit" class="btn btn-primary send" data-role="send" aria-label="${esc(t('chat.send'))}">${ICON.send}</button>
        ${kbd ? `<p class="sr-only" id="chat-hint">${esc(tt('Enter로 보내고 Shift+Enter로 줄을 바꿔요.', 'Enter sends, Shift+Enter adds a line.'))}</p>` : ''}
      </form>
      <div class="chat-err" data-role="err" aria-live="assertive"></div>
    </div>`;

  const $ = (s) => root.querySelector(s);
  const log = $('[data-role="log"]');
  const input = $('#chat-in');
  const errEl = $('[data-role="err"]');

  const welcome = { role: 'assistant', content: tt(
    '오늘 밤 계획을 편하게 말해 주세요. 인원, 1인 예산, 시간, 귀가 동네를 알려 주시면 패키지를 계산하고, 막차와 혼잡, 러닝 코스도 찾아 드려요.',
    'Tell me about tonight. Give group size, budget per person, hours and where you head home, and I will price 3 packages; I can also check last trains, crowds and running routes.',
  ), meta: {} };

  function draw() {
    log.innerHTML = [welcome, ...chat].map((m, i) => messageHTML(m, i - 1)).join('');
    $('[data-role="suggest"]').hidden = chat.length > 0;
  }

  function persist() {
    const chatPackages = {};
    chat.forEach((m, i) => { if (m.meta && m.meta.packages) chatPackages[i] = m.meta.packages; });
    setState({ chat, chatPackages });
  }

  function scrollEnd() {
    const last = log.lastElementChild;
    if (last) last.scrollIntoView({ block: 'end', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }

  hasEndpoint('/api/concierge').then((ok) => {
    if (!ok) $('[data-role="avail"]').innerHTML = `<div class="notice"><p>${esc(tt('이 서버에는 AI 상담이 아직 없어요. 홈에서 같은 문장으로 패키지를 만들 수 있어요.', 'This server has no AI chat yet. Home builds packages from the same sentence.'))}</p><a class="link" href="#/start">${esc(t('pkg.goStart'))}</a></div>`;
  });

  async function send(text) {
    const content = String(text || '').trim();
    if (!content || busy) return;
    busy = true;
    errEl.innerHTML = '';
    chat.push({ role: 'user', content });
    draw();
    const pending = document.createElement('li');
    pending.className = 'msg msg-ai pending';
    pending.innerHTML = `<div class="bubble"><p class="typing"><span class="sr-only">${esc(t('chat.sending'))}</span><span class="sk sk-line" style="width:62%" aria-hidden="true"></span><span class="sk sk-line" style="width:40%" aria-hidden="true"></span></p>
      <p class="pend-s" aria-hidden="true">${esc(tt('답을 만드는 중이에요', 'Writing your answer'))}<span data-role="stage"></span></p>
      <a class="pend-link" href="#/start" hidden>${esc(tt('홈에서 바로 계산하기', 'Calculate on Home instead'))}</a></div>`;
    log.appendChild(pending);
    const stopStages = stages(pending.querySelector('[data-role="stage"]'), [tt('조건 읽는 중', 'Reading your conditions'), tt('동선 계산 중', 'Calculating routes'), tt('가격 맞추는 중', 'Fitting prices')]);
    const slowTimer = setTimeout(() => { const l = pending.querySelector('.pend-link'); if (l) { l.hidden = false; enter(l); } }, 8000); // 8초가 넘으면 홈에서 바로 계산하는 길을 보여 준다
    scrollEnd();
    const sendBtn = $('[data-role="send"]');
    sendBtn.disabled = true;
    $('[data-role="live"]').textContent = t('chat.sending');
    try {
      const messages = chat.map((m) => ({ role: m.role === 'assistant' ? 'assistant' : 'user', content: m.content })).slice(-12);
      const res = await api.post('/api/concierge', { messages, area: 'jamsil', lang: getLang() });
      chat.push({
        role: 'assistant',
        content: (res && res.reply) || tt('답을 만들지 못했어요.', 'No reply came back.'),
        meta: { packages: res.packages || null, tool_calls: res.tool_calls || [], model: res.model || null, fallback: !!res.fallback, request: res.request || null },
      });
      persist();
      draw();
      scrollEnd();
      const live = $('[data-role="live"]');
      if (live) live.textContent = `${tt('AI 답변', 'AI reply')}: ${String(res.reply || '').split('\n')[0].slice(0, 220)}${(res.packages || []).length ? tt(` 패키지 ${res.packages.length}개가 아래에 있어요.`, ` ${res.packages.length} packages below.`) : ''}`;
    } catch (err) {
      pending.remove();
      chat.pop();
      input.value = content;
      draw();
      errorBlock(errEl, err, () => send(content));
    } finally {
      stopStages();
      clearTimeout(slowTimer);
      busy = false;
      sendBtn.disabled = false;
    }
  }

  draw();
  if (chat.length) scrollEnd();

  // opening a package from the chat makes its plan the current one, so back/compare work
  log.addEventListener('click', (e) => {
    const a = e.target.closest('[data-open]');
    if (!a) return;
    const m = chat[Number(a.dataset.msg)];
    if (m && m.meta && m.meta.packages) setState({ packages: m.meta.packages, request: m.meta.request || getState().request });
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
}
