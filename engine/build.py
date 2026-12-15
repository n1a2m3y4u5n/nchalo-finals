"""모델 학습·점수 파일 생성 CLI.

app/ 에서: python -m engine.build
  - data/models/alley_model.joblib, data/models/alley_model_metrics.json (학습 데이터 출처를 기록)
  - data/scores/alley_scores.json (실제 alleys.json 이 있을 때)
"""
from __future__ import annotations

import json
import sys

from . import alley_score, data


def main() -> int:
    feats = data.load("alley_features_all")
    m = alley_score.train(feats, save=True)
    print(json.dumps({k: m[k] for k in ("trained_on", "n_samples", "cv_r2_mean", "cv_mae_mean",
                                        "baseline_mae_mean_predictor", "ridge_cv_r2_mean")}, ensure_ascii=False))
    if data.source_of("alleys") == "data":
        print(json.dumps(alley_score.write_scores(), ensure_ascii=False))
    else:
        print("alleys.json 이 fixture 라 alley_scores.json 은 쓰지 않음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
