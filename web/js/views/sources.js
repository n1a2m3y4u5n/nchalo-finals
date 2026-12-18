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

/** 한국어 화면용 출처 줄 정리: contributors → 기여자, 괄호 속 라이선스 약어는 자세한 라이선스 접힘 영역으로 옮긴다. */
function cleanAttrLine(line, en) {
  if (en) return line;
  return String(line)
    .replace(/\bcontributors\b/gi, '기여자')
    .replace(/\s*\(ODbL[^)]*\)/gi, '')
    .trim();
}

/** 한국어 화면용 데이터셋 이름 정리: 좌표계·영문 추출 문구를 다듬고 S-DoT 단독 표기에 한국어 설명을 붙인다. */
function cleanDatasetName(id, name, en) {
  const raw = String(name || id || '').trim();
  if (en) return raw;
  if (/^OpenStreetMap\s*\(Overpass API extract\)$/i.test(raw) || id === 'OSM') {
    return 'OpenStreetMap 보행·지도 데이터';
  }
  let out = raw.replace(/\s*\(좌표계:\s*WGS1984\)/gi, '').trim();
  if (/S-DoT/.test(out) && !/도시데이터\s*센서/.test(out)) {
    out = out.replace(/S-DoT/g, 'S-DoT(서울시 도시데이터 센서)');
  }
  return out;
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
            <div><dt>${tag('assumed')}</dt><dd>${esc(tt('가격·할인율·택시 요금 설정값', 'Set prices, discounts and fares'))}</dd></div>
            <div><dt>${tag('forecast')}</dt><dd>${esc(tt('실측이 아닌 모델 예측', 'A model forecast, not a live reading'))}</dd></div>
            <div><dt>${tag('sim')}</dt><dd>${esc(tt('분산 시뮬레이터나 혼잡 모델이 만든 값', 'Values from the dispersion simulator or the congestion model'))}</dd></div>
            <div><dt>${tag('sample')}</dt><dd>${esc(tt('공연 일정 키가 없을 때 쓰는 저장된 행사 일정', 'Stored event dates used while there is no showtime key'))}</dd></div>
            <div><dt>${tag('timetable')}</dt><dd>${esc(tt('실시간 도착정보 대신 저장된 시간표', 'Stored timetable instead of live arrivals'))}</dd></div>
            <div><dt>${tag('approx')}</dt><dd>${esc(tt('실제 길이 아닌 직선이나 예상 경로', 'A straight or estimated path, not the real street'))}</dd></div>
            <div><dt><span class="tag tag-rule">${esc(t('chat.fallback'))}</span></dt><dd>${esc(tt('계산 엔진으로 만든 답', 'An answer from the calculation engine'))}</dd></div>
            ${MOCK ? `<div><dt>${tag('sampleData')}</dt><dd>${esc(tt('목 모드: web/mock 파일의 값', 'Mock mode: values from web/mock files'))}</dd></div>` : ''}
          </dl>
        </section>
        <section class="card" aria-labelledby="tier-h">
          <div class="card-head"><h2 id="tier-h">${esc(tt('핫플·숨은 핫플을 고르는 법', 'How hot spots and hidden gems are picked'))}</h2></div>
          <ul class="req-lines">
            <li>${esc(tt('가게가 있는 상권의 밤 9시~자정 유동인구와 매출, 하루 전체 유동인구와 매출을 넓이로 나눠 서울 상권 1,650곳 안 순위로 바꿔요(OA-15568, OA-15572).', 'Night (9pm–midnight) and all-day footfall and sales per area of the shop’s commercial district, ranked among 1,650 Seoul districts (OA-15568, OA-15572).'))}</li>
            <li>${esc(tt('서울 상위 20% 안이거나 이미 밤 상권으로 알려진 곳은 핫플이에요.', 'Top 20% in Seoul, or an established night district: hot spot.'))}</li>
            <li>${esc(tt('이 동네 가운데보다 조용하면서 밤 장사 매출이 있고, 문 닫는 가게 비율이 낮고, 문 연 지 1년이 넘은 가게는 숨은 핫플이에요.', 'Quieter than the local middle, with night sales, few closures and open for over a year: hidden gem.'))}</li>
            <li>${esc(tt('가게 평점 자료는 쓰지 않고 지어내지도 않아요. 기준값은 engine/place_tier.json, 자세한 설명은 docs/HIDDEN-HOT.md에 있어요.', 'We use no shop ratings and never make them up. Thresholds: engine/place_tier.json; method: docs/HIDDEN-HOT.md.'))}</li>
          </ul>
        </section>
        <section class="card" aria-labelledby="vc-h">
          <div class="card-head"><h2 id="vc-h">${esc(tt('금액권 액면을 정한 근거', 'How voucher amounts are set'))}</h2></div>
          <ul class="req-lines">
            <li>${esc(tt('식당·술집·카페·디저트는 메뉴를 정하지 않고 금액권을 드려요. 액면 안에서 메뉴는 가게에서 자유롭게 고르고, 넘는 금액은 가게에서 따로 내요.', 'Restaurants, bars, cafes and dessert shops come with a voucher, not a set menu. Pick any menu at the shop; pay any extra there.'))}</li>
            <li>${esc(tt('식당 기본 1.5만 원은 한국소비자원 참가격 서울 외식비를 기준으로 했어요: 비빔밥 12,000원, 김밥 3,923원(2026년 9월), 김치찌개 백반 8,577원, 칼국수 9,846원(2025년 11월).', 'The 15,000 KRW restaurant default follows the Korea Consumer Agency (price.go.kr) Seoul dining prices: bibimbap 12,000, gimbap 3,923 (Sep 2026), kimchi stew set 8,577, kalguksu 9,846 (Nov 2025).'))}</li>
            <li>${esc(tt('참가격에 없는 술집(기본 2만 원)과 카페·디저트(기본 5,000원)는 가정한 값이에요. 1인 예산이 3만 원 아래면 한 단계 낮게, 7만 원 이상이면 한 단계 높게 잡아요.', 'Bars (20,000 default) and cafes/desserts (5,000) are not in the survey, so those are assumptions. Budgets under 30,000 drop one step; 70,000 and up go one step higher.'))}</li>
            <li>${esc(tt('가게별 메뉴나 가격은 만들지 않아요. 값은 data/dining_prices_seoul.json에 출처와 함께 있어요.', 'We never make up shop menus or prices. Values and sources: data/dining_prices_seoul.json.'))}</li>
          </ul>
        </section>
        <section class="card" aria-labelledby="lib-h">
          <div class="card-head"><h2 id="lib-h">${esc(t('src.libs'))}</h2></div>
          <ul class="req-lines">
            <li>${esc(tt('지도 데이터·타일 © OpenStreetMap 기여자', 'Map data and tiles © OpenStreetMap contributors'))}</li>
            <li>${esc(tt('보행 경로망 © OpenStreetMap 기여자', 'Walking network © OpenStreetMap contributors'))}</li>
            <li>${esc(tt('지도·차트·글꼴 오픈소스: Leaflet, Chart.js, Pretendard', 'Open-source map, chart and font: Leaflet, Chart.js, Pretendard'))}</li>
          </ul>
        </section>
        <details class="card fold src-lic">
          <summary><span class="row-text"><span class="row-title">${esc(tt('자세한 라이선스', 'License & dataset details'))}</span></span>${ICON.chevD}</summary>
          <div class="fold-body">
            <ul class="req-lines">
              <li>${esc(tt('지도 데이터·타일 및 보행 경로망: OpenStreetMap 기여자 (ODbL)', 'Map data, tiles and walking network: OpenStreetMap contributors (ODbL)'))}</li>
              <li>Leaflet 1.9.4 (BSD-2), Chart.js 4.4.4 (MIT), Pretendard 1.3.9 (SIL OFL 1.1)</li>
            </ul>
            <ul class="ds-index" data-role="lic-ids"></ul>
          </div>
        </details>
      </div>
      <div class="src-main">
        <section class="card" aria-labelledby="ids-h">
          <div class="card-head"><h2 id="ids-h">${esc(tt('쓰인 데이터셋', 'Datasets used'))}</h2><span class="count num" data-role="id-count"></span></div>
          <ul class="ds-index is-plain" data-role="ids"></ul>
        </section>
        <details class="card fold src-dev">
          <summary><span class="row-text"><span class="row-title">${esc(t('src.files'))}</span></span>${ICON.chevD}</summary>
          <div class="fold-body" data-role="files"></div>
        </details>
      </div>
    </div>`;

  await loadBlock(root.querySelector('[data-role="files"]'), () => api.get('/api/sources'), (src) => {
    const { files, required, notes } = normalizeSources(src);
    const lines = [...new Set([...BASE_REQUIRED, ...required.filter((l) => !/CARTO/i.test(l))].map((l) => cleanAttrLine(l, en)))];
    root.querySelector('[data-role="req"]').innerHTML = lines.map((l) => `<li>${esc(l)}</li>`).join('')
      + notes.map((l) => `<li class="muted">${esc(cleanAttrLine(l, en))}</li>`).join('');
    const ids = new Map();
    for (const f of files) for (const d of f.datasets || []) if (d.id && !ids.has(d.id)) ids.set(d.id, d.name || '');
    const sorted = [...ids.entries()].sort(([a], [b]) => a.localeCompare(b));
    root.querySelector('[data-role="id-count"]').textContent = tt(`${ids.size}종`, `${ids.size}`);
    root.querySelector('[data-role="ids"]').innerHTML = sorted
      .map(([id, name]) => `<li><span>${esc(cleanDatasetName(id, name, en))}</span></li>`).join('');
    root.querySelector('[data-role="lic-ids"]').innerHTML = sorted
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
