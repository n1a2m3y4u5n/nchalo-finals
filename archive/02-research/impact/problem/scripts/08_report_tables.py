"""results.json → 보고서용 마크다운 표 조각(out/report_tables_v2.md). 숫자를 손으로 옮기지 않기 위한 도우미."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

R = C.json.load(open(C.HERE / "results.json", encoding="utf-8"))
D = R["dose_response"]
out = []


def f(v, pct=True, d=1, sign=""):
    if v is None or v[0] is None:
        return "-"
    if pct:
        return f"{sign}{100 * v[0]:.{d}f}% [{100 * v[1]:.{d}f}, {100 * v[2]:.{d}f}]"
    return f"{sign}{v[0]:.{d}f} [{v[1]:.{d}f}, {v[2]:.{d}f}]"


def f0(v, pct=True, d=1, sign=""):
    if v is None or v[0] is None:
        return "-"
    return f"{sign}{100 * v[0]:.{d}f}%" if pct else f"{sign}{v[0]:.{d}f}"


AD = ["0.010", "0.030", "0.050", "0.100", "0.200", "0.300"]
for sc in ("main_concert", "main_baseball"):
    out.append(f"\n### 표: {R['scenarios'][sc]}\n")
    out.append("| 채택률 | 실제 구매자 B | 따른 비율 φ | 역 15분 피크 | 줄 생긴 밤 비율 | 줄 생긴 밤 최대 줄 | 줄 인·분 | 구매자 피크 창 진입 | 동승 성사(따른 구매자) | 확산 골목 비중 | eli_dest | 좌석 없어 돌려보냄 | 막차 이후 |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for a in AD:
        x = D[sc][a]
        q = x["queue_nights"]
        out.append(f"| {float(a) * 100:g}% | {f(x['B_real'], False, 0)} | {f0(x['follow_share_of_pop'])} | **{f(x['red_peak15'], sign='−')}** | "
                   f"{100 * x['share_nights_with_queue']:.0f}% | {f(q['red_qmax'], sign='−', d=0)} | {f0(q['red_qpm'], sign='−')} | "
                   f"{f0(x['base_buyer_in_peak'])} → {f(x['nch_buyer_in_peak'])} | {f(x['match_follow_real'], d=0)} | "
                   f"{f0(x['nch_disp_share'], d=0)} | {f(x['d_eli_dest_pp'], False, 2, '+')}%p | {f(x['turned_share'])} | {f0(x['lasttrain_after_share'])} |")
out.append("\n### 표: 고베·완전 순응 비교 (공연)\n")
out.append("| 채택률 | 고베 φ | 고베 15분 피크 | 고베 동승 | 완전 φ | 완전 15분 피크 | 완전 동승 |")
out.append("|---|---|---|---|---|---|---|")
for a in AD:
    k, fu = D["kobe_concert"][a], D["full_concert"][a]
    out.append(f"| {float(a) * 100:g}% | {f0(k['follow_share_of_pop'])} | {f(k['red_peak15'], sign='−')} | {f(k['match_follow_real'], d=0)} | "
               f"{f0(fu['follow_share_of_pop'])} | {f(fu['red_peak15'], sign='−')} | {f(fu['match_follow_real'], d=0)} |")
out.append("\n### 표: 엔진 자체 지표(엔진 그대로, 시드 평균, c=0.75)\n")
out.append("| 행사 | 채택률 | 역 15분 피크 | 앵커 피크 | 동승(따른 구매자) | 돌려보냄 | 막차 이후 | 막차로 체류 자름 | 깨진 동승 | 퇴장 분포 | 골목 구 |")
out.append("|---|---|---|---|---|---|---|---|---|---|---|")
for ev in ("ev-002", "ev-001", "ev-005"):
    e = R["engine_as_is"].get(ev)
    if not e:
        continue
    for a in ("0.010", "0.030", "0.100", "0.200", "0.300"):
        x = e["by"].get(f"{a}|0.75")
        if not x:
            continue
        out.append(f"| {ev} ({e['venue_station']}) | {float(a) * 100:g}% | {f(x['station_peak_15min_pct'], sign='−')} | {f0(x['anchor_peak_pct'], sign='−')} | "
                   f"{f0(x['match_among_followers'], d=0)} | {f0(x['turned_away_share'])} | {f0(x['after_last_train_share'])} | "
                   f"{f0(x['retimed_share'], d=0)} | {f0(x['lost_share'], d=0)} | {x['calibration']} | {x['district']} |")
out.append("\n### 따른 구매자(동승 미성사)가 승차한 역 비중 (c=0.75 전 채택률 합)\n")
for ev in ("ev-002", "ev-001", "ev-005"):
    e = R["engine_as_is"].get(ev)
    if e:
        out.append(f"- {ev}: " + ", ".join(f"{k} {100 * v:.0f}%" for k, v in list(e["follower_boarding_stations"].items())[:9]))
out.append("\n### 문턱\n")
out.append("```\n" + C.json.dumps(R["thresholds_min_adoption"], ensure_ascii=False, indent=1)[:4000] + "\n```")
out.append("\n### 이론 대 MC\n```\n" + C.json.dumps(R["theory"]["theory_vs_mc_queue"], ensure_ascii=False, indent=1) + "\n```")
out.append("\n### 예측\n")
for p in R["predictions"]:
    out.append(f"- {p['id']} | {p['prediction']} | 고베 {p['kobe']} | {p['detectable']}")
(C.OUT / "report_tables_v2.md").write_text("\n".join(out), encoding="utf-8")
print("\n".join(out))
