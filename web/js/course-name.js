// 코스(패키지) 이름 한 곳(#activity-variety): 엔진이 실제 정거장 종류로 지은 이름('노래방 패키지', '디저트 곁들인 노래방 패키지').
// 상세·코스 고르기·홈 카드·내 예약·AI 상담 카드가 모두 이 함수를 쓴다. 이름이 없는 예전 패키지는 '' 를 돌려 각 화면이 예전 제목을 쓴다.
import { getLang } from './i18n.js';

const en = () => getLang() === 'en';

/** 패키지(또는 예약 스냅숏) 이름. 없으면 ''. */
export function courseName(p) {
  if (!p) return '';
  return (en() ? p.package_name_en : p.package_name_ko) || p.package_name || '';
}

/** 여러 요청에서 모은 안들(홈 후보)에 서로 다른 이름: 앞에서 쓴 이름이면 엔진이 준 다음 이름(덧붙인 한마디)으로. */
export function uniqueCourseNames(pkgs) {
  const used = new Set();
  return (pkgs || []).map((p) => {
    const opts = [courseName(p), ...((p && (en() ? p.package_name_alts_en : p.package_name_alts)) || [])].filter(Boolean);
    const name = opts.find((o) => !used.has(o)) || opts[0] || '';
    if (name) used.add(name);
    return name;
  });
}
