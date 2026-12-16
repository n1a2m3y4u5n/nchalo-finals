// Headline facts computed by agent F from public data (research/evidence/evidence.md, statements ③ ⑥ ⑧ ①).
import { getLang } from './i18n.js';
import { esc } from './format.js';

export const FACTS = [
  {
    fig: '10.6배',
    figEn: '10.6×',
    ko: '2025년 공휴일을 뺀 화~금, 종합운동장역(2호선) 밤 9~11시 승차 중앙값은 야구 시즌(4~9월)이 비시즌(1·2·11·12월)의 10.6배예요.',
    en: 'In 2025 (Tue–Fri, holidays excluded), median 21–23h boardings at Sports Complex station (line 2) were 10.6× higher in the baseball season (Apr–Sep) than off-season (Jan, Feb, Nov, Dec).',
    src: '2025 역별 시간대 승하차 · 중앙값 9,279건 대 878건',
    srcEn: '2025 station boardings by hour · medians 9,279 vs 878',
    ids: ['OA-12921'],
  },
  {
    fig: '3.5',
    ko: '행사 밤 행사장 역의 늘어난 승차 100건당, 근처 역의 늦은 밤(23~01시) 늘어난 승차는 3.5건이에요. 같은 사람을 따라간 값은 아니에요.',
    en: 'For every 100 extra boardings at the venue station on event nights, nearby stations see 3.5 extra late-night (23–01h) boardings. These are not the same people tracked.',
    src: '2023~2025 잠실 행사 밤 604일',
    srcEn: '604 Jamsil event nights, 2023–2025',
    ids: ['OA-12921'],
  },
];

export function factsHTML() {
  const en = getLang() === 'en';
  return `<ul class="facts">${FACTS.map((f) => `<li>
      <span class="fact-fig num">${esc(en && f.figEn ? f.figEn : f.fig)}</span>
      <span class="fact-txt"><span>${esc(en ? f.en : f.ko)}</span>
        <span class="fact-src">${esc(en ? f.srcEn : f.src)} ${f.ids.map((id) => `<a class="ds-id" href="#/sources">${esc(id)}</a>`).join(' ')}</span></span>
    </li>`).join('')}</ul>
    <p class="facts-note">${esc(en ? 'Computed by the team from Seoul Metro and Seoul Open Data (2025).' : '서울교통공사·서울 열린데이터광장 자료로 팀이 직접 계산했어요 (2025년).')}</p>`;
}
