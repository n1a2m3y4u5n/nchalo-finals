"""실시간 지하철 승차 평소 값 표(#374)."""
from ml.train_realtime_usual import MIN_N, mid, table


def _row(t, s30, s10=(10, 20)):
    return {"ppltn_time": t, "sub_30_on": list(s30), "sub_10_on": list(s10)}


def test_mid_and_missing():
    assert mid([100.0, 150.0]) == 125.0
    assert mid(None) is None and mid([None, 5]) is None


def test_table_median_by_daytype_hour_and_dedup():
    # 2026-12-14(월)~12-18(금) 21:05 평일 5번 + 같은 시각 중복 1번, 2026-12-19(토) 21:05 1번(표본 부족)
    rows = [_row(f"2026-12-{d} 21:05", (v, v + 50)) for d, v in zip((14, 15, 16, 17, 18), (100, 200, 300, 400, 500))]
    rows.append(_row("2026-12-14 21:05", (9000, 9050)))   # 같은 ppltn_time 은 한 번만
    rows.append(_row("2026-12-19 21:05", (100, 150)))
    t = table(rows)
    assert t["wd"]["21"]["s30"] == 325 and t["wd"]["21"]["n"] == 5 >= MIN_N
    assert "21" not in t["we"]
