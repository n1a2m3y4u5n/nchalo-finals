import numpy as np

from ml import recompute_10_6 as rc


def test_masks_exclude_holidays_and_pick_tue_fri():
    m = rc.mask(months=(1,))
    jan = [d for d, ok in zip(rc.DAYS, m) if ok]
    assert all(d.weekday() in (1, 2, 3, 4) and d.month == 1 for d in jan)
    assert all(d.isoformat() not in rc.HOLIDAYS_2025 for d in jan)
    assert len(rc.DAYS) == 365


def test_row_ratio():
    x = np.array([10.0, 10.0, 1.0, 1.0])
    a = np.array([True, True, False, False])
    r = rc.row("t", x, a, ~a)
    assert r["배수"] == 10.0 and r["n_a"] == 2
