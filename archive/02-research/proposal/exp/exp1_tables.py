"""out/exp1_forecast.json → 보고서용 마크다운 표(표준 출력). 사용: python -P research/proposal/exp/exp1_tables.py"""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
d = json.load(open(Path(__file__).resolve().parent / "out" / "exp1_forecast.json", encoding="utf-8"))
D = d["data"]
print(f"기간 {D['obs_period'][0]} ~ {D['obs_period'][1]} ({D['hours_observed']}시간), 장소 {D['n_places']}, 발행 회차 {D['n_issue_cycles']}, "
      f"쌍 {D['n_pairs']}, 로컬 {D['local_rows']}행 + 클라우드 {D['cloud_rows']}행, 미래 목표 {D['pending_future_targets']}, "
      f"관측 없음 {D['unmatched_no_obs_within_tol']}, 중복 발행 제외 {D['duplicate_issues_dropped']}")
o = d["overall"]
s, p = o["seoul"], o["persistence"]
print(f"\n전체: 서울 MAE {s['mae']:.0f} MAPE {s['mape_pct']:.1f}% WAPE {s['wape_pct']:.1f}% [{s['wape_ci'][0]:.1f}, {s['wape_ci'][1]:.1f}] "
      f"bias {s['bias']:.0f} 단계 {100*s['level_acc']:.1f}% ±1 {100*s['level_within1']:.1f}% | 지속 WAPE {p['wape_pct']:.1f}% "
      f"[{p['wape_ci'][0]:.1f}, {p['wape_ci'][1]:.1f}] 단계 {100*p['level_acc']:.1f}% | skill {o['skill_vs_persistence']:.3f} "
      f"[{o['skill_ci'][0]:.3f}, {o['skill_ci'][1]:.3f}] | 범위 완전 일치 {d['level_label_consistency']['n_same_population']/D['n_pairs']*100:.1f}%")
print("\n| h | 쌍 | 평균 리드(분) | 서울 MAE(명) | 서울 MAPE | 서울 WAPE | 서울 단계 일치 | 지속 WAPE | 지속 단계 일치 | 지속 대비 skill [95%] |")
print("|---|---|---|---|---|---|---|---|---|---|")
for r in d["by_horizon"]:
    s, p = r["seoul"], r["persistence"]
    print(f"| {r['h']} | {r['n']:,} | {r['lead_min_mean']:.0f} | {s['mae']:.0f} | {s['mape_pct']:.1f}% | {s['wape_pct']:.1f}% | "
          f"{100*s['level_acc']:.1f}% | {p['wape_pct']:.1f}% | {100*p['level_acc']:.1f}% | {r['skill_vs_persistence']:.2f} "
          f"[{r['skill_ci'][0]:.2f}, {r['skill_ci'][1]:.2f}] |")
print("\n| 장소 유형 | 장소 | 서울 MAPE | 서울 WAPE | 서울 단계 일치 | 지속 WAPE | skill |")
print("|---|---|---|---|---|---|---|")
for c, v in d["by_category"].items():
    print(f"| {c} | {v['n_places']} | {v['seoul']['mape_pct']:.1f}% | {v['seoul']['wape_pct']:.1f}% | {100*v['seoul']['level_acc']:.1f}% | "
          f"{v['persistence']['wape_pct']:.1f}% | {v['skill_vs_persistence']:.2f} |")
print("\n| 목표 시각(KST) | 서울 MAPE | 서울 WAPE | 편향(명) | 지속 WAPE | skill |")
print("|---|---|---|---|---|---|")
for c, v in d["by_target_hour_block"].items():
    print(f"| {c}시 | {v['seoul']['mape_pct']:.1f}% | {v['seoul']['wape_pct']:.1f}% | {v['seoul']['bias']:+.0f} | "
          f"{v['persistence']['wape_pct']:.1f}% | {v['skill_vs_persistence']:.2f} |")
print("\n| 지역 | 장소 | 서울 MAPE | 서울 WAPE | 서울 단계 일치 | 지속 WAPE | skill | 18~24시 서울 WAPE | 18~24시 지속 WAPE |")
print("|---|---|---|---|---|---|---|---|---|")
for c, v in d.get("by_area", {}).items():
    ev = v.get("evening_18_24") or {}
    print(f"| {c} | {v['n_places']} | {v['seoul']['mape_pct']:.1f}% | {v['seoul']['wape_pct']:.1f}% | {100*v['seoul']['level_acc']:.1f}% | "
          f"{v['persistence']['wape_pct']:.1f}% | {v['skill_vs_persistence']:.2f} | "
          f"{ev.get('seoul', {}).get('wape_pct', float('nan')):.1f}% | {ev.get('persistence', {}).get('wape_pct', float('nan')):.1f}% |")
y = d["yesterday_baseline"]
if y.get("n"):
    print(f"\n어제 같은 시각: n {y['n']} 장소 {y['n_places']} 목표 {y['targets']} | 서울 WAPE {y['seoul']['wape_pct']:.1f}% 단계 "
          f"{100*y['seoul']['level_acc']:.1f}% | 어제 WAPE {y['yesterday']['wape_pct']:.1f}% 단계 {100*y['yesterday']['level_acc']:.1f}% | "
          f"지속 WAPE {y['persistence']['wape_pct']:.1f}% 단계 {100*y['persistence']['level_acc']:.1f}%")
else:
    print("\n어제 같은 시각: 쌍 없음")
c = d["correction_half_split"]
print(f"\n보정(전반 적합 {c['train_pairs']}쌍 → 후반 {c['test_pairs']}쌍, 분할 {c['split_issue_time']})")
print("| 방법 | 후반부 WAPE [95%] | MAE(명) | 편향(명) | 원 예측 대비 WAPE 개선 [95%] |")
print("|---|---|---|---|---|")
for k, name in [("seoul_raw", "서울 예측 그대로"), ("persistence", "지속"), ("bias_additive_per_place", "장소별 가법 편향"),
                ("bias_multiplicative_per_place", "장소별 승법 편향"), ("bias_mult_per_place_x_h", "장소×지평 승법 편향"),
                ("blend_seoul_persistence_by_h", "예측·지속 혼합(지평별 가중)")]:
    v = c[k]
    imp = v.get("improve_vs_raw_ci")
    print(f"| {name} | {v['wape_pct']:.1f}% [{v['wape_ci'][0]:.1f}, {v['wape_ci'][1]:.1f}] | {v['mae']:.0f} | {v['bias']:+.0f} | "
          + (f"{-imp[1]:+.1f} ~ {-imp[0]:+.1f}%p" if imp else "—") + " |")
print(f"혼합 가중(서울 예측 몫) {c['blend_weight_on_seoul_by_h']}")
r = c["reverse_split"]
print(f"역방향(후반 적합→전반 평가) 서울 {r['seoul_raw_wape']:.1f}% 승법 {r['mult_wape']:.1f}% 지속 {r['persistence_wape']:.1f}%")
on = d["correction_online_causal"]
print(f"온라인 인과 보정 n {on['n']}: 서울 {on['seoul_raw']['wape_pct']:.1f}% → 보정 {on['online_mult']['wape_pct']:.1f}% "
      f"(개선 CI {on['improve_wape_ci']}), 지속 {on['persistence']['wape_pct']:.1f}%")
L = d["level_recalibration"]
print(f"\n단계 재산출 n {L['n']}: 서울 단계 {100*L['seoul_label_acc']:.1f}% [{100*L['seoul_label_acc_ci'][0]:.1f}, {100*L['seoul_label_acc_ci'][1]:.1f}] → "
      f"재산출 {100*L['relevel_acc']:.1f}% [{100*L['relevel_acc_ci'][0]:.1f}, {100*L['relevel_acc_ci'][1]:.1f}], 지속 {100*L['persistence_acc']:.1f}% | "
      f"관측 단계 규칙 모호 {100*L['observed_level_rule_ambiguous_share']:.1f}% | 붐빔 이상 n {L['busy_obs_n']}: 재현율 서울 "
      f"{100*L['busy_recall_seoul_label']:.0f}% → {100*L['busy_recall_relevel']:.0f}%, 정밀도 {100*L['busy_precision_seoul_label']:.0f}% → "
      f"{100*L['busy_precision_relevel']:.0f}%")
lc = d["level_label_consistency"]
print(f"같은 인구 범위 {lc['n_same_population']}쌍 중 단계 다름 {100*lc['level_differs_share']:.1f}%, 예측 단계가 더 높음 "
      f"{100*lc['forecast_level_higher_share']:.1f}%")
