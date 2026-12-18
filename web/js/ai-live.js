// AI 채팅 실시간 진행(#378). 답을 기다리는 동안 전체 화면 로딩 대신, 대화 안에서 AI가 부르는 도구와 짧은 생각을 한 줄씩 보인다.
// 서버: POST /api/concierge/stream (text/event-stream). 사건은 server/ai_live.py 문서와 contracts/api.md 참고.
//   tool_start {id,name,label} · tool_done {id,name,label,summary,ok} · thinking {text} · answer {data} · error {status,error}
// - streamConcierge(body, onEvent, {timeout}) → answer.data. 스트림을 못 쓰면(목 모드·404·연결 끊김) err.stream = true 로 던진다:
//   부르는 쪽이 /api/concierge 로 다시 묻는다(로딩 화면 없이).
// - createLive(onChange): 사건을 0.28초 간격으로 한 줄씩 반영한다(규칙 경로처럼 한꺼번에 와도 단계가 보이게). liveHTML(state)로 그린다.
import { MOCK, ApiError } from './api.js';
import { esc } from './format.js';

export const STREAM_PATH = '/api/concierge/stream';
const GAP_MS = 280;
const MODEL_STEPS = new Set(['model', 'model_more']); // 모델 차례 줄은 끝나면 지운다(도구 줄과 생각만 남는다)

const streamFail = (detail) => Object.assign(new Error(detail || 'stream'), { stream: true });

/** POST /api/concierge/stream. 사건마다 onEvent(ev). 끝나면 answer.data 를 돌려준다. */
export async function streamConcierge(body, onEvent, { timeout = 25000 } = {}) {
  if (MOCK || typeof ReadableStream === 'undefined' || typeof TextDecoder === 'undefined') throw streamFail('unsupported');
  const ctrl = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => { timedOut = true; ctrl.abort(); }, timeout);
  let gotEvent = false;
  try {
    let res;
    try {
      res = await fetch(STREAM_PATH, { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' }, body: JSON.stringify(body), signal: ctrl.signal });
    } catch (e) {
      if (timedOut) throw Object.assign(new Error('timeout'), { kind: 'timeout' });
      throw streamFail('network');
    }
    if (!res.ok) {
      if ([404, 405, 501, 502, 503, 504].includes(res.status)) throw streamFail(`http ${res.status}`);
      let data = null;
      try { data = await res.json(); } catch (_) { /* 본문 없음 */ }
      throw new ApiError((data && data.error) || `HTTP ${res.status}`, { status: res.status, detail: data && data.detail, kind: 'http' });
    }
    if (!res.body || !/event-stream/.test(res.headers.get('content-type') || '')) throw streamFail('not-sse');
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    for (;;) {
      let chunk;
      try { chunk = await reader.read(); } catch (e) {
        if (timedOut) throw Object.assign(new Error('timeout'), { kind: 'timeout' });
        throw streamFail('cut');
      }
      if (chunk.done) break;
      buf += dec.decode(chunk.value, { stream: true });
      let cut;
      while ((cut = buf.indexOf('\n\n')) >= 0) {
        const block = buf.slice(0, cut);
        buf = buf.slice(cut + 2);
        const data = block.split('\n').filter((l) => l.startsWith('data:')).map((l) => l.slice(5).trim()).join('');
        if (!data) continue;
        let ev;
        try { ev = JSON.parse(data); } catch (_) { continue; }
        gotEvent = true;
        if (ev.type === 'answer') return ev.data;
        if (ev.type === 'error') throw new ApiError(ev.error || 'error', { status: ev.status || 500, detail: ev.detail, kind: 'http' });
        try { onEvent && onEvent(ev); } catch (_) { /* 화면 오류가 답을 막지 않게 */ }
      }
    }
    throw streamFail(gotEvent ? 'ended' : 'empty');
  } finally {
    clearTimeout(timer);
  }
}

/** 진행 상태. push(ev)로 넣고, finish()는 쌓인 줄을 다 보여 준 뒤 끝난다. */
export function createLive(onChange, { first = '질문을 읽고 생각하는 중' } = {}) {
  const st = { steps: first ? [{ id: 'init', name: 'model', label: first, state: 'run' }] : [], thought: '', fresh: first ? 'init' : null, t0: Date.now() };
  const queue = [];
  let timer = null;
  let idle = null;
  const apply = (ev) => {
    st.fresh = null;
    if (ev.type === 'tool_start') {
      const init = st.steps.find((s) => s.id === 'init');
      if (init) st.steps.splice(st.steps.indexOf(init), 1);
      st.steps.push({ id: ev.id, name: ev.name, label: ev.label || '계산하는 중', state: 'run', t0: Date.now() });
      st.fresh = ev.id;
    } else if (ev.type === 'tool_done') {
      const s = st.steps.find((x) => x.id === ev.id);
      if (s && MODEL_STEPS.has(s.name)) st.steps.splice(st.steps.indexOf(s), 1);
      else if (s) Object.assign(s, { label: ev.label || s.label, summary: ev.summary || '', state: ev.ok === false ? 'off' : 'done', ms: s.t0 ? Date.now() - s.t0 : null });
    } else if (ev.type === 'thinking' && ev.text) {
      st.thought = String(ev.text);
      st.fresh = 'thought';
    }
    onChange(st);
  };
  const tick = () => {
    timer = null;
    if (!queue.length) { if (idle) { const f = idle; idle = null; f(); } return; }
    apply(queue.shift());
    timer = setTimeout(tick, GAP_MS);
  };
  return {
    state: st,
    push(ev) { if (!ev || !ev.type) return; queue.push(ev); if (!timer) tick(); },
    finish() { return (!queue.length && !timer) ? Promise.resolve() : new Promise((ok) => { idle = ok; }); },
  };
}

const ICON = {
  done: '<svg viewBox="0 0 16 16" aria-hidden="true"><circle class="lv-dot" cx="8" cy="8" r="8"/><path d="M4.6 8.3 7 10.6 11.4 5.8"/></svg>',
  off: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4.5 8h7"/></svg>',
};
const secText = (ms) => (typeof ms === 'number' && ms >= 0 ? `${(Math.max(ms, 100) / 1000).toFixed(1)}초` : '');

/** 진행 목록 HTML(확인 22 A안): 위에 "계산하는 중"과 걸린 시간, 줄마다 체크 · 한 일 · 결과 · 시간(오른쪽). 가장 새 줄만 들어오며 움직인다. */
export function liveHTML(st) {
  if (!st) return '';
  const tools = st.steps.some((s) => s.id !== 'init');
  const head = tools ? `<p class="lv-head"><span>계산하는 중</span><span class="lv-sec">${esc(secText(Date.now() - (st.t0 || Date.now())))}</span></p>` : '';
  const rows = st.steps.map((s) => `<li class="lv-row is-${s.state}${st.fresh === s.id ? ' is-new' : ''}"><span class="lv-ic">${s.state === 'run' ? '<span class="lv-spin" aria-hidden="true"></span>' : ICON[s.state] || ''}</span><span class="lv-t">${esc(s.label)}${s.summary ? `<span class="lv-sum">${esc(s.summary)}</span>` : ''}</span>${s.state !== 'run' && s.ms != null ? `<span class="lv-sec">${esc(secText(s.ms))}</span>` : ''}</li>`);
  const thought = st.thought ? `<p class="lv-think${st.fresh === 'thought' ? ' is-new' : ''}">${esc(st.thought)}</p>` : '';
  return `<div class="lv" role="status" aria-live="polite">${head}<ol class="lv-list">${rows.join('')}</ol>${thought}</div>`;
}
