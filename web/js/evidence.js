// Headline facts computed by agent F from public data (research/evidence/evidence.md, statements ③ ⑥ ⑧ ①).
import { getLang } from './i18n.js';
import { esc } from './format.js';

export const FACTS = [
  {
    fig: '97%',
    ko: '경기가 끝나면 관람객 약 97%가 바로 집으로 가요. 근처에 남는 사람은 약 3%뿐이에요.',
    en: 'About 97% of fans head straight home after a game; only about 3% stay nearby.',
    src: '2025 역별 시간대 승하차',
    srcEn: '2025 station boardings by hour',
    ids: ['OA-12921'],
  },
  {
    fig: '10.6배',
    figEn: '10.6×',
    ko: '경기일 밤 종합운동장역 21~23시 승차는 평소의 10.6배이고, 늘어난 인원의 77%가 가장 붐비는 한 시간에 몰려요.',
    en: 'On game nights, Sports Complex station boardings at 21–23h are 10.6× normal, and 77% of the extra riders leave within the busiest hour.',
    src: '2025 역별 시간대 승하차',
    srcEn: '2025 station boardings by hour',
    ids: ['OA-12921'],
  },
  {
    fig: '2/13',
    ko: '행사장 주변 13개 상권 중 행사 시즌에 밤 매출이 서울 같은 유형보다 더 오른 곳은 2곳뿐이에요.',
    en: 'Of 13 commercial areas around the venues, only 2 grew night sales in event season faster than similar areas in Seoul.',
    src: '2025 상권 추정매출',
    srcEn: '2025 estimated sales by area',
    ids: ['OA-15572'],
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
