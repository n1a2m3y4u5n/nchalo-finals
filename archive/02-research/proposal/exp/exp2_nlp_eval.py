"""exp2: 규칙 기반 한국어 요청 파서(engine.nlp.parse_request) 정확도 측정.

- 평가셋: app/engine/tests/data/nlp_eval.jsonl (exp2_build_nlp_eval.py 로 생성, split 은 파서 실행 전에 고정)
- LLM 보강은 끈다(NCHALO_NLP_LLM·ANTHROPIC_API_KEY 제거, use_llm=False). 네트워크 없음.
- 기준 시각 now = 2026-11-25T15:00:00+09:00 (수)
- 결과: research/proposal/exp/out/exp2_nlp.json

실행(저장소 루트 dopamine-seoul-24 에서):
  python -P research/proposal/exp/exp2_build_nlp_eval.py   # 평가셋 재생성(선택, 결정적)
  python -P research/proposal/exp/exp2_nlp_eval.py         # --show dev|test|all|none (실패 목록 콘솔 출력, 기본 dev)
패치 추정(--no-patch 로 끔)은 nlp.py 를 디스크에서 읽어 메모리 사본만 고친 비배포 추정치다.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

os.environ.pop("NCHALO_NLP_LLM", None)
os.environ.pop("ANTHROPIC_API_KEY", None)
try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[3]
APP = ROOT / "app"
sys.path.insert(0, str(APP))

from engine import data, geo, nlp  # noqa: E402

DATA = APP / "engine" / "tests" / "data" / "nlp_eval.jsonl"
OUT = Path(__file__).resolve().parent / "out" / "exp2_nlp.json"
NOW = "2026-11-25T15:00:00+09:00"
TODAY = "2026-11-25"
DEFAULTS = {"now": NOW, "use_llm": False}

CORE = ["area", "mode", "date", "venue", "party_size", "budget_per_person", "home_name", "duration_min", "lang"]
OPT = ["prefs", "gender", "late_ok", "distance_km", "start_poi"]
MATCH_KEY = {"area": "area", "party_size": "party_size", "budget_per_person": "budget_per_person",
             "duration_min": "duration_min", "home_name": "home", "distance_km": "distance_km"}
HOME_TOL_KM = 3.0
START_TOL_KM = 0.5
# 평가셋에 있지만 nlp.GAZ 에 없는 귀가지의 기준 좌표(행정 중심 근사)
EXTRA_HOME = {"동탄": (37.2006, 127.0727), "의정부": (37.7381, 127.0338)}


# ------------------------------------------------------------------ 유틸
def wilson(k: int, n: int, z: float = 1.959964) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def anyof(v):
    return v if isinstance(v, list) else [v]


def home_ll(name):
    if name in nlp.GAZ:
        return nlp.GAZ[name]
    return EXTRA_HOME.get(name)


def load_items():
    return [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]


# ------------------------------------------------------------------ 파서 출력 -> 슬롯 값
def extract(req: dict) -> dict:
    m = req["parsed"]["matched"]
    ev = data.event(req["event_id"]) if req.get("event_id") else None
    if req["mode"] == "event" and ev:
        d = ev["start"][:10]
    else:
        st = geo.parse_iso(req["start"])
        dd = st.date()
        if "time" in m and int(m["time"][:2]) < 5:   # 파서는 새벽 시각이면 다음날로 넘긴다 -> 원래 '그날 밤'으로 되돌림
            dd = dd - timedelta(days=1)
        d = dd.isoformat()
    sp = req.get("start_point")
    return {
        "area": req["area"], "mode": req["mode"], "date": d, "venue": ev.get("venue_code") if ev else None,
        "event_id": req.get("event_id"), "party_size": req["party_size"],
        "budget_per_person": req["budget_per_person"], "home": req.get("home"), "home_name": req.get("home_name"),
        "duration_min": req["duration_min"], "lang": req["lang"], "prefs": sorted(req.get("prefs") or []),
        "gender": req.get("gender"), "late_ok": bool(req.get("late_ok")), "distance_km": req.get("distance_km"),
        "start_point": sp, "matched": m,
    }


def source_of(slot: str, got: dict) -> str:
    m = got["matched"]
    if slot == "area":
        return "text" if "area" in m else ("event" if got["event_id"] else "default")
    k = MATCH_KEY.get(slot)
    if k:
        return "text" if k in m else "default"
    return "n/a"


# ------------------------------------------------------------------ 채점
def score_item(it: dict, got: dict) -> dict:
    e = it["expect"]
    m = got["matched"]
    res = {}

    def put(slot, status, exp, val, src="n/a"):
        res[slot] = {"status": status, "exp": exp, "got": val, "source": src}

    for slot in CORE + [s for s in OPT if s in e]:
        exp = e.get(slot)
        if slot == "mode":
            put(slot, "correct" if got["mode"] in anyof(exp) else "wrong", exp, got["mode"])
        elif slot == "lang":
            put(slot, "correct" if got["lang"] in anyof(exp) else "wrong", exp, got["lang"])
        elif slot == "date":
            if exp is None:
                if got["mode"] == "event" and got["event_id"]:
                    put(slot, "na", None, got["date"])          # 날짜 미지정 행사 = 가장 가까운 행사 선택(설계상 정상)
                else:
                    put(slot, "halluc" if got["date"] != TODAY else "ok_null", None, got["date"])
            else:
                ok = got["date"] in anyof(exp)
                src = "event" if got["event_id"] and got["mode"] == "event" else (
                    "default?" if got["date"] == TODAY else "text")
                put(slot, "correct" if ok else "wrong", exp, got["date"], src)
        elif slot == "venue":
            if exp is None:
                put(slot, "na", None, got["venue"])
            else:
                put(slot, "correct" if got["venue"] in anyof(exp) else "wrong", exp, got["venue"])
        elif slot == "home_name":
            if exp is None:
                put(slot, "halluc" if "home" in m else "ok_null", None, got["home_name"])
            else:
                h = got["home"]
                ok = False
                if h:
                    for nm in anyof(exp):
                        ll = home_ll(nm)
                        if ll and geo.haversine_km(ll[0], ll[1], h["lat"], h["lng"]) <= HOME_TOL_KM:
                            ok = True
                put(slot, "correct" if ok else "wrong", exp, got["home_name"], "text" if "home" in m else "default")
        elif slot in ("area", "party_size", "budget_per_person", "duration_min"):
            if exp is None:
                put(slot, "halluc" if MATCH_KEY[slot] in m else "ok_null", None, got[slot])
            else:
                put(slot, "correct" if got[slot] in anyof(exp) else "wrong", exp, got[slot], source_of(slot, got))
        elif slot == "prefs":
            req, may = set(e["prefs"]), set(e.get("prefs_may") or [])
            g = set(got["prefs"])
            if req:
                put(slot, "correct" if req <= g <= (req | may) else "wrong", sorted(req), sorted(g))
            else:
                put(slot, "halluc" if (g - may) else "ok_null", [], sorted(g))
        elif slot == "gender":
            if exp is None:
                put(slot, "halluc" if got["gender"] else "ok_null", None, got["gender"])
            else:
                put(slot, "correct" if got["gender"] == exp else "wrong", exp, got["gender"])
        elif slot == "late_ok":
            if exp:
                put(slot, "correct" if got["late_ok"] else "wrong", True, got["late_ok"])
            else:
                put(slot, "halluc" if "late_ok" in m else "ok_null", False, got["late_ok"])
        elif slot == "distance_km":
            if exp is None:
                put(slot, "halluc" if "distance_km" in m else "ok_null", None, got["distance_km"])
            else:
                ok = got["distance_km"] is not None and abs(float(got["distance_km"]) - exp) < 1e-6
                put(slot, "correct" if ok else "wrong", exp, got["distance_km"], source_of(slot, got))
        elif slot == "start_poi":
            p = data.place(exp)
            sp = got["start_point"]
            ok = bool(sp and p and geo.haversine_km(p["lat"], p["lng"], sp["lat"], sp["lng"]) <= START_TOL_KM)
            put(slot, "correct" if ok else "wrong", exp, sp.get("name") if sp else None)
    return res


# ------------------------------------------------------------------ 실패 범주(사후 오류 분석용 규칙)
VENUE_ALIAS = r"KSPO돔|올팍|종운|핸드볼경기장|올림픽홀|송리단길|롯데콘서트홀|롯데월드타워|야구|월드컵경기장|스타디움|Olympic Park|Sports Complex|Seokchon|Hangang Park|KSPO Dome"
EVENT_KIND_MISS = r"마켓|행사|연주회|연극|결승|카운트다운|오페라|콘써트|끝나고|끝나구"


def categorize(slot: str, r: dict, it: dict, got: dict) -> str:
    t = it["text"]
    tags = set(it["tags"])
    en = "en" in tags or "mixed" in tags
    st = r["status"]
    if slot == "mode":
        if re.search(r"런닝|콘써트", t):
            return "모드: 오타·변이형(런닝·콘써트)"
        if r["exp"] == "event" and got["mode"] != "event":
            return "모드: 행사 종류어 누락(마켓·행사·연주회·연극·결승·카운트다운)"
        if r["exp"] != "event" and got["mode"] == "event":
            return "모드: 행사 오탐(경기도→'경기' 등)"
        if r["exp"] != "running" and got["mode"] == "running":
            return "모드: 러닝 오탐('뛰지 않게' 등)"
        if r["exp"] == "running":
            return "모드: 러닝 동사 활용형(뛸) 미인식"
        if r["exp"] == "foreign":
            return "모드: 외국인 단서 누락('미국에서 온 친구')"
        return "모드: 기타"
    if slot == "date":
        if st == "halluc":
            return "날짜: 오탐"
        if re.search(r"다음\s*주", t):
            return "날짜: '다음 주 X요일' 미지원"
        if re.search(r"모레|낼|주말|이브|토욜", t):
            return "날짜: 구어 날짜(모레·낼·주말·이브·토욜) 미지원"
        if en and re.search(r"tomorrow|tonight|friday|saturday|dec\s*\d", t, re.I):
            return "날짜: 영어 날짜 표현 미지원"
        if re.search(r"\d{1,2}/\d{1,2}[가-힣]", t):
            return "날짜: 숫자 날짜 뒤 한글 붙음(12/20인데 → \\b 실패)"
        if got["mode"] == "event":
            return "날짜: 행사 오선택(동네명 '홍대'를 시설로 보고 다른 날 행사)"
        return "날짜: 기타"
    if slot == "venue":
        if got["mode"] != "event" or not got["event_id"]:
            return "장소: 행사 모드 실패로 행사 미선택"
        if re.search(VENUE_ALIAS, t, re.I):
            return "장소: 시설 별칭 누락(KSPO돔·올팍·종운·야구·송리단길·영어명 등)"
        return "장소: 날짜 오인으로 다른 행사 선택"
    if slot == "party_size":
        if st == "halluc":
            return "인원: 오탐"
        if re.search(r"\d+\s*인\s*\d|\d+인데", t):
            return "인원: 숫자+'인' 패턴 충돌(5인 1인당, 20인데)"
        if "party_plus_me" in tags:
            return "인원: 본인 포함 계산(친구 3명이랑=4)"
        if en:
            return "인원: 영어 표현(of us, me and my friend, just me, for 2)"
        if "party_size" in got["matched"]:
            return "인원: 수사 여러 개 중 첫 번째만 사용(동료 셋이랑 넷이서)"
        return "인원: 표현 누락(단독 '셋'·혼술·여자친구랑·친구 만나서 등)"
    if slot == "budget_per_person":
        if st == "halluc":
            return "예산: 오탐"
        if "budget_total" in tags:
            return "예산: 총액→1인 환산 실패"
        if en:
            return "예산: 영어 금액(30k·won each) 미지원"
        return "예산: 금액 표현 미지원(만오천원·3마넌)"
    if slot == "home_name":
        if st == "halluc":
            return "귀가지: 오탐"
        if "home_oov" in tags:
            return "귀가지: 지명 사전 밖(동탄·의정부)"
        if en:
            return "귀가지: 영어 표현(I live in·staying in·Home is) 미지원"
        return "귀가지: 귀가 표현 미지원"
    if slot == "duration_min":
        if st == "halluc":
            return "기간: 오탐"
        if "duration_range" in tags:
            return "기간: 시각 범위(6시부터 11시까지) 미해석"
        return "기간: 기타"
    if slot == "area":
        if st == "halluc":
            return "지역: 오탐"
        if got["mode"] == "event" and got["event_id"] and r["source"] == "event":
            return "지역: 행사 오선택으로 다른 지역"
        if r["source"] == "text":
            return "지역: 부분문자열 오탐(노래'방이'랑→방이동)"
        if en:
            return "지역: 영어 지명 미지원"
        return "지역: 지역어 사전 누락"
    if slot == "lang":
        return "언어: 판정 오류"
    if slot == "prefs":
        if st == "halluc" or set(r["got"]) - set(it["expect"]["prefs"]) - set(it["expect"].get("prefs_may") or []):
            return "취향: 오탐(시간대 '저녁'→맛집, '커피 한잔'→술)"
        return "취향: 어휘 누락(치맥·칵테일·먹자골목·걷고)"
    if slot == "start_poi":
        if r["got"] == "잠실한강공원":
            return "출발점: 일반어 '한강'이 먼저 매칭(망원·여의도 한강→잠실한강)"
        if en:
            return "출발점: 영어 지명 미지원"
        return "출발점: 별칭·모드 실패(올팍 등)"
    if slot == "distance_km":
        return "거리: 러닝 모드 실패로 미추출" if got["mode"] != "running" else "거리: 표현 미지원"
    if slot == "late_ok":
        return "막차무시: 영어 표현 미지원" if en else "막차무시: 표현 미지원"
    return f"{slot}: {'오탐' if st == 'halluc' else '오류'}"


# ------------------------------------------------------------------ 패치 추정(비배포, dev 실패만 보고 설계)
# nlp.py 원문을 읽어 메모리에서만 고친 사본 모듈을 만든다(디스크의 nlp.py·import 된 engine.nlp 는 그대로). 아래 build_patched.
PATCHED = None  # main() 에서 설정


def parse_patched(text: str, defaults: dict) -> dict:
    return PATCHED(text, defaults)


# ------------------------------------------------------------------ 집계
def summarize(rows: list[dict], slots: list[str]) -> dict:
    out = {}
    for s in slots:
        st = [r["slots"][s] for r in rows if s in r["slots"]]
        stated = [x for x in st if x["status"] in ("correct", "wrong")]
        nots = [x for x in st if x["status"] in ("halluc", "ok_null")]
        c = sum(x["status"] == "correct" for x in stated)
        rescued = sum(x["status"] == "correct" and x["source"] == "default" for x in stated)
        h = sum(x["status"] == "halluc" for x in nots)
        out[s] = {"stated_n": len(stated), "correct": c, "acc": round(c / len(stated), 4) if stated else None,
                  "correct_by_default": rescued,
                  "acc_extracted": round((c - rescued) / len(stated), 4) if stated else None,
                  "not_stated_n": len(nots), "halluc": h,
                  "halluc_rate": round(h / len(nots), 4) if nots else None}
    return out


def exact(rows, slots, no_default=False):
    k = 0
    for r in rows:
        ok = True
        for s in slots:
            x = r["slots"].get(s)
            if not x:
                continue
            if x["status"] in ("wrong", "halluc"):
                ok = False
            if no_default and x["status"] == "correct" and x["source"] == "default":
                ok = False
        k += ok
    return {"n": len(rows), "k": k, "rate": round(k / len(rows), 4) if rows else None, "wilson95": wilson(k, len(rows))}


def micro(rows, slots):
    c = w = h = z = 0
    for r in rows:
        for s in slots:
            x = r["slots"].get(s)
            if not x:
                continue
            c += x["status"] == "correct"
            w += x["status"] == "wrong"
            h += x["status"] == "halluc"
            z += x["status"] == "ok_null"
    return {"stated_n": c + w, "stated_acc": round(c / (c + w), 4) if c + w else None,
            "not_stated_n": h + z, "halluc_rate": round(h / (h + z), 4) if h + z else None,
            "stated_acc_wilson95": wilson(c, c + w)}


def run(items, parser, reps=5):
    rows = []
    for it in items:
        ts = []
        req = None
        for _ in range(reps):
            t0 = time.perf_counter()
            req = parser(it["text"], dict(DEFAULTS))
            ts.append((time.perf_counter() - t0) * 1000)
        assert req["parsed"].get("llm") is False, "LLM 보강이 켜져 있으면 안 됨"
        got = extract(req)
        sl = score_item(it, got)
        fails = [{"slot": s, "status": x["status"], "exp": x["exp"], "got": x["got"],
                  "category": categorize(s, x, it, got)}
                 for s, x in sl.items() if x["status"] in ("wrong", "halluc")]
        rows.append({"id": it["id"], "split": it["split"], "tags": it["tags"], "text": it["text"],
                     "slots": sl, "fails": fails, "ms": statistics.median(ts),
                     "parsed": {k: got[k] for k in ("area", "mode", "date", "venue", "event_id", "party_size",
                                                     "budget_per_person", "home_name", "duration_min", "lang",
                                                     "prefs", "gender", "late_ok", "distance_km")}})
    return rows


def report(rows):
    by = {"dev": [r for r in rows if r["split"] == "dev"], "test": [r for r in rows if r["split"] == "test"],
          "all": rows}
    rep = {}
    for k, rs in by.items():
        core_fail = Counter(f["category"] for r in rs for f in r["fails"] if f["slot"] in CORE)
        opt_fail = Counter(f["category"] for r in rs for f in r["fails"] if f["slot"] not in CORE)
        rep[k] = {"n": len(rs),
                  "core_slots": summarize(rs, CORE), "optional_slots": summarize(rs, OPT),
                  "core_micro": micro(rs, CORE), "optional_micro": micro(rs, OPT),
                  "exact_core": exact(rs, CORE), "exact_core_no_default": exact(rs, CORE, no_default=True),
                  "exact_all_slots": exact(rs, CORE + OPT),
                  "fail_categories_core": core_fail.most_common(), "fail_categories_optional": opt_fail.most_common(),
                  "by_mode_exact_core": {m: exact([r for r in rs if r["tags"][0] == m], CORE)
                                         for m in ("event", "daily", "running", "foreign")},
                  "by_style_exact_core": {s: exact([r for r in rs if r["tags"][1] == s], CORE)
                                          for s in ("std", "noisy", "en", "mixed")},
                  "latency_ms": {"median": round(statistics.median([r["ms"] for r in rs]), 3),
                                 "p95": round(sorted(r["ms"] for r in rs)[int(0.95 * (len(rs) - 1))], 3)}}
    return rep


def composition(items):
    tags = sorted({t for it in items for t in it["tags"]})
    comp = {t: {"dev": sum(t in it["tags"] and it["split"] == "dev" for it in items),
                "test": sum(t in it["tags"] and it["split"] == "test" for it in items)} for t in tags}
    comp["_total"] = {"dev": sum(it["split"] == "dev" for it in items),
                      "test": sum(it["split"] == "test" for it in items)}
    return comp


def print_table(name, rep):
    print(f"\n=== {name} ===")
    for k in ("dev", "test", "all"):
        r = rep[k]
        e = r["exact_core"]
        print(f"[{k}] n={r['n']} exact(core)={e['k']}/{e['n']}={e['rate']:.3f} CI{e['wilson95']} "
              f"| no-default {r['exact_core_no_default']['rate']:.3f} | all-slots {r['exact_all_slots']['rate']:.3f} "
              f"| stated acc {r['core_micro']['stated_acc']:.3f} halluc {r['core_micro']['halluc_rate']:.3f} "
              f"| median {r['latency_ms']['median']} ms")
    print("slot".ljust(18), "dev acc(n)".ljust(16), "test acc(n)".ljust(16), "all acc(n)".ljust(16), "halluc all")
    for s in CORE + OPT:
        cells = []
        for k in ("dev", "test", "all"):
            x = rep[k]["core_slots"].get(s) or rep[k]["optional_slots"].get(s)
            cells.append(f"{x['acc'] if x['acc'] is not None else '-'}({x['stated_n']})".ljust(16))
        x = rep["all"]["core_slots"].get(s) or rep["all"]["optional_slots"].get(s)
        print(s.ljust(18), *cells, f"{x['halluc']}/{x['not_stated_n']}", f"dflt={x['correct_by_default']}")


def main():
    global PATCHED
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", default="dev", choices=["dev", "test", "all", "none"])
    ap.add_argument("--no-patch", action="store_true")
    a = ap.parse_args()
    items = load_items()
    nlp.parse_request("warmup", dict(DEFAULTS))  # 데이터 캐시 적재
    t0 = time.perf_counter()
    rows = run(items, nlp.parse_request)
    wall = time.perf_counter() - t0
    rep = report(rows)
    print_table("current (rule-ko-v1, LLM off)", rep)
    if a.show != "none":
        print(f"\n--- failures ({a.show}) ---")
        for r in rows:
            if (a.show == "all" or r["split"] == a.show) and r["fails"]:
                print(r["id"], r["split"], r["text"])
                for f in r["fails"]:
                    print("    ", f["slot"], f["status"], "exp=", f["exp"], "got=", f["got"], "|", f["category"])
    out = {
        "experiment": "exp2_nlp_eval", "parser": "engine.nlp.parse_request (rule-ko-v1)", "llm": False,
        "now": NOW, "dataset": str(DATA.relative_to(ROOT)).replace("\\", "/"),
        "dataset_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
        "events_source": data.source_of("events"),
        "events_sha256": hashlib.sha256(data.path_of("events").read_bytes()).hexdigest(),
        "n_events": len(data.events()),
        "rules": {"home_tolerance_km": HOME_TOL_KM, "start_point_tolerance_km": START_TOL_KM,
                  "date_event_mode": "date = chosen event's start date; venue = chosen event's venue_code",
                  "date_not_stated": "hallucination if non-event output date != now.date(); n/a in event mode",
                  "venue_not_stated": "n/a (parser does not expose a venue claim)",
                  "hallucination": "slot key present in req.parsed.matched while expected null",
                  "correct_by_default": "value correct but key absent from matched (parser default coincided)",
                  "exact_core": "all 9 core slots correct (stated) and no core hallucination"},
        "composition": composition(items), "current": rep, "runtime_s": round(wall, 3),
        "event_date_probe": date_probe(rows, items),
        "rows_current": rows,
    }
    print("\nevent-date probe (stated-date event items):", json.dumps(out["event_date_probe"]["summary"]))
    print("core fail categories (all):")
    for c, n in rep["all"]["fail_categories_core"]:
        dv = dict(rep["dev"]["fail_categories_core"]).get(c, 0)
        print(f"  {n:3d} (dev {dv}, test {n - dv})  {c}")
    print("optional fail categories (all):", rep["all"]["fail_categories_optional"])
    if not a.no_patch:
        PATCHED = build_patched()
        rows_p = run(items, parse_patched)
        rep_p = report(rows_p)
        print_table("with recommended fixes (NON-DEPLOYED estimate, designed on dev only)", rep_p)
        out["patched_estimate"] = {"note": "nlp.py 미수정. 모듈 사본에 dev 실패만 보고 설계한 규칙을 덧붙인 추정치. "
                                           "held-out(test) 수치만 일반화 근거로 쓸 것.",
                                   "fixes": PATCH_NOTES, "report": rep_p, "rows": rows_p}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nsaved {OUT}  (runtime {wall:.2f}s for {len(items)} items x5 reps)")


# ------------------------------------------------------------------ 권고 수정의 시뮬레이션 (dev 실패 29건만 보고 작성)
# 원칙: dev 실패에 실제로 나온 단어·패턴과 그 '같은 부류' 규칙만 넣는다. test 에만 나오는 단어(예: 핸드볼경기장,
# 의정부, tomorrow, Home is, 토욜, 뛰지 않게)는 일부러 넣지 않았다 -> test 개선폭은 보수적 추정.
PATCH_NOTES = [
    "R1 장소 별칭: VENUE_WORDS += 송리단길→POI121, 올림픽홀·olympic park→POI127, 야구→POI109; 전처리 올팍→올림픽공원 (n006,n016,n023,n031,n043,n142)",
    "R2 상대 날짜: 모레, '다음 주 X요일'(+7일 주 단위), 낼→내일 을 절대 날짜로 전처리 (n031,n078,n098)",
    "R3 영어 날짜: 'Dec 15'·'this Friday' → 12/15·11/27 숫자형으로 전처리 (n043,n124)",
    "R4 인원: 'N인 1인당' 충돌 해소(뒤가 금액일 때만 N인을 1인 단가로 해석), 혼술·just me=1, 단독 '둘/셋/넷', 'N of us' (n051,n084,n098,n102,n114,n126)",
    "R5 금액: 만오천원 같은 '만X천' 한글 수사 (n098)",
    "R6 모드: 축제류에 '마켓' 추가, '경기도'의 '경기'를 경기(game)로 보지 않음, 뛰다 활용형(뛸·뛴·뜁) 인식, '미국에서 온 친구'·국적어 → foreign (n027,n094,n121,n142)",
    "R7 귀가지: 영어 'live in/staying in X', 사전에 동탄 추가 (n043,n088,n112)",
    "R8 취향: 칵테일·치맥→술, 먹자골목→맛집, 걷고→산책, '커피 한잔'은 술 아님, 시간대 '저녁'은 맛집 아님('저녁 먹/식사'만) (n016,n023,n068,n080,n090,n103,n121)",
    "R9 지역 부분문자열: 2글자 한글 지역어는 앞 글자가 한글이면 무시(노래'방이'랑→방이동 오탐) (n074)",
    "R10 러닝 출발점: 긴 이름 우선·띄어쓰기 무시(망원 한강→망원한강), 일반 '한강'은 감지된 지역의 한강공원, olympic park (n130,n133,n140,n145)",
]
_WD = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}
_EN_WD = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_EN_MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                       "dec"], 1)}
_KD = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
_SRC_PATCHES = [
    # (설명, 원문, 대체문, 개수)
    ("R6 경기도", "kind = next((k for k, ws in EVENT_KIND for w in ws if w in low), None)",
     "kind = next((k for k, ws in EVENT_KIND for w in ws if w in low.replace('경기도', '')), None)", 1),
    ("R6 뛰다 활용형", "if any(w in low for w in RUN_WORDS):",
     "if any(w in low for w in RUN_WORDS) or re.search('[" + "뛰" + "-" + chr(ord("뛰") + 27) + "]', t):", 1),
    ("R6 국적어", "elif any(w in low for w in FOREIGN_WORDS) or ascii_ratio > 0.8:",
     "elif any(w in low for w in FOREIGN_WORDS) or ascii_ratio > 0.8 or re.search("
     "r'(?:미국|일본|중국|영국|프랑스|독일|캐나다|호주|베트남|태국)(?:인|에서\\s*온)|에서\\s*온\\s*(?:친구|동료|손님)', t):", 1),
    ("R4 N인 1인당", r're.search(r"(\d+)\s*인(?!\s*당)(?!\s*\d)(?!\s*[일이삼사오육칠팔구십]+만)", t)',
     r're.search(r"(\d+)\s*인(?!\s*당)(?!\s*\d+(?:\.\d+)?\s*(?:만|천|원|,\d))(?!\s*[일이삼사오육칠팔구십]+만)", t)', 1),
    ("R4 혼술·just me", 'for pat, n in [(r"혼자|혼밥|나 혼자|alone|solo", 1),',
     'for pat, n in [(r"혼자|혼밥|혼술|나 혼자|alone|solo|just me", 1),', 1),
    ("R4 단독 수사·of us", '    if party is None:\n        m = re.search(r"\\b(\\d+)\\s*(?:people|persons|pax)\\b", low)',
     '    if party is None:\n        m = re.search(r"(?<![가-힣])(둘|셋|넷)(?![가-힣])", t)\n        if m:\n'
     '            party = KNUM[m.group(1)]\n'
     '    if party is None:\n        m = re.search(r"\\b(\\d+)\\s*(?:people|persons|pax|of us)\\b", low)', 1),
    ("R7 live in/staying in", r'r"\b(?:home|going back) (?:to|in)\s+(\w+)"',
     r'r"\b(?:home|going back|live|staying) (?:to|in)\s+(\w+)"', 2),
    ("R9 지역 부분문자열", "            for m in re.finditer(re.escape(w.lower()), low):",
     "            for m in re.finditer(('(?<![가-힣])' if len(w) <= 2 and re.match('[가-힣]', w) else '')"
     " + re.escape(w.lower()), low):", 1),
    ("R8 커피 한잔", "    for p, ws in PREF_WORDS.items():\n        if any(w in low for w in ws):",
     "    lowp = re.sub(r'커피\\s*한\\s*잔', '커피', low)\n    for p, ws in PREF_WORDS.items():\n"
     "        if any(w in lowp for w in ws):", 1),
    ("R10 출발점", "        sp = next((code for w, code in START_WORDS.items() if w in t), None)",
     "        tn = re.sub(r'\\s+', '', low)\n"
     "        sp = next((code for w, code in sorted(START_WORDS.items(), key=lambda kv: -len(kv[0]))"
     " if w.replace(' ', '') in tn), None)\n"
     "        if sp == 'POI110' and '잠실' not in tn:\n"
     "            sp = {'mapo': 'POI094', 'yeouido': 'POI105'}.get(area, sp)", 1),
]


def _ymd(d: date) -> tuple[int, int]:
    return d.month, d.day


def _prenormalize(text: str, now_iso: str) -> str:
    now = geo.parse_iso(now_iso).date()
    t = text
    t = re.sub(r"(?<![가-힣])낼(?![가-힣])", "내일", t)                         # R2
    t = t.replace("올팍", "올림픽공원")                                          # R1
    m2 = now + timedelta(days=2)
    t = re.sub(r"(?<![가-힣])모레", f"{m2.month}월 {m2.day}일", t)              # R2

    def next_week(m):
        d = now - timedelta(days=now.weekday()) + timedelta(days=7 + _WD[m.group(1)])
        return f"{d.month}월 {d.day}일"
    t = re.sub(r"다음\s*주\s*([월화수목금토일])요일", next_week, t)              # R2

    def en_month(m):
        return f"{_EN_MON[m.group(1).lower()[:3]]}/{int(m.group(2))}"
    t = re.sub(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b", en_month, t,
               flags=re.I)                                                     # R3

    def en_wd(m):
        i = _EN_WD[m.group(1).lower()]
        d = now + timedelta(days=(i - now.weekday()) % 7)
        return f"{d.month}/{d.day}"
    t = re.sub(r"\bthis\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", en_wd, t, flags=re.I)  # R3
    t = re.sub(r"(?<![\d일이삼사오육칠팔구십])만([일이삼사오육칠팔구])천", lambda m: f"1만{_KD[m.group(1)]}천", t)  # R5
    return t


def _module_copy(src: str, name: str):
    spec = importlib.util.spec_from_loader(f"engine._nlp_exp2_{name}", loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "engine"
    exec(compile(src, f"<nlp.py exp2 {name} copy>", "exec"), mod.__dict__)
    return mod


class _NoEvents:
    """data 대리 객체: events() 만 빈 목록. 행사 대체 선택 없이 파서가 문장에서 읽은 날짜만 보려는 진단용."""
    def __getattr__(self, k):
        return getattr(data, k)

    @staticmethod
    def events(area_id=None):
        return []


def build_date_probe():
    mod = _module_copy((APP / "engine" / "nlp.py").read_text(encoding="utf-8"), "probe")
    mod.data = _NoEvents()
    return mod.parse_request


def date_probe(rows, items):
    """event 항목 중 날짜를 말한 것: 최종 날짜 정답 vs 파서가 문장에서 직접 읽은 날짜 정답(행사 대체 없이)."""
    probe = build_date_probe()
    byid = {it["id"]: it for it in items}
    out = []
    for r in rows:
        it = byid[r["id"]]
        e = it["expect"]
        if e["mode"] != "event" or e["date"] is None:
            continue
        g = extract(probe(it["text"], dict(DEFAULTS)))
        out.append({"id": r["id"], "split": r["split"], "final_ok": r["slots"]["date"]["status"] == "correct",
                    "read_ok": g["date"] in anyof(e["date"]), "read": g["date"]})
    summ = {}
    for k in ("dev", "test", "all"):
        xs = [x for x in out if k == "all" or x["split"] == k]
        summ[k] = {"n": len(xs), "final_ok": sum(x["final_ok"] for x in xs), "read_ok": sum(x["read_ok"] for x in xs),
                   "final_ok_but_misread": sum(x["final_ok"] and not x["read_ok"] for x in xs),
                   "read_ok_but_final_wrong": sum(x["read_ok"] and not x["final_ok"] for x in xs)}
    return {"summary": summ, "rows": out}


def build_patched():
    src = (APP / "engine" / "nlp.py").read_text(encoding="utf-8")
    for name, old, new, cnt in _SRC_PATCHES:
        assert src.count(old) == cnt, f"patch anchor not found: {name} ({src.count(old)})"
        src = src.replace(old, new)
    mod = _module_copy(src, "patched")
    mod.VENUE_WORDS.update({"송리단길": "POI121", "올림픽홀": "POI127", "olympic park": "POI127", "야구": "POI109"})
    for k, ws in mod.EVENT_KIND:
        if k == "festival":
            ws.append("마켓")
    mod.PREF_WORDS["술"] += ["칵테일", "치맥"]
    mod.PREF_WORDS["맛집"] = [w for w in mod.PREF_WORDS["맛집"] if w != "저녁"] + ["저녁 먹", "저녁먹", "먹자골목"]
    mod.PREF_WORDS["산책"] += ["걷고"]
    mod.GAZ["동탄"] = EXTRA_HOME["동탄"]
    mod.START_WORDS.update({"olympic park": "POI127", "han river": "POI110"})

    def parse(text, defaults):
        return mod.parse_request(_prenormalize(text, defaults["now"]), defaults)
    return parse


if __name__ == "__main__":
    main()
