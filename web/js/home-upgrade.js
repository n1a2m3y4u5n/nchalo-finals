// 귀가 지하철 구간 승급: plan 때 카카오 호출 횟수 한도로 자체 라우터(역 사이 직선)에 떨어진 패키지를,
// 열어 볼 때 서버가 카카오 실제 선로 경로로 올려 준다(POST /api/plans/{plan}/packages/{pkg}/home-route, server/home_upgrade.py).
import { api } from './api.js';

const route = (pkg) => {
  const hp = pkg && (pkg.home_plan || (pkg.ride_home && pkg.ride_home.home_plan));
  return hp && hp.mode === 'subway' ? (hp.route || {}) : null;
};

/** 귀가가 지하철이고 그 경로가 자체 계산(local)·근사(approx)·구간 없음이면 승급 대상. */
export function needsUpgrade(pkg) {
  const r = route(pkg);
  return !!(pkg && pkg.plan_id && r && (r.approx || !r.sections || r.source === 'local' || r.source === 'approx'));
}

const seen = new Map(); // plan_id|package_id → Promise (같은 패키지는 이 탭에서 한 번만 묻는다)

/** 승급된 패키지(plan_id 유지)를 돌려준다. 대상이 아니거나 못 올렸으면 null. */
export function upgradeHome(pkg) {
  if (!needsUpgrade(pkg)) return Promise.resolve(null);
  const key = `${pkg.plan_id}|${pkg.id}`;
  if (!seen.has(key)) {
    seen.set(key, api.post(`/api/plans/${encodeURIComponent(pkg.plan_id)}/packages/${encodeURIComponent(pkg.id)}/home-route`, {})
      .then((res) => {
        const np = res && res.package;
        if (!np) return null;
        const out = { ...np, plan_id: pkg.plan_id, preference: pkg.preference || null };
        return needsUpgrade(out) ? null : out;
      })
      .catch(() => null));
  }
  return seen.get(key);
}
