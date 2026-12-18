// 노선·탈것 색 규칙 (확인 23 A, Figma 332:209): 지하철은 노선마다 공식 색, 버스는 종류 색, 택시는 #111827, 걷기는 #1F5BFF 점.
export const WALK_BLUE = '#1F5BFF';
export const INK = '#111827';
export const GRAY = '#8E96A3';
const SUBWAY = [
  [/신분당/, '#D4003B'], [/우이신설/, '#B0CE18'], [/신림/, '#6789CA'], [/서해/, '#81A914'], [/의정부/, '#FDA600'], [/에버라인|용인/, '#56AD2D'], [/김포/, '#A17E46'], [/경춘/, '#0C8E72'], [/수인|분당/, '#FABE00'], [/경의|중앙선/, '#77C4A3'], [/공항/, '#0090D2'], [/GTX-?A/i, '#9A6292'], [/인천\s*1/, '#7CA8D5'], [/인천\s*2/, '#ED8B00'],
  [/^1호선/, '#0052A4'], [/^2호선/, '#00A84D'], [/^3호선/, '#EF7C1C'], [/^4호선/, '#00A5DE'], [/^5호선/, '#996CAC'],
  [/^6호선/, '#CD7C2F'], [/^7호선/, '#747F00'], [/^8호선/, '#E6186C'], [/^9호선/, '#BDB092'],
];
const BUS = { trunk: '#3D5BAB', branch: '#5BB025', express: '#E60012' };

/** 노선 이름(과 버스 종류)으로 공식 색. 못 찾으면 보조 회색. */
export function lineColor(sec) {
  if (!sec) return GRAY;
  const name = String(sec.line || (sec.lines || [])[0] || '').replace(/^(수도권\s*전철|수도권|서울|지하철)\s*/, '');
  if (sec.mode === 'subway') return (SUBWAY.find(([re]) => re.test(name)) || [0, GRAY])[1];
  if (sec.mode === 'bus') {
    const t = Number(sec.bus_type);
    if (t === 11) return BUS.trunk;
    if (t === 12) return BUS.branch;
    if ([4, 14, 15].includes(t)) return BUS.express;
    const n = name.replace(/번$/, '');
    if (/^9\d{3}$|^M/.test(n)) return BUS.express;
    if (/^\d{4}$/.test(n)) return BUS.branch;
    if (/^\d{3}$/.test(n)) return BUS.trunk;
  }
  return GRAY;
}
