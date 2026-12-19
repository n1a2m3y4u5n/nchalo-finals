"""Part 1 재현: E2 몬테카를로(03_montecarlo.py → 06_summarize.py)를 원본 출력을 건드리지 않고 다시 돌린다.

research/impact/problem/scripts/common.py 의 OUT·FIG·HERE 를 research/proposal/exp/rerun_e2/ 로 바꿔 끼운 뒤
runpy 로 원본 스크립트를 그대로 실행한다(스크립트·엔진 무수정). 큰 입력(*.pkl, *.npy)은 하드링크(읽기 전용으로만 씀),
나머지 입력은 복사. 끝나면 새 results.json 과 원본의 핵심 숫자를 비교해 out/exp0_rerun_e2_mc.json 에 적는다.
사용: python -P research/proposal/exp/exp0_rerun_e2_mc.py
"""
import json, os, runpy, shutil, sys, time
from pathlib import Path

EXP = Path(__file__).resolve().parent
PROJ = EXP.parents[2]
SRC = PROJ / "research" / "impact" / "problem"
DST = EXP / "rerun_e2"
for d in ("out", "figures"):
    (DST / d).mkdir(parents=True, exist_ok=True)
for f in (SRC / "out").iterdir():
    t = DST / "out" / f.name
    if f.is_dir():
        if not t.exists():
            shutil.copytree(f, t)
        continue
    if t.exists():
        continue
    if f.suffix in (".pkl", ".npy"):
        os.link(f, t)
    else:
        shutil.copy2(f, t)
sys.path.insert(0, str(SRC / "scripts"))
import common as C  # noqa: E402
C.OUT, C.FIG, C.HERE = DST / "out", DST / "figures", DST
t0 = time.time()
for name in ("03_montecarlo.py", "06_summarize.py"):
    print("RUN", name, flush=True)
    runpy.run_path(str(SRC / "scripts" / name), run_name="__main__")
    print("done", name, round(time.time() - t0), "s", flush=True)
old = json.load(open(SRC / "results.json", encoding="utf-8"))
new = json.load(open(DST / "results.json", encoding="utf-8"))
cmp = {}
for sc in ("main_concert", "main_baseball", "kobe_concert"):
    for a in ("0.030", "0.100", "0.300"):
        for k in ("red_peak15", "match_follow_real", "nch_buyer_in_peak", "base_buyer_in_peak", "d_eli_dest_pp"):
            o, n = old["dose_response"][sc][a].get(k), new["dose_response"][sc][a].get(k)
            cmp[f"{sc}|{a}|{k}"] = {"old": o, "new": n,
                                    "max_abs_diff": max(abs(x - y) for x, y in zip(o, n)) if o and n else None}
cmp["thresholds_old"] = old["thresholds_min_adoption"]["peak15_-5%_median"]
cmp["thresholds_new"] = new["thresholds_min_adoption"]["peak15_-5%_median"]
(EXP / "out").mkdir(exist_ok=True)
(EXP / "out" / "exp0_rerun_e2_mc.json").write_text(json.dumps(cmp, ensure_ascii=False, indent=1), encoding="utf-8")
print("max diff overall", max(v["max_abs_diff"] for v in cmp.values() if isinstance(v, dict) and v.get("max_abs_diff") is not None))
