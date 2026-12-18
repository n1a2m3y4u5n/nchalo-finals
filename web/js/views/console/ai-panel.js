// AI 상담 (Figma 확인 29, 372:10 · 372:46 · 372:80 · 372:122 · 372:149). POST /api/console/ask?stream=1
// 다섯 상태: 빈 상태(추천 질문 4개) · 읽는 중(읽은 자료를 한 줄씩) · 답(문장 + 표 + 화면 링크 + 자료) ·
// 바로잡는 답(막대 하나) · 자료 없음(지어내지 않고 대신 볼 화면).
// 오른쪽 칸 <aside data-role="cx-ai-slot"> 이 있으면 그 안에, 없으면 콘솔 틀 오른쪽 서랍으로 연다(상단 "AI 상담" 단추).
// AI 는 조언만 한다. 이 패널도 무엇을 보내거나 바꾸지 않는다.
import { esc } from './shared.js';

const STYLE_ID = 'cx-ai-css';
const CSS = `
.cxai{display:flex;flex-direction:column;height:100%;min-height:0;background:var(--cx-surface,#fff);color:var(--cx-text,#191f28);font-size:16px;line-height:1.55}
.cxai-h{display:flex;align-items:center;justify-content:space-between;height:64px;padding:0 24px;border-bottom:1px solid var(--cx-border,#e5e8eb);flex:none}
.cxai-h h2{margin:0;font-size:20px;font-weight:700;letter-spacing:-0.005em}
.cxai-x{text-decoration:none;min-height:44px;padding:0 4px;border:0;background:none;font:inherit;font-size:15px;color:var(--cx-sub,#4e5968);cursor:pointer}
.cxai-x:hover{color:var(--cx-text,#191f28)}
.cxai-body{flex:1 1 auto;min-height:0;overflow-y:auto;padding:24px}
.cxai-hello{margin:0 0 20px;font-size:20px;font-weight:700;line-height:1.4}
.cxai-sub{margin:0;font-size:15px;color:var(--cx-muted,#6b7684)}
.cxai-sugg{list-style:none;margin:4px 0 0;padding:0;border-top:1px solid var(--cx-border,#e5e8eb)}
.cxai-sugg button{display:flex;width:100%;align-items:center;justify-content:space-between;gap:12px;min-height:56px;padding:8px 0;border:0;border-bottom:1px solid var(--cx-border,#e5e8eb);background:none;font:inherit;font-size:16px;font-weight:500;color:var(--cx-text,#191f28);text-align:left;cursor:pointer}
.cxai-sugg button:hover{color:var(--cx-accent-ink,#1747d1)}
.cxai-sugg button span:last-child{color:var(--cx-sub,#4e5968);flex:none}
.cxai-uses{margin:32px 0 0;font-size:15px;color:var(--cx-muted,#6b7684)}
.cxai-q{margin:0 0 20px auto;width:fit-content;max-width:88%;padding:10px 16px;border-radius:16px;background:var(--cx-surface-2,#f2f4f6);font-size:15px;line-height:1.5;word-break:keep-all}
.cxai-wait{display:flex;align-items:center;gap:10px;margin:0 0 12px;font-size:15px;color:var(--cx-sub,#4e5968)}
.cxai-dots{display:inline-flex;gap:4px}
.cxai-dots i{width:6px;height:6px;border-radius:50%;background:var(--cx-accent,#1f5bff);animation:cxai-b 1s infinite ease-in-out}
.cxai-dots i:nth-child(2){animation-delay:.15s;background:var(--cx-border-strong,#8b95a1)}
.cxai-dots i:nth-child(3){animation-delay:.3s;background:var(--cx-border,#e5e8eb)}
@keyframes cxai-b{0%,100%{opacity:.35}50%{opacity:1}}
@media (prefers-reduced-motion:reduce){.cxai-dots i,.cxai-spin{animation:none}}
.cxai-steps{list-style:none;margin:0;padding:0;display:grid;gap:10px;font-size:15px}
.cxai-steps li{display:flex;gap:10px;align-items:flex-start;color:var(--cx-text,#191f28)}
.cxai-steps li.run{color:var(--cx-sub,#4e5968)}
.cxai-steps svg{flex:none;width:18px;height:18px;margin-top:2px}
.cxai-spin{animation:cxai-r .9s linear infinite;transform-origin:50% 50%}
@keyframes cxai-r{to{transform:rotate(360deg)}}
.cxai-ans{margin:0 0 20px;font-size:17px;line-height:1.6;word-break:keep-all}
.cxai-ans.no{font-weight:700}
.cxai-detail{margin:0 0 20px;font-size:15px;color:var(--cx-sub,#4e5968);word-break:keep-all}
.cxai-t{width:100%;border-collapse:collapse;margin:0 0 16px;font-size:15px;font-variant-numeric:tabular-nums}
.cxai-t th{padding:0 0 10px;font-weight:500;color:var(--cx-muted,#6b7684);text-align:right;border-bottom:1px solid var(--cx-border,#e5e8eb)}
.cxai-t td{padding:10px 0;text-align:right;border-bottom:1px solid var(--cx-border,#e5e8eb);white-space:nowrap}
.cxai-t th:first-child,.cxai-t td:first-child{text-align:left;white-space:normal}
.cxai-t td:first-child{font-weight:600}
.cxai-t th+th,.cxai-t td+td{padding-left:12px}
.cxai-bar{display:flex;gap:2px;height:28px;margin:0 0 10px}
.cxai-bar i{display:block;border-radius:4px}
.cxai-bar i:first-child{background:var(--cx-accent,#1f5bff)}
.cxai-bar i:last-child{background:var(--cx-surface-2,#e5e8eb)}
.cxai-barlb{display:flex;justify-content:space-between;margin:0 0 20px;font-size:15px;color:var(--cx-sub,#4e5968)}
.cxai-barlb b{color:var(--cx-text,#191f28)}
.cxai-go{display:inline-flex;align-items:center;min-height:44px;font-size:15px;font-weight:700;color:var(--cx-accent-ink,#1747d1);text-decoration:none}
.cxai-go:hover{text-decoration:underline}
.cxai-links{display:flex;flex-direction:column;align-items:flex-start;margin:0 0 4px}
.cxai-inst-t{margin:8px 0 4px;font-size:15px;color:var(--cx-muted,#6b7684)}
.cxai-inst{list-style:none;margin:0 0 20px;padding:0;border-top:1px solid var(--cx-border,#e5e8eb)}
.cxai-inst li{display:flex;justify-content:space-between;align-items:center;gap:16px;padding:6px 0;border-bottom:1px solid var(--cx-border,#e5e8eb);font-size:15px}
.cxai-inst .cxai-go{flex:none}
.cxai-src{margin:12px 0 0;padding-top:16px;border-top:1px solid var(--cx-border,#e5e8eb);font-size:15px;color:var(--cx-muted,#6b7684);word-break:keep-all}
.cxai-err{margin:0;font-size:15px;color:var(--cx-bad,#d22030)}
.cxai-f{flex:none;padding:16px 20px 20px;border-top:1px solid var(--cx-border,#e5e8eb)}
.cxai-in{display:flex;align-items:center;gap:8px;min-height:56px;padding:6px 6px 6px 16px;border:1px solid var(--cx-border-strong,#8b95a1);border-radius:14px;background:var(--cx-surface,#fff)}
.cxai-in:focus-within{border-color:var(--cx-accent,#1f5bff);box-shadow:0 0 0 1px var(--cx-accent,#1f5bff)}
.cxai .cxai-in input,.cxai .cxai-in input:focus,.cxai .cxai-in input:focus-visible{outline:none;box-shadow:none;border:0}
.cxai-in input{flex:1;min-width:0;height:40px;border:0;outline:0;background:none;font:inherit;font-size:16px;color:var(--cx-text,#191f28)}
.cxai-in input::placeholder{color:var(--cx-muted,#6b7684)}
.cxai-send{flex:none;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border:0;border-radius:10px;background:var(--cx-accent,#1f5bff);color:#fff;cursor:pointer}
.cxai-send[data-busy]{background:var(--cx-text,#191f28)}
.cxai-send:disabled{opacity:.4;cursor:default}
.cxai-note{margin:10px 0 0;font-size:15px;color:var(--cx-muted,#6b7684)}
.cxai-btn{flex:none;display:inline-flex;align-items:center;min-height:40px;padding:0 16px;border:1px solid var(--cx-border-strong,#8b95a1);border-radius:10px;background:var(--cx-surface,#fff);font:inherit;font-size:15px;font-weight:700;color:var(--cx-text,#191f28);cursor:pointer}
.cxai-btn[aria-expanded="true"]{border-color:var(--cx-accent,#1f5bff);color:var(--cx-accent-ink,#1747d1)}
.cx-top .cxai-btn{margin-left:0}
.cx-top .cx-head-ctl[hidden]+.cxai-btn{margin-left:auto}
@media (max-width:1023px){.cx-top .cxai-btn{margin-left:auto}}
.cx-ai-drawer{position:fixed;z-index:60;top:var(--app-top,0px);right:0;bottom:0;width:min(380px,100vw);border-left:1px solid var(--cx-border,#e5e8eb);box-shadow:-8px 0 24px rgba(25,31,40,.08)}
.cx-ai-drawer[hidden]{display:none}
`;
function ensureStyle() {
  if (document.getElementById(STYLE_ID)) return;
  const s = document.createElement('style');
  s.id = STYLE_ID;
  s.textContent = CSS;
  document.head.appendChild(s);
}

export const SUGGESTED = [
  '지금 어느 출구에 인력을 더 둬야 해?',
  '4구역을 늦게 내보내면 막차 놓치는 사람은?',
  '쿠폰 2,000원이면 몇 명이 골목으로 가?',
  '지금 가장 붐비는 거점은 어디야?',
];
const USES = '행사 자료, 퇴장 계산, 쿠폰 수용률, 거점 혼잡 예측, 막차 시간표';

const ICON = {
  send: '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  stop: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor"/></svg>',
  done: '<svg viewBox="0 0 18 18" aria-hidden="true"><path d="M3.5 9.5l3.5 3.5 7.5-8" fill="none" stroke="var(--cx-accent,#1f5bff)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  run: '<svg viewBox="0 0 18 18" aria-hidden="true"><g class="cxai-spin"><path d="M9 2.5a6.5 6.5 0 1 1-6.5 6.5" fill="none" stroke="var(--cx-accent,#1f5bff)" stroke-width="2" stroke-linecap="round"/></g></svg>',
};

const now = () => { const d = new Date(); return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; };

/** 자료 줄: "자료: 행사 자료, 퇴장 계산 · 19:31 기준". 시각이 여럿이면 가장 이른 것. */
export function sourceLine(sources) {
  const list = (sources || []).filter((s) => s && s.name);
  if (!list.length) return '';
  const times = list.map((s) => s.as_of).filter((t) => /^\d{2}:\d{2}$/.test(t || '')).sort();
  return `자료: ${list.map((s) => s.name).join(', ')} · ${times[0] || now()} 기준`;
}

function tableHTML(t) {
  if (!t || !Array.isArray(t.cols) || !Array.isArray(t.rows) || !t.rows.length) return '';
  return `<table class="cxai-t"><thead><tr>${t.cols.map((c) => `<th scope="col">${esc(c)}</th>`).join('')}</tr></thead>
    <tbody>${t.rows.map((r) => `<tr>${r.map((v) => `<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
}

function barHTML(b) {
  if (!b || !(b.left > 0) || !(b.right >= 0)) return '';
  const tot = b.left + b.right;
  return `<div class="cxai-bar" role="img" aria-label="${esc(`${b.left_label} ${b.left.toLocaleString('ko-KR')}명, ${b.right_label} ${b.right.toLocaleString('ko-KR')}명`)}">
    <i style="flex:${b.left / tot}"></i><i style="flex:${b.right / tot}"></i></div>
    <p class="cxai-barlb"><b>${esc(b.left_label)} ${esc(b.left.toLocaleString('ko-KR'))}명</b><span>${esc(b.right_label)} ${esc(b.right.toLocaleString('ko-KR'))}명</span></p>`;
}

const safeHash = (h) => (typeof h === 'string' && /^#[^\s]*$/.test(h) ? h : '#');
const go = (l) => `<a class="cxai-go" href="${esc(safeHash(l.hash))}">${esc(l.label)} →</a>`;

/** 답 한 개(상태 3·4·5)를 그린다. */
export function answerHTML(d) {
  if (d.declined && d.instead && d.instead.length) {
    return `<p class="cxai-ans no">${esc(d.answer_ko)}</p>
      ${d.detail_ko ? `<p class="cxai-detail">${esc(d.detail_ko)}</p>` : ''}
      <p class="cxai-inst-t">대신 볼 수 있는 것</p>
      <ul class="cxai-inst">${d.instead.map((i) => `<li><span>${esc(i.what)}</span>${go({ hash: i.hash, label: i.label })}</li>`).join('')}</ul>
      <p class="cxai-src">${esc(sourceLine(d.sources))}</p>`;
  }
  return `<p class="cxai-ans${d.declined ? ' no' : ''}">${esc(d.answer_ko)}</p>
    ${barHTML(d.bar)}${tableHTML(d.table)}
    ${d.detail_ko ? `<p class="cxai-detail">${esc(d.detail_ko)}</p>` : ''}
    ${(d.links || []).length ? `<div class="cxai-links">${d.links.map(go).join('')}</div>` : ''}
    ${d.sources && d.sources.length ? `<p class="cxai-src">${esc(sourceLine(d.sources))}${d.source_note ? `. ${esc(d.source_note)}.` : ''}</p>` : ''}`;
}

async function readSSE(res, onEvent) {
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      const line = chunk.split('\n').find((l) => l.startsWith('data: '));
      if (line) { try { onEvent(JSON.parse(line.slice(6))); } catch (_) { /* 깨진 줄은 건너뜀 */ } }
    }
  }
}

/**
 * 패널을 host 에 그린다. opts.onClose 가 있으면 "닫기" 단추를 보인다.
 * 반환: { ask(q), focus(), destroy() }
 */
export function mountPanel(host, opts = {}) {
  ensureStyle();
  host.innerHTML = `<section class="cxai" aria-labelledby="cxai-h">
    <header class="cxai-h"><h2 id="cxai-h">AI 상담</h2>${opts.onClose ? '<button type="button" class="cxai-x" data-role="close">닫기</button>' : ''}</header>
    <div class="cxai-body" data-role="body" aria-live="polite"></div>
    <form class="cxai-f" data-role="form">
      <div class="cxai-in"><label class="sr-only" for="cxai-q">질문</label>
        <input id="cxai-q" name="q" type="text" maxlength="300" autocomplete="off" placeholder="오늘 밤 운영을 물어보세요">
        <button type="submit" class="cxai-send" data-role="send" aria-label="보내기">${ICON.send}</button></div>
      <p class="cxai-note" data-role="note">오늘 밤 서버 자료로만 답해요. 답마다 쓴 자료와 시각이 붙어요.</p>
    </form></section>`;
  const $ = (s) => host.querySelector(s);
  const body = $('[data-role="body"]');
  const form = $('[data-role="form"]');
  const input = form.q;
  const send = $('[data-role="send"]');
  const note = $('[data-role="note"]');
  let ctrl = null;
  let eventName = '';

  function empty() {
    body.innerHTML = `<p class="cxai-hello">오늘 밤 운영에 대해 물어보세요.</p>
      <p class="cxai-sub">이렇게 물어볼 수 있어요</p>
      <ul class="cxai-sugg">${SUGGESTED.map((q) => `<li><button type="button" data-q="${esc(q)}"><span>${esc(q)}</span><span aria-hidden="true">→</span></button></li>`).join('')}</ul>
      <p class="cxai-uses">${esc(eventName ? `${eventName} 기준으로 답해요. ` : '')}쓰는 자료: ${esc(USES)}.</p>`;
  }
  // 주최사 세션이 있을 때만 행사 이름을 묻는다(세션 없이 부르면 403 이 콘솔에 남는다). whoami 는 늘 200.
  fetch('/api/demo/whoami', { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : null))
    .then((w) => (w && w.org ? fetch('/api/organizer/events', { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : null)) : null))
    .then((d) => {
      const e = d && (d.events || []).find((x) => x.id === d.default_event_id);
      if (e && e.name) { eventName = e.name; if (body.querySelector('.cxai-sugg')) empty(); }
    }).catch(() => {});
  empty();

  function busy(on) {
    input.disabled = on;
    input.placeholder = on ? '답을 기다리는 중' : '오늘 밤 운영을 물어보세요';
    send.innerHTML = on ? ICON.stop : ICON.send;
    send.setAttribute('aria-label', on ? '멈추기' : '보내기');
    send.type = on ? 'button' : 'submit';
    if (on) send.dataset.busy = ''; else delete send.dataset.busy;
    note.textContent = on ? '멈추면 지금까지 읽은 자료만 남겨요.' : '오늘 밤 서버 자료로만 답해요. 답마다 쓴 자료와 시각이 붙어요.';
  }

  async function ask(q) {
    q = String(q || '').trim();
    if (!q || ctrl) return;
    input.value = '';
    const steps = [];
    const qHTML = `<p class="cxai-q">${esc(q)}</p>`;
    const drawWait = () => {
      body.innerHTML = `${qHTML}<p class="cxai-wait"><span class="cxai-dots" aria-hidden="true"><i></i><i></i><i></i></span>답을 만드는 중이에요</p>
        <ul class="cxai-steps">${steps.map((s) => `<li>${ICON.done}<span>${esc(s.label)}${s.detail ? ` · ${esc(s.detail)}` : ''}</span></li>`).join('')}
        <li class="run">${ICON.run}<span>${steps.length ? '다음 자료를 보는 중' : '질문에 맞는 자료를 고르는 중'}</span></li></ul>`;
    };
    drawWait();
    ctrl = new AbortController();
    busy(true);
    let result = null;
    let error = null;
    try {
      const res = await fetch('/api/console/ask?stream=1', {
        method: 'POST', credentials: 'same-origin', signal: ctrl.signal,
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
        body: JSON.stringify({ question: q }),
      });
      if (!res.ok) {
        const j = await res.json().catch(() => null);
        error = res.status === 403 ? '주최사 콘솔에 로그인해야 물어볼 수 있어요.' : (j && (j.error || j.message)) || '답을 받지 못했어요. 잠시 뒤 다시 물어봐 주세요.';
      } else {
        await readSSE(res, (ev) => {
          if (ev.type === 'step') { steps.push(ev); drawWait(); }
          else if (ev.type === 'answer') result = ev.data;
          else if (ev.type === 'error') error = ev.error || '답을 받지 못했어요.';
        });
      }
    } catch (e) {
      if (e && e.name === 'AbortError') {
        error = steps.length ? `멈췄어요. 읽은 자료: ${steps.map((s) => s.label.replace(/를 (읽었|봤)어요$/, '')).join(', ')}.` : '멈췄어요.';
      } else {
        error = '서버에 닿지 못했어요. 잠시 뒤 다시 물어봐 주세요.';
      }
    }
    ctrl = null;
    busy(false);
    if (!host.isConnected) return;
    if (result && !error) body.innerHTML = qHTML + answerHTML(result);
    else body.innerHTML = `${qHTML}<p class="cxai-err" role="alert">${esc(error || '답을 받지 못했어요.')}</p>`;
    body.scrollTop = 0;
    if (!opts.noFocus) input.focus({ preventScroll: true });
  }

  form.addEventListener('submit', (e) => { e.preventDefault(); ask(input.value); });
  send.addEventListener('click', (e) => { if (ctrl) { e.preventDefault(); ctrl.abort(); } });
  body.addEventListener('click', (e) => {
    const b = e.target.closest('[data-q]');
    if (b) ask(b.dataset.q);
  });
  const close = $('[data-role="close"]');
  if (close) close.addEventListener('click', () => opts.onClose());
  return {
    ask,
    focus: () => input.focus({ preventScroll: true }),
    reset: () => { if (!ctrl) empty(); },
    destroy: () => { if (ctrl) ctrl.abort(); host.innerHTML = ''; },
  };
}

/**
 * 콘솔 틀(cx)에 붙인다. 오른쪽 칸 슬롯이 있으면 그 안에 바로, 없으면 서랍을 만들고 단추(btn)로 연다.
 * 반환: 정리 함수.
 */
export function attachConsoleAi(cx, btn) {
  const slot = cx.querySelector('aside[data-role="cx-ai-slot"]');
  if (slot) {
    const p = mountPanel(slot, { noFocus: true });
    const onBtn = () => p.focus();
    if (btn) btn.addEventListener('click', onBtn);
    return () => { if (btn) btn.removeEventListener('click', onBtn); p.destroy(); };
  }
  const drawer = document.createElement('aside');
  drawer.className = 'cx-ai-drawer';
  drawer.id = 'cx-ai-drawer';
  drawer.hidden = true;
  drawer.setAttribute('aria-label', 'AI 상담');
  cx.appendChild(drawer);
  let panel = null;
  const set = (open) => {
    drawer.hidden = !open;
    cx.classList.toggle('cx-ai-open', open); // 오른쪽 칸 슬롯(B 배치)이 들어오기 전에는 화면을 줄이지 않고 위에 겹쳐 연다
    if (btn) btn.setAttribute('aria-expanded', String(open));
    if (open) {
      if (!panel) panel = mountPanel(drawer, { onClose: () => { set(false); if (btn) btn.focus(); } });
      panel.focus();
    }
  };
  if (btn) {
    btn.setAttribute('aria-controls', drawer.id);
    btn.setAttribute('aria-expanded', 'false');
  }
  const onBtn = () => set(drawer.hidden);
  const onKey = (e) => { if (e.key === 'Escape' && !drawer.hidden && drawer.contains(document.activeElement)) { set(false); if (btn) btn.focus(); } };
  if (btn) btn.addEventListener('click', onBtn);
  document.addEventListener('keydown', onKey);
  // 시연·스크린샷용: 주소에 ?ai=open 이 있으면 열어 둔다
  if (/[?&]ai=open\b/.test(location.search)) set(true);
  return () => {
    if (btn) btn.removeEventListener('click', onBtn);
    document.removeEventListener('keydown', onKey);
    if (panel) panel.destroy();
    drawer.remove();
    cx.classList.remove('cx-ai-open');
  };
}
