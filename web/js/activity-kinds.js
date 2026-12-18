// 놀거리·문화 정거장(#activities): 노래방·보드게임카페·방탈출·오락실·볼링장·당구장·만화카페·셀프 사진관·영화관·클라이밍·VR방·스크린야구·인형뽑기·공방·탁구장·산책·전시·팝업.
// 종류 이름·지도 핀·가격 기준 말을 한 곳에 둔다. 값은 /api/plan 정거장의 poi_kind·activity_label·price_pp·price_unit 그대로다.
import { tt } from './i18n.js';

// [한국어, 영어, 핀 아이콘(assets/icons/pin-<이름>.svg)]
const ACT = {
  karaoke: ['노래방', 'Karaoke', 'mic'], boardgame: ['보드게임카페', 'Board games', 'dice'], escape: ['방탈출', 'Escape room', 'key'],
  game: ['오락실', 'Arcade', 'joystick'], bowling: ['볼링장', 'Bowling', 'bowling'], billiards: ['당구장', 'Billiards', 'bowling'],
  comic: ['만화카페', 'Comic cafe', 'book'], photo: ['셀프 사진관', 'Photo booth', 'camera'], cinema: ['영화관', 'Cinema', 'film'],
  walk: ['산책', 'Night walk', 'walk'], exhibit: ['전시', 'Exhibition', 'frame'], popup: ['팝업', 'Pop-up', 'bag'],
  climbing: ['클라이밍', 'Climbing', 'climbing'], vr: ['VR방', 'VR arcade', 'vr'], screen_baseball: ['스크린야구', 'Screen baseball', 'screen_baseball'],
  crane: ['인형뽑기', 'Claw machines', 'crane'], craft: ['공방 체험', 'Craft class', 'craft'], pingpong: ['탁구장', 'Table tennis', 'pingpong'],
};
export const isActivity = (kind) => Object.prototype.hasOwnProperty.call(ACT, kind);
/** {kind: [ko, en]} — 기존 KIND_WORD 표에 펼쳐 넣는다. */
export const ACT_WORD = Object.fromEntries(Object.entries(ACT).map(([k, v]) => [k, [v[0], v[1]]]));
/** {kind: 한국어} — 한국어만 쓰는 표(KIND_KO·KIND_SHORT)에 펼쳐 넣는다. */
export const ACT_KO = Object.fromEntries(Object.entries(ACT).map(([k, v]) => [k, v[0]]));
/** {kind: 핀 아이콘 이름} — routes-map PIN_ICON 에 펼쳐 넣는다. */
export const ACT_PIN = Object.fromEntries(Object.entries(ACT).map(([k, v]) => [k, v[2]]));

/** 종류 한 단어: 코인노래방이면 '코인노래방', 아니면 '노래방'·'볼링장'. 놀거리가 아니면 ''. */
export function actWord(s) {
  const a = s && ACT[s.poi_kind];
  if (!a) return '';
  if (s.poi_kind === 'karaoke' && /코인/.test(`${s.name_ko || s.name || ''} ${s.biz || ''} ${s.category_name || ''}`)) return tt('코인노래방', 'Coin karaoke');
  return tt(a[0], a[1]);
}
/** 타임라인 말 '코인노래방 1시간'(서버 activity_label). 없으면 ''. */
export const actLabel = (s) => (s && s.activity && s.activity_label ? String(s.activity_label) : '');
/** 가격 기준 줄: '1인 6,000원 · 1시간 기준', 무료면 '무료'. 놀거리가 아니면 ''. */
export function actPriceLine(s) {
  if (!s || !s.activity) return '';
  const pp = Number(s.price_pp) || 0;
  if (pp <= 0) return tt('무료', 'Free');
  const n = pp.toLocaleString('ko-KR');
  return [tt(`1인 ${n}원`, `₩${pp.toLocaleString('en-US')} per person`), s.price_unit || ''].filter(Boolean).join(' · ');
}
const hhmm = (iso) => { const m = /T(\d{2}):(\d{2})/.exec(String(iso || '')); return m ? `${m[1]}:${m[2]}` : ''; };
/** 영업 줄: 종류 기본값이면 '보통 02:00까지 (종류 기준)', 공식 시각이면 '23:00까지'. 없으면 ''. */
export function actHoursLine(s) {
  if (!s || !s.activity || !s.closes) return '';
  const t = hhmm(s.closes);
  if (s.hours_source === 'kind_default') return tt(`보통 ${t}까지 열어요 (업종 기준, 가기 전 확인)`, `Usually open until ${t} (typical hours, check before going)`);
  return tt(`${t}까지 열어요`, `Open until ${t}`);
}
