"""E1-09. results.json → 보고서용 마크다운 표 조각(out/tables.md). 손으로 옮겨 적다 틀리지 않게 한다.

실행: python -P scripts/09_tables.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = json.loads((ROOT / "results.json").read_text(encoding="utf-8"))
S = R["scenarios"]
A = list(S.keys())


def f(v, unit=1.0, d=1, pct=False):
    lo, md, hi = (x / unit for x in v)
    if pct:
        return f"{md:.{d}f}% [{lo:.{d}f}~{hi:.{d}f}]"
    return f"{md:,.{d}f} [{lo:,.{d}f}~{hi:,.{d}f}]"


def row(label, key, unit=1.0, d=1, pct=False, sub=None):
    cells = []
    for a in A:
        v = S[a][key] if sub is None else S[a][key][sub]
        cells.append(f(v, unit, d, pct))
    return f"| {label} | " + " | ".join(cells) + " |"


L = []
L.append("| 지표 (시범 1년, 잠실종합운동장) | " + " | ".join(f"이용률 {float(a):.0%}" for a in A) + " |")
L.append("|---|" + "---|" * len(A))
L += [
    row("패키지 판매(건)", "packages", 1, 0),
    row("추가 체류자(사중손실 제외, 명)", "induced_stayers", 1, 0),
    row("체류율(서비스 로그 기준, %) (현재 ELI 3.50%)", "eli_with_pct", 1, 2),
    row("역 대기 인원·시간 감소(만 인·시)", "queue_person_hours_saved", 1e4, 2),
    row("역 대기 총량 감소율(%)", "queue_cut_pct", 1, 1, True),
    row("대기 2,000명 초과 구간 감소율(%)", "dense_cut_pct", 1, 1, True),
    row("구매자 동승 성사율(%)", "match_rate_adopters", 0.01, 0, True),
    row("확산 골목 결제(총, 억 원)", "spend_gross", 1e8, 2),
    row("확산 골목 순증(억 원)", "spend_alley_net", 1e8, 2),
    row("자치구(송파) 순증(억 원)", "spend_gu_net", 1e8, 2),
    row("서울 순증(억 원)", "spend_seoul_net", 1e8, 2),
    row("서울 부가가치 유발(억 원)", "io_va", 1e8, 2),
    row("서울 취업 유발(명·년)", "io_jobs", 1, 1),
    row("편익 합계(억 원)", "benefits", 1e8, 2),
    row("실질 비용 합계(억 원)", "costs", 1e8, 2),
    row("순현재가치 NPV(억 원)", "pilot_npv", 1e8, 2),
    row("B/C (패키지만)", "pilot_bc", 1, 2),
    row("B/C (+주최 계약형 퇴장 분산)", "pilot_bc_with_exit", 1, 2),
    row("3년 서울 확산 NPV(억 원, 패키지만)", "rollout_npv", 1e8, 1),
    row("3년 서울 확산 B/C (패키지만)", "rollout_bc", 1, 2),
    row("3년 서울 확산 B/C (+퇴장 분산)", "rollout_bc_with_exit", 1, 2),
    row("고베 하한: 시범 B/C (패키지만)", "kobe_pilot_bc", 1, 2),
    row("고베 하한: 3년 B/C (+퇴장 분산)", "kobe_rollout_bc_with_exit", 1, 2),
]
e2 = []
for a in A:
    v = S[a].get("e2_red_peak15")
    e2.append(f"−{100*v[0]:.1f}% [{100*v[1]:.1f}~{100*v[2]:.1f}]" if v else "—")
L.append("| (참고) E2 역 15분 피크 감소 | " + " | ".join(e2) + " |")
e2 = []
for a in A:
    v = S[a].get("e2_eli_v2_pp")
    e2.append(f"+{v[0]:.2f}%p [{v[1]:.2f}~{v[2]:.2f}]" if v else "—")
L.append("| (참고) E2 역 승차 ELI v2 상승 | " + " | ".join(e2) + " |")
L.append("| P(B/C>1) 시범 패키지만 / +퇴장 / 3년 패키지만 | " + " | ".join(
    f"{S[a]['pilot_p_bc_gt1']:.0%} / {S[a]['pilot_p_bc_gt1_with_exit']:.0%} / {S[a]['rollout_p_bc_gt1']:.0%}" for a in A) + " |")
out = ["## 요약표", *L, ""]

# CBA 표 (a=3%)
s = S["0.03"]
cba = [("역 대기: 다른 이용객 외부편익", "b_queue_ext"), ("역 대기: 빠진 사람 자신(½)", "b_queue_own_half"),
       ("동승 귀가 소비자잉여", "b_cs_ride"), ("신규 골목 소비의 순가치(WTP − 한계비용)", "b_new_consumption"),
       ("서울 다른 가게 매출 잠식(전위)", "b_displacement"), ("택시 빈차 접근 감소", "b_deadhead"), ("CO2 (순 주행거리 증가)", "b_env"),
       ("**편익 합계**", "benefits"), ("플랫폼 고정비", "c_platform_fixed"), ("이용자 획득(마케팅)", "c_marketing"),
       ("결제·CS·클라우드", "c_platform_var"), ("시·구 행정 + 상인 가맹", "c_city_merchant"), ("**비용 합계**", "costs"),
       ("**NPV (4.5%, 반기 할인)**", "pilot_npv")]
out.append("## CBA 표 (a=3%)")
out.append("| 항목 | 중앙값 | 90% 구간 |")
out.append("|---|---|---|")
for lab, k in cba:
    lo, md, hi = s[k]
    out.append(f"| {lab} | {md/1e8:,.2f}억 | {lo/1e8:,.2f} ~ {hi/1e8:,.2f}억 |")
out.append("")
out.append("## 이전(transfer) (a=3%)")
for k, v in s["transfers"].items():
    out.append(f"| {k} | {v[1]/1e8:,.2f}억 | {v[0]/1e8:,.2f} ~ {v[2]/1e8:,.2f}억 |")
out.append("")
out.append("## 이해관계자 (a=3%)")
for k, v in s["ledger"].items():
    out.append(f"| {k} | {v[1]/1e8:,.2f}억 | {v[0]/1e8:,.2f} ~ {v[2]/1e8:,.2f}억 |")
out.append("")
X = R["exit_module_pilot"]
out.append("## 퇴장 모듈 1회")
for k, v in X.items():
    out.append(f"| {k} | {v[1]:,.3g} | {v[0]:,.3g} ~ {v[2]:,.3g} |")
out.append("")
out.append("## 손익분기")
out.append(json.dumps(R["break_even_adoption"]["package_only"], ensure_ascii=False))
out.append(json.dumps(R["break_even_adoption"]["with_exit_module"], ensure_ascii=False))
out.append(json.dumps(R["break_even_conversion"], ensure_ascii=False))
out.append("## 토네이도")
for r in R["tornado"]["package_a3"]["rows"][:10]:
    out.append(f"| {r['param']} | {r['p10']:,.3g} ~ {r['p90']:,.3g} | {r['npv_at_p10']/1e8:,.2f} | {r['npv_at_p90']/1e8:,.2f} | {r['swing']/1e8:,.2f} | {r['label']} |")
out.append(f"base {R['tornado']['package_a3']['base_npv_median_params']/1e8:.2f}")
for r in R["tornado"]["with_exit_a3"]["rows"][:10]:
    out.append(f"| X {r['param']} | {r['npv_at_p10']/1e8:,.2f} | {r['npv_at_p90']/1e8:,.2f} | {r['swing']/1e8:,.2f} |")
out.append(f"base X {R['tornado']['with_exit_a3']['base_npv_median_params']/1e8:.2f}")
out.append(json.dumps(R["tornado"]["spearman_package_a3"], ensure_ascii=False))
out.append("## 기타")
for a in A:
    out.append(f"{a}: per pkg B {S[a]['per_package_benefit'][1]:,.0f} C {S[a]['per_package_cost'][1]:,.0f}; seoul share {S[a]['seoul_net_share_of_gross']}; "
               f"uplift ann {S[a]['alley_uplift_annual_pct']} night {S[a]['alley_uplift_event_night_pct']}; naive prod {S[a]['io_naive_prod'][1]/1e8:.2f} jobs {S[a]['io_naive_jobs'][1]:.1f}; "
               f"io prod {S[a]['io_prod'][1]/1e8:.2f}; dvkt {S[a]['dvkt_km'][1]:,.0f} co2 {S[a]['dco2_t'][1]:.1f}; eli needed {S[a]['eli_target6_adoption_needed']}; "
               f"qh base {S[a]['queue_person_hours_base']}; roll pkgs {[round(x[1]) for x in S[a]['rollout_packages_by_year']]}; roll npv x {S[a]['rollout_npv_with_exit'][1]/1e8:.1f}; roll pvb {S[a]['rollout_pv_benefit'][1]/1e8:.1f} pvc {S[a]['rollout_pv_cost'][1]/1e8:.1f}")
(ROOT / "out" / "tables.md").write_text("\n".join(out), encoding="utf-8")
print("\n".join(out))
