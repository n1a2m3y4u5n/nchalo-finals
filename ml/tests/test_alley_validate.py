import math

import numpy as np

from ml import alley_validate as av


def test_featurize_matches_35_features_and_handles_missing():
    row = {"stores": 100, "area_m2": 10000, "night_stores": 20, "type": "골목상권",
           "category_sales": {"한식음식점": 60, "호프-간이주점": 30, "커피-음료": 10}, "sales_total": 200}
    f = av.featurize(row)
    assert len(f) == len(av.NAMES) == 35
    assert f[av.NAMES.index("bar_share")] == 0.3 and f[av.NAMES.index("type:골목상권")] == 1.0
    assert math.isnan(f[av.NAMES.index("residential_ratio")])
    assert len(av.featurize({})) == 35


def test_target_falls_back_to_sales_ratio():
    assert av.target({"sales_21_24": 10, "sales_total": 100}) == 0.1
    assert math.isnan(av.target({"night_sales_share_prev_year": None}, "night_sales_share_prev_year"))


def test_top_overlap():
    r = av.top_overlap(["a", "b", "c", "d"], np.array([4, 3, 2, 1.0]), np.array([1, 3, 2, 4.0]), k=2)
    assert r["overlap"] == 1 and r["a_only"] == ["a"] and r["b_only"] == ["d"]
