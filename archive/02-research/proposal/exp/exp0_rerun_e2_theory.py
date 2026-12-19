"""Part 1 재현: E2 이론·검정력 스크립트(04a 대기행렬·비크리, 04b 동승 가능성, 05 검정력)를 격리 폴더에서 다시 돌려
원본 JSON 과 값 단위로 비교한다(원본·엔진 무수정, common.OUT/FIG/HERE 를 바꿔 끼움).
사용: python -P research/proposal/exp/exp0_rerun_e2_theory.py
"""
import json, os, runpy, shutil, sys, time
from pathlib import Path

EXP = Path(__file__).resolve().parent
PROJ = EXP.parents[2]
SRC = PROJ / "research" / "impact" / "problem"
DST = EXP / "rerun_e2_theory"
for d in ("out", "figures"):
    (DST / d).mkdir(parents=True, exist_ok=True)
for f in (SRC / "out").iterdir():
    t = DST / "out" / f.name
    if f.is_dir() or t.exists():
        continue
    if f.suffix in (".pkl", ".npy"):
        os.link(f, t)
    else:
        shutil.copy2(f, t)
sys.path.insert(0, str(SRC / "scripts"))
import common as C  # noqa: E402
C.OUT, C.FIG, C.HERE = DST / "out", DST / "figures", DST


def walk(a, b, path=""):
    """수치 차이 최대값과 다른 경로 수."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = (0.0, 0)
        for k in set(a) | set(b):
            if k in ("built_at", "generated_at", "date", "elapsed_s"):
                continue
            if k not in a or k not in b:
                out = (out[0], out[1] + 1)
                continue
            m, n = walk(a[k], b[k], path + "/" + str(k))
            out = (max(out[0], m), out[1] + n)
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return (float("inf"), 1)
        out = (0.0, 0)
        for x, y in zip(a, b):
            m, n = walk(x, y, path)
            out = (max(out[0], m), out[1] + n)
        return out
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        d = abs(float(a) - float(b))
        return (d, int(d > 1e-9))
    return (0.0, int(a != b))


res = {}
t0 = time.time()
for name, outs in (("04a_queue_vickrey.py", ["theory_queue_vickrey.json"]),
                   ("04b_shareability.py", ["theory_shareability.json"]),
                   ("05_power.py", ["power.json"])):
    print("RUN", name, flush=True)
    t = time.time()
    try:
        runpy.run_path(str(SRC / "scripts" / name), run_name="__main__")
        ok = True
    except SystemExit:
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = repr(e)
    for o in outs:
        a = json.load(open(SRC / "out" / o, encoding="utf-8"))
        b = json.load(open(DST / "out" / o, encoding="utf-8"))
        mx, n = walk(a, b)
        res[o] = {"ok": ok, "max_abs_diff": mx, "n_diff_leaves": n, "seconds": round(time.time() - t)}
    print(name, res, flush=True)
(EXP / "out" / "exp0_rerun_e2_theory.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print("total", round(time.time() - t0), "s")
