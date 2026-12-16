// ⑥ 데이터 출처: /api/sources (list, or {sources, attributions, notes}) + map and library credits,
// an index of every dataset ID used, and what each honesty label on screen means.
import { t, tt, getLang } from '../i18n.js';
import { api, MOCK } from '../api.js';
import { esc } from '../format.js';
import { loadBlock, tag, ICON } from '../ui.js';

// Always shown, even if the API omits them (SPEC §3 / data-catalog: KT data and realtime citydata need attribution).
const BASE_REQUIRED = [
  '출처: 서울 열린데이터광장',
  '출처: 서울특별시·KT, 서울시 통신데이터',
];

/** /api/sources: server returns {sources, attributions, notes, ...}; a bare list is also accepted. */
export function normalizeSources(src) {
  if (Array.isArray(src)) return { files: src, required: [], notes: [] };
  const arr = (v) => (Array.isArray(v) ? v.map(String) : v ? [String(v)] : []);
  const files = (src && (src.sources || src.files || src.items)) || [];
  return {
    files: Array.isArray(files) ? files : [],
    required: arr(src && (src.attributions || src.required || src.required_attributions)),
    notes: arr(src && (src.notes || src.notices)),
  };
}

export async function render(root) {
  const en = getLang() === 'en';
  root.innerHTML = `
    <header class="page-head"><div><h1>${esc(t('src.title'))}</h1></div></header>
    <div class="src-grid">
      <div class="src-side">
        <section class="card" aria-labelledby="req-h">
          <div class="card-head"><h2 id="req-h">${esc(t('src.required'))}</h2></div>
          <ul class="req-lines" data-role="req">${BASE_REQUIRED.map((l) => `<li>${esc(l)}</li>`).join('')}</ul>
        </section>
        <section class="card" aria-labelledby="lab-h">
          <div class="card-head"><h2 id="lab-h">${esc(tt('화면에 붙는 말', 'Labels on screen'))}</h2></div>
          <dl class="label-rules">
            <div><dt>${tag('assumed')}</dt><dd>${esc(tt('설명용 가격·할인율·택시 요금', 'Illustrative prices, discounts and fares'))}</dd></div>
            <div><dt>${tag('forecast')}</dt><dd>${esc(tt('실측이 아닌 모델 예측', 'A model forecast, not a live reading'))}</dd></div>
            <div><dt>${tag('sim')}</dt><dd>${esc(tt('분산 시뮬레이터나 혼잡 모델이 만든 값', 'Values from the dispersion simulator or the congestion model'))}</dd></div>
            <div><dt>${tag('sample')}</dt><dd>${esc(tt('공연 일정 키가 없을 때 쓰는 가상의 행사 일정', 'Made-up event dates used while there is no showtime key'))}</dd></div>
            <div><dt>${tag('timetable')}</dt><dd>${esc(tt('실시간 도착정보 대신 저장된 시간표', 'Stored timetable instead of live arrivals'))}</dd></div>
            <div><dt>${tag('approx')}</dt><dd>${esc(tt('실제 길이 아닌 직선이나 근사 경로', 'A straight or approximate path, not the real street'))}</dd></div>
            <div><dt><span class="tag tag-rule">${esc(t('chat.fallback'))}</span></dt><dd>${esc(tt('계산 엔진으로 만든 답', 'An answer from the calculation engine'))}</dd></div>
            ${MOCK ? `<div><dt>${tag('sampleData')}</dt><dd>${esc(tt('목 모드: web/mock 파일의 값', 'Mock mode: values from web/mock files'))}</dd></div>` : ''}
          </dl>
        </section>
        <section class="card" aria-labelledby="lib-h">
          <div class="card-head"><h2 id="lib-h">${esc(t('src.libs'))}</h2></div>
          <ul class="req-lines">
            <li>${esc(tt('지도 데이터·타일', 'Map data and tiles'))} © OpenStreetMap contributors (ODbL)</li>
            <li>${esc(tt('보행 경로망', 'Walking network'))} © OpenStreetMap contributors (ODbL)</li>
            <li>Leaflet 1.9.4 (BSD-2), Chart.js 4.4.4 (MIT), Pretendard 1.3.9 (SIL OFL 1.1)</li>
          </ul>
        </section>
      </div>
      <div class="src-main">
        <section class="card" aria-labelledby="ids-h">
          <div class="card-head"><h2 id="ids-h">${esc(tt('쓰인 데이터셋', 'Datasets used'))}</h2><span class="count num" data-role="id-count"></span></div>
          <ul class="ds-index" data-role="ids"></ul>
        </section>
        <details class="card fold src-dev">
          <summary><span class="row-text"><span class="row-title">${esc(t('src.files'))}</span></span>${ICON.chevD}</summary>
          <div class="fold-body" data-role="files"></div>
        </details>
      </div>
    </div>`;

  await loadBlock(root.querySelector('[data-role="files"]'), () => api.get('/api/sources'), (src) => {
    const { files, required, notes } = normalizeSources(src);
    const lines = [...new Set([...BASE_REQUIRED, ...required.filter((l) => !/CARTO/i.test(l))])];
    root.querySelector('[data-role="req"]').innerHTML = lines.map((l) => `<li>${esc(l)}</li>`).join('')
      + notes.map((l) => `<li class="muted">${esc(l)}</li>`).join('');
    const ids = new Map();
    for (const f of files) for (const d of f.datasets || []) if (d.id && !ids.has(d.id)) ids.set(d.id, d.name || '');
    root.querySelector('[data-role="id-count"]').textContent = tt(`${ids.size}종`, `${ids.size}`);
    root.querySelector('[data-role="ids"]').innerHTML = [...ids.entries()].sort(([a], [b]) => a.localeCompare(b))
      .map(([id, name]) => `<li><span class="ds-id">${esc(id)}</span><span>${esc(name)}</span></li>`).join('');
    root.querySelector('[data-role="files"]').innerHTML = files.filter((f) => (f.datasets || []).length > 0).map((f) => `<details class="fold src-file">
        <summary><span class="row-text"><span class="row-title">${esc(f.file || '—')}</span><span class="row-sub">${esc(tt(`데이터셋 ${(f.datasets || []).length}종`, `${(f.datasets || []).length} datasets`))}${f.built_at ? ` · ${en ? 'built' : '생성'} ${esc(String(f.built_at).slice(0, 10))}` : ''}</span></span>${ICON.chevD}</summary>
        <div class="fold-body">
        ${f.method ? `<p class="method"><b>${esc(t('src.method'))}</b> ${esc(f.method)}</p>` : ''}
        ${(f.datasets || []).length ? `<dl class="ds">${(f.datasets || []).map((d) => `<div><dt><span class="ds-id">${esc(d.id || '—')}</span></dt><dd>${esc(d.name || '')}${d.license || d.attribution ? `<small>${esc([d.license, d.attribution].filter(Boolean).join(' · '))}</small>` : ''}</dd></div>`).join('')}</dl>` : ''}
        ${f.built_at ? `<p class="caption">${en ? 'Built' : '생성'} <span class="num">${esc(f.built_at)}</span></p>` : ''}
        </div>
      </details>`).join('') || '<div class="state-empty"><p>—</p></div>';
  }, { lines: 6 });
}
