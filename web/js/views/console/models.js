// 모델·출처. GET /api/models, /api/sources, /api/external/status (+ this session's endpoint ledger).
// KPI row (implemented / heuristic / planned models, keys set) → the model registry (filterable by status) → folds for
// the O1–O9 connection ledger, API keys and data sources.
import { esc, num, isNum, L, src, srcs, viaChip, table, twin, skel, skelKpis, emptyHTML, errorHTML, kpi, kpis, viewHead, fold, folds, seg, onSeg } from './shared.js';
import { ledger, MOCK } from '../../api-console.js';
import { settle, getModels, getSources, getExtStatus } from './data.js';

const STATUS = { implemented: ['구현', 'Built'], heuristic: ['휴리스틱', 'Heuristic'], planned: ['계획', 'Planned'] };
const ORIGINAL = [
  { id: 'O1', name: ['체류 전환 지수 ELI', 'Linger rate (ELI)'], ep: 'GET /api/linger', tab: 'linger' },
  { id: 'O2', name: ['무일정 행사 감지·예측', 'Event-night detection and forecast'], ep: 'GET /api/linger/{venue}', tab: 'linger' },
  { id: 'O3', name: ['야간 상권 효율 프론티어', 'Night-commerce efficiency frontier'], ep: 'GET /api/frontier', tab: 'frontier' },
  { id: 'O4', name: ['역혼잡통행료 할인', 'Off-peak (Pigouvian) discount'], ep: 'GET /api/externality', tab: 'discount' },
  { id: 'O5', name: ['GFBR 벤치마크', 'GFBR benchmark'], ep: 'POST /api/bench', tab: 'dispersion' },
  { id: 'O6', name: ['퇴장 파동 스케줄러', 'Exit-wave scheduler'], ep: 'POST /api/exit-waves', tab: 'exit' },
  { id: 'O7', name: ['OSM 보행망·밝은 길', 'OSM walking network, lit streets'], ep: 'POST /api/route', tab: null },
  { id: 'O8', name: ['AI 컨시어지·비전 인증', 'AI concierge, photo check'], ep: 'POST /api/concierge', tab: null },
  { id: 'O9', name: ['외부 데이터 어댑터', 'External data adapters'], ep: 'GET /api/external/*', tab: 'live' },
];
const VIA = { live: ['on', ['서버 응답', 'Server']], fallback: ['off', ['목 데이터로 대체', 'Mock fallback']], mock: ['off', ['목 데이터 모드', 'Mock mode']], error: ['off', ['오류', 'Error']] };

export async function mount(el, ctx) {
  let filter = 'all';
  let showAll = false;
  const CAP = 8;
  const offs = [];
  el.innerHTML = `
    ${viewHead(L('모델·출처', 'Models & sources'))}
    <div data-role="kpis">${skelKpis(4)}</div>
    <section class="cx-card" aria-labelledby="md-reg-h">
      <div class="cx-card-head"><div><h3 id="md-reg-h">${esc(L('모델 레지스트리', 'Model registry'))}</h3>
        <p class="cx-take">${esc(L('구현 = 학습·검증한 모델이나 알고리즘, 휴리스틱 = 규칙·가중치, 계획 = 아직 없음', 'Built = trained and validated model or algorithm; heuristic = rules and weights; planned = not yet'))}</p></div>
        ${seg({ role: 'st', label: L('상태로 거르기', 'Filter by status'), options: [['all', L('전체', 'All')], ...Object.entries(STATUS).map(([k, v]) => [k, L(...v)])], value: filter })}</div>
      <div data-role="reg">${skel(300)}</div>
      <div class="cx-card-foot"><span data-role="reg-src"></span></div>
    </section>
    ${folds([
      fold({ title: L('독창 요소 O1~O9 연결 상태', 'O1–O9 connection status'), subRole: 'o-sub', body: `<p class="cx-note">${esc(L('이 세션에서 콘솔이 실제로 부른 경로 기준이에요.', 'Based on the routes this console actually called in this session.'))}</p><div data-role="orig">${skel(200)}</div>` }),
      fold({ title: L('외부 API 키', 'External API keys'), subRole: 'k-sub', body: `<div data-role="k-src"></div><div data-role="keys">${skel(200)}</div>` }),
      fold({ title: L('데이터 출처', 'Data sources'), subRole: 's-sub', body: `<div data-role="s-src"></div><div data-role="src">${skel(200)}</div>` }),
    ])}`;
  const $ = (s) => el.querySelector(s);
  const setSub = (role, html) => { const n = $(`[data-role="${role}"]`); if (n) n.innerHTML = html; };

  const R = await settle({ m: getModels(), s: getSources(), k: getExtStatus() });
  if (!el.isConnected) return () => {};
  Object.values(R).forEach((env) => ctx.note(env));

  // ------------------------------------------------------------ registry
  const models = Array.isArray(R.m.data) ? R.m.data : (R.m.data && Array.isArray(R.m.data.models) ? R.m.data.models : []);
  const cnt = (s) => models.filter((m) => m.status === s).length;
  $('[data-role="reg-src"]').innerHTML = srcs(src('real', [], L('서버 모델 레지스트리(/api/models)', 'Server model registry (/api/models)')), viaChip(R.m));
  const order = { implemented: 0, heuristic: 1, planned: 2 };
  const sorted = [...models].sort((a, b) => (order[a.status] ?? 3) - (order[b.status] ?? 3) || String(a.phase || '').localeCompare(String(b.phase || '')) * -1);
  const metric = (m) => {
    const x = m.metrics || {};
    const bits = [];
    if (isNum(x.cv_r2_mean)) bits.push(`CV R² ${x.cv_r2_mean.toFixed(2)}`);
    if (isNum(x.auc)) bits.push(`AUC ${x.auc.toFixed(2)}`);
    if (isNum(x.skill_q90)) bits.push(`${L('q90 기술', 'q90 skill')} ${x.skill_q90.toFixed(2)}`);
    if (isNum(x.n_samples)) bits.push(`${L('학습', 'n')} ${num(x.n_samples)}`);
    const h = m.headline;
    let head = '';
    if (typeof h === 'string') head = h;
    // /api/models sends headline as a list of strings; older payloads sent {venue, eli} rows
    else if (Array.isArray(h)) head = h.map((r) => (typeof r === 'string' ? r : (r && isNum(r.eli) ? `${r.venue || r.venue_code} ELI ${(r.eli * 100).toFixed(1)}%` : ''))).filter(Boolean).slice(0, 2).join(', ');
    return esc([head, bits.join(' · ')].filter(Boolean).join(' · '));
  };
  function drawReg() {
    if (!models.length) {
      $('[data-role="reg"]').innerHTML = R.m.error ? errorHTML(R.m.error, { retry: false }) : emptyHTML(L('등록된 모델이 없어요.', 'No models registered.'));
      return;
    }
    const all = sorted.filter((m) => filter === 'all' || m.status === filter);
    const rows = showAll ? all : all.slice(0, CAP);
    $('[data-role="reg"]').innerHTML = (rows.length ? table([
      { key: 'name', label: L('모델', 'Model'), fmt: (v, r) => `<b>${esc(v)}</b>${r.phase ? ` <span class="small muted">${esc(r.phase)}</span>` : ''}<br><span class="small muted">${esc(r.type || '')}</span>` },
      { key: 'status', label: L('상태', 'Status'), fmt: (v) => `<span class="cx-pill st-${esc(v)}">${esc(STATUS[v] ? L(...STATUS[v]) : v || '—')}</span>` },
      { key: 'purpose', label: L('하는 일', 'What it does'), fmt: (v) => `<span class="small">${esc(v || '')}</span>` },
      { key: 'metrics', label: L('검증', 'Validation'), fmt: (v, r) => `<span class="small num">${metric(r)}</span>` },
      { key: 'inputs', label: L('입력 데이터', 'Inputs'), fmt: (v) => `<span class="small muted">${esc((v || []).slice(0, 4).join(', '))}${(v || []).length > 4 ? ` ${L('외', '+')} ${v.length - 4}` : ''}</span>` },
    ], rows, { label: L('모델 레지스트리 표', 'Model registry table') }) : emptyHTML(L('이 상태의 모델이 없어요.', 'No models with this status.')))
      + (all.length > CAP ? `<button type="button" class="cx-btn ghost" style="margin-top:12px" data-role="more" aria-expanded="${showAll}">${esc(showAll ? L('접기', 'Show fewer') : L(`${all.length}개 모두 보기`, `Show all ${all.length}`))}</button>` : '');
    const more = $('[data-role="more"]');
    if (more) more.addEventListener('click', () => { showAll = !showAll; drawReg(); const b = $('[data-role="more"]'); if (b) b.focus(); });
  }
  drawReg();
  offs.push(onSeg($('[data-role="st"]'), (v) => { filter = v; drawReg(); }));
  if (models.length) {
    $('[data-role="answer"]').innerHTML = L(
      `모델 ${num(models.length)}개 중 <strong>구현 ${num(cnt('implemented'))}개</strong>, 휴리스틱 ${num(cnt('heuristic'))}개, 계획 ${num(cnt('planned'))}개예요. 콘솔의 숫자마다 실측·모델 추정·시뮬레이션·행사 자료·설정 중 무엇인지 표시했어요.`,
      `Of ${num(models.length)} models, <strong>${num(cnt('implemented'))} are built</strong>, ${num(cnt('heuristic'))} heuristic and ${num(cnt('planned'))} planned. Every number in the console says whether it is measured, modelled, simulated, event data or a set value.`);
  } else {
    $('[data-role="answer"]').textContent = L('모델 레지스트리를 불러오지 못했어요.', 'Could not load the model registry.');
  }

  // ------------------------------------------------------------ keys (needed for the KPI row)
  const k = R.k.data;
  const keys = k ? Object.entries(k.keys || {}) : [];
  const keysOn = keys.filter(([, v]) => !!v).length;

  $('[data-role="kpis"]').innerHTML = kpis([
    kpi({ label: L('구현된 모델', 'Built models'), value: models.length ? num(cnt('implemented')) : '—', unit: models.length ? L(`개 / ${models.length}`, ` / ${models.length}`) : '', key: true, base: L('학습·검증한 모델이나 알고리즘', 'Trained and validated'), ev: viaChip(R.m) }),
    kpi({ label: L('휴리스틱', 'Heuristic'), value: models.length ? num(cnt('heuristic')) : '—', unit: models.length ? L('개', '') : '', base: L('규칙·가중치로 계산', 'Rules and weights'), ev: viaChip(R.m) }),
    kpi({ label: L('계획', 'Planned'), value: models.length ? num(cnt('planned')) : '—', unit: models.length ? L('개', '') : '', base: L('아직 구현 전', 'Not built yet'), ev: viaChip(R.m) }),
    kpi({ label: L('외부 API 키', 'External API keys'), value: k ? num(keysOn) : '—', unit: k ? ` / ${keys.length}` : '', base: L('설정 여부만 보여 줘요', 'Shows only whether each is set'), ev: viaChip(R.k) }),
  ]);

  // ------------------------------------------------------------ O1–O9 ledger
  const led = await ledger();
  if (!el.isConnected) return () => offs.forEach((f) => f());
  const hit = (ep) => {
    const [method, path] = ep.split(' ');
    const base = path.replace(/\{.*$/, '').replace(/\*$/, '');
    return led.filter((l) => l.method === method && l.path.split('?')[0].startsWith(base.replace(/\/$/, '')));
  };
  let called = 0;
  $('[data-role="orig"]').innerHTML = table([
    { key: 'id', label: '#', fmt: (v) => `<b>${esc(v)}</b>` },
    { key: 'name', label: L('요소', 'Element'), fmt: (v, r) => (r.tab ? `<a href="#/dashboard/${esc(r.tab)}">${esc(v)}</a>` : esc(v)) },
    { key: 'ep', label: L('경로', 'Route'), fmt: (v) => `<span class="small muted">${esc(v)}</span>` },
    { key: 'st', label: L('이 세션', 'This session'), fmt: (v) => v },
  ], ORIGINAL.map((o) => {
    const hs = hit(o.ep);
    let st = `<span class="cx-pill off">${esc(L('아직 안 부름', 'Not called yet'))}</span>`;
    if (hs.length) {
      called += 1;
      const worst = hs.find((h) => h.via === 'error') || hs.find((h) => h.via === 'fallback') || hs.find((h) => h.via === 'mock') || hs[0];
      const [cls, lb] = VIA[worst.via] || ['off', [worst.via, worst.via]];
      st = `<span class="cx-pill ${cls}">${esc(L(...lb))}</span>${worst.reason ? `<br><span class="small muted">${esc(worst.reason)}</span>` : ''}`;
    }
    return { ...o, name: L(...o.name), st };
  }), { label: L('독창 요소 연결 상태 표', 'O1–O9 connection table') }) + (MOCK ? `<p class="cx-note" style="margin-top:8px">${esc(L('목 데이터 모드에서는 모든 경로가 web/mock/console 파일이에요.', 'In mock mode every route reads web/mock/console files.'))}</p>` : '');
  setSub('o-sub', esc(L(`9개 중 ${called}개를 이 세션에서 불렀어요`, `${called} of 9 called in this session`)));

  // ------------------------------------------------------------ keys
  $('[data-role="k-src"]').innerHTML = srcs(viaChip(R.k));
  if (!k) {
    $('[data-role="keys"]').innerHTML = R.k.error ? errorHTML(R.k.error, { retry: false }) : emptyHTML(L('키 상태를 몰라요.', 'Key status unknown.'));
    setSub('k-sub', esc(L('상태를 모름', 'Unknown')));
  } else {
    const ad = Object.entries(k.adapters || {});
    setSub('k-sub', esc(L(`${keys.length}개 중 ${keysOn}개 설정 · 값은 서버 밖으로 나가지 않아요`, `${keysOn} of ${keys.length} set · values never leave the server`)));
    $('[data-role="keys"]').innerHTML = table([{ key: 'k', label: L('환경변수', 'Variable') }, { key: 'v', label: L('상태', 'Status'), fmt: (v) => `<span class="cx-pill ${v ? 'on' : 'off'}">${esc(v ? L('설정됨', 'Set') : L('없음', 'Missing'))}</span>` }],
      keys.map(([kk, v]) => ({ k: kk, v: !!v })), { label: L('외부 API 키 표', 'External API keys') })
      + (ad.length ? twin(L('어댑터별 사용처', 'Where each adapter is used'), table([{ key: 'a', label: L('어댑터', 'Adapter') }, { key: 'u', label: L('경로', 'Route'), fmt: (v) => `<span class="small">${esc(v || '')}</span>` }, { key: 'e', label: L('상태', 'Status'), fmt: (v) => `<span class="cx-pill ${v ? 'on' : 'off'}">${esc(v ? L('켜짐', 'On') : L('대체 중', 'Fallback'))}</span>` }],
        ad.map(([a, x]) => ({ a, u: x.used_by, e: x.enabled })), { label: L('어댑터 표', 'Adapters') })) : '')
      + (k.ai ? `<p class="cx-note" style="margin-top:8px">AI: ${esc(k.ai.enabled ? L('켜짐', 'on') : L('규칙 기반 대체', 'rule-based fallback'))} · ${esc(L('모델', 'model'))} ${esc((k.ai.models && k.ai.models.main) || '—')} · ${esc(L('오늘', 'today'))} ${num(k.ai.limits && k.ai.limits.used_today)}/${num(k.ai.limits && k.ai.limits.daily)}</p>` : '');
  }

  // ------------------------------------------------------------ sources
  const s = R.s.data;
  $('[data-role="s-src"]').innerHTML = srcs(viaChip(R.s));
  if (!s) {
    $('[data-role="src"]').innerHTML = R.s.error ? errorHTML(R.s.error, { retry: false }) : emptyHTML(L('출처 목록이 없어요.', 'No source list.'));
    setSub('s-sub', esc(L('자료 없음', 'No data')));
  } else {
    const files = Array.isArray(s) ? s : Array.isArray(s.sources) ? s.sources : [];
    const ds = new Set(files.flatMap((f) => (f.datasets || []).map((d) => d.id || d.name)));
    setSub('s-sub', esc(L(`파일 ${files.length}개 · 데이터셋 ${ds.size}개 · 필수 출처 표기`, `${files.length} files · ${ds.size} datasets · required attributions`)));
    $('[data-role="src"]').innerHTML = (Array.isArray(s.attributions) && s.attributions.length ? `<p class="cx-note" style="margin-bottom:12px">${s.attributions.map((a) => esc(a)).join(' · ')}</p>` : '')
      + table([
        { key: 'file', label: L('파일', 'File'), fmt: (v) => `<b class="nw">${esc(v)}</b>` },
        { key: 'datasets', label: L('데이터셋', 'Datasets'), fmt: (v) => `<span class="small">${(v || []).map((d) => `<span title="${esc(d.name || '')}">${esc(d.id || d.name || '')}</span>`).join(', ') || '—'}</span>` },
        { key: 'method', label: L('만든 방법', 'Method'), fmt: (v) => `<span class="small muted">${esc(String(v || '').slice(0, 160))}${String(v || '').length > 160 ? '…' : ''}</span>` },
        { key: 'built_at', label: L('만든 때', 'Built'), fmt: (v) => `<span class="small num nw">${esc(String(v || '').slice(0, 10))}</span>` },
      ], files, { label: L('데이터 출처 표', 'Data sources table') })
      + (Array.isArray(s.notes) && s.notes.length ? `<p class="cx-note" style="margin-top:8px">${s.notes.map((n) => esc(n)).join(' ')}</p>` : '');
  }
  return () => offs.forEach((f) => f());
}
