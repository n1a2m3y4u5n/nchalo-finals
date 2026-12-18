"""시스템에 들어간 모델 목록 (GET /api/models)."""
from __future__ import annotations

import json

from . import data


ALLEY_MODEL_NOTE = ("구조 특징(상권 구성·유동·업종)만으로 밤 매출 비중의 54%를 설명(교차검증 R² cv_r2_mean). "
                    "작년 값을 쓰는 단순 기준선(persistence_r2_prev_year_reference, 0.74)보다 예측력은 낮다. "
                    "작년 값은 누수라 일부러 뺐고, 예측기가 아니라 골목 잠재력 비교용이다.")


def _alley_metrics() -> dict | None:
    p = data.models_dir() / "alley_model_metrics.json"
    if p.is_file():
        try:
            with p.open(encoding="utf-8") as f:
                m = json.load(f)
            out = {k: m.get(k) for k in ("trained_on", "n_samples", "cv_folds", "cv_r2_mean", "cv_r2_std",
                                          "cv_mae_mean", "baseline_mae_mean_predictor", "ridge_cv_r2_mean",
                                          "trained_at", "top_features")}
            out["persistence_r2_prev_year_reference"] = m.get("persistence_r2_prev_year_reference")
            out["interpretation"] = ALLEY_MODEL_NOTE
            return out
        except (OSError, ValueError):
            return None
    return None


def models() -> list[dict]:
    """[{"id","name","purpose","type","status":"implemented|heuristic|planned","inputs":[dataset ids], ...}]"""
    return [
        {"id": "alley-gbm-v2", "name": "골목 야간 잠재력 모델", "module": "engine.alley_score",
         "purpose": ("구조 특징으로 밤 매출 비중을 추정해 '구조상 밤에 맞는데 덜 쓰이는' 골목을 찾고(잠재력 비교용, 예측기 아님), "
                     "이미 뜬 상권은 앵커로 분류. " + ALLEY_MODEL_NOTE),
         "type": "지도학습 회귀(HistGradientBoosting, 5겹 CV) + 가중 점수", "status": "implemented",
         "inputs": ["OA-15572", "OA-15568", "OA-15577", "OA-15560", "OA-15584", "OA-15569", "OA-15969", "OA-21285"],
         "metrics": _alley_metrics()},
        {"id": "congestion-profile-v1", "name": "앵커 혼잡 예측", "module": "engine.congestion",
         "purpose": "시간대 프로파일 × 평일/주말 × 행사 효과(입장 램프·퇴장 급증 90분 감쇠) → 4단계",
         "type": "규칙 기반 시계열 + 포화 함수", "status": "heuristic",
         "inputs": ["OA-21285", "OA-12252", "OA-12921", "OA-15568"]},
        {"id": "taxi-fare-seoul", "name": "서울 택시 요금", "module": "engine.pricing",
         "purpose": "중형 기본 4,800원·131m당 100원·저속 30초당 100원·심야할증 20/40%",
         "type": "요금 규칙", "status": "implemented", "inputs": []},
        {"id": "dynamic-discount-v1", "name": "분산 보상 동적 할인", "module": "engine.pricing",
         "purpose": "한산한 시간대·잠재력 높은 골목일수록 가게 할인 확대(0~30%)", "type": "휴리스틱",
         "status": "heuristic", "inputs": ["OA-21285", "OA-15572"]},
        {"id": "ride-grouping-v1", "name": "귀가 동승 그룹", "module": "engine.grouping",
         "purpose": "방위각 부채꼴 + 경로상 탐욕 군집, 중형 동성(≤4)·혼성은 대형(≤6), 우회율 ≤1.35, 단독보다 싼 분담",
         "type": "제약 기반 군집", "status": "implemented", "inputs": ["OA-22300", "OA-22657"]},
        {"id": "package-router-v1", "name": "패키지 동선 생성", "module": "engine.router",
         "purpose": "앵커+확산 골목 1~2곳, 시간창 오리엔티어링(탐욕 삽입 + 2-opt·교체 지역 탐색)",
         "type": "조합 최적화 휴리스틱", "status": "implemented",
         "inputs": ["OA-21285", "OA-15572", "OA-16094", "OA-21235", "OA-13252", "OA-15492"]},
        {"id": "group-first-dispersion-v1", "name": "귀가 그룹 우선 역산 분산", "module": "engine.router / engine.dispersion",
         "purpose": "그룹 먼저 → 그룹별 마지막 골목·종료 시각(10~20분 엇갈림) → 구성원별 순서·출발 지연(15분 정원)",
         "type": "탐욕 최소비용 배정", "status": "implemented", "inputs": ["OA-22300", "OA-21285"]},
        {"id": "crowd-sim-v1", "name": "행사 후 분산 시뮬레이터", "module": "engine.simulate",
         "purpose": "이용자 N명: 기존(바로 역) vs N차로(패키지·동승) 피크·지니·동승률·절감액",
         "type": "에이전트 기반 시뮬레이션(시드 고정)", "status": "implemented",
         "inputs": ["OA-12921", "OA-22300", "OA-15572"]},
        {"id": "run-course-v1", "name": "안전 야간 러닝 코스", "module": "engine.running",
         "purpose": "가로등·점포 불빛·안심귀갓길·공원 둘레 점 그래프에서 밝고 덜 붐비는 루프, 반납 가게 연결",
         "type": "그래프 최단경로(근사, 도로망 없음)", "status": "heuristic",
         "inputs": ["OA-22205", "OA-21695", "OA-21696", "OA-15069", "OA-20884", "OA-22586", "OA-11994"]},
        {"id": "plogging-verify-v0", "name": "플로깅 봉투 사진 인증", "module": "engine.plogging",
         "purpose": "크기·채움 비율·지각 해시 중복·QR 1회용·시각·코스 거리 검사", "type": "이미지 휴리스틱(heuristic-v0)",
         "status": "heuristic", "inputs": []},
        {"id": "trash-hotspot-v1", "name": "야간 쓰레기 위험 지도", "module": "engine.plogging",
         "purpose": "100m 격자: 야간 활동(유동·점포·주점) × 휴지통 거리", "type": "휴리스틱 지수", "status": "heuristic",
         "inputs": ["OA-15069", "OA-15568", "OA-16094"]},
        {"id": "nlp-rule-ko-v1", "name": "자연어 요청 파서", "module": "engine.nlp",
         "purpose": "인원·예산·시간·지역·모드·귀가 동네·취향 추출(ANTHROPIC_API_KEY 있으면 LLM 보강)",
         "type": "규칙 기반(+선택적 LLM)", "status": "implemented", "inputs": []},
        # ---- ml/ (담당: 백진원) 진입점. 서버·엔진은 함수 이름으로만 부르고 내부는 읽지 않는다(contracts/).
        # wired: 지금 요청 경로에서 실제로 부르는지, wired_at: 부르는 곳. 없거나 실패하면 각 호출부가 기능을 끈다.
        {"id": "ml-predict", "name": "역 앞 대기 인원 예측", "module": "ml.predict",
         "purpose": ("행사 종료 후 역 앞 대기 인원 5분 간격(1분 유체 대기열 + 실측 개찰 분포). 대기 인원 실측이 없어 "
                     "오차는 모르고, p10·p90 은 도착 ±30% 민감도다"),
         "type": "유체 대기열 + 감마 개찰 분포(baseline-0.3)", "status": "heuristic",
         "inputs": ["OA-12921", "OA-21285"], "wired": True,
         "wired_at": "server/booking.py station_forecast (주최사 역 예측, 실패하면 퇴장 계획 대기열로 대신)"},
        {"id": "ml-prefer", "name": "학습형 취향 순위", "module": "ml.prefer",
         "purpose": ("엔진이 만든 후보 안에서 순서만 바꾼다(앞 두 자리 평균 점수, 세 번째 자리 탐색). "
                     "선택·후기 실측이 0건이라 추천 정확도 향상은 주장하지 않는다"),
         "type": "베이지안 로지스틱(정규 근사 갱신)", "status": "implemented", "inputs": [], "wired": True,
         "wired_at": "server/main.py /api/plan, server/ai.py /api/concierge (server/preference.rank_packages)"},
        {"id": "ml-exit-total", "name": "행사 귀가 총량 예측", "module": "ml.exit_total",
         "purpose": ("행사장 역 21~23시 초과 승차 총량과 80·90% conformal 구간(학습한 4곳만). 콘솔은 달력만 쓰는 전날 값이다: "
                     "2025 검증 MAE 3,241명·오차율 중앙값 57%(장소별 중앙값 기준선 3,873명), 80% 구간 포함률 0.814지만 "
                     "폭이 상한÷하한 19배라 넓다. 당일 값(MAE 1,496명)은 다음 날 나오는 하차 값을 쓴 사후 상한이라 쓰지 않는다"),
         "type": "계층 축소 로그 평균 + split conformal(exit-total-0.1)", "status": "implemented",
         "inputs": ["OA-12921"], "wired": True,
         "wired_at": "server/booking.py exit_forecast (주최사 콘솔 귀가 예상, 학습하지 않은 장소는 숨김)"},
        {"id": "ml-ride-match", "name": "동승 성사 확률", "module": "ml.ride_match",
         "purpose": "귀가지·성별·일행·구매자 수·종료 창으로 같은 밤 동승 조가 생길 확률(모의 구매자 라벨, 실측 아님)",
         "type": "로지스틱 회귀 + isotonic 보정", "status": "implemented", "inputs": ["OA-22300"], "wired": True,
         "wired_at": "engine/router.py ride_probability (ride_home.p_match·p_low)"},
        {"id": "ml-correct", "name": "서울시 인구 예측 보정", "module": "ml.correct",
         "purpose": ("자체 수집 짝(서울시 예측 ↔ 이후 관측)의 로그 편향을 계층 축소해 보정. 검증 기간에 서울시 예측보다 "
                     "나아지지 않아 모델 파일 use=false 이고, 어느 요청 경로에서도 부르지 않는다(학습됨·미연결)"),
         "type": "계층 축소 로그 편향 보정", "status": "implemented", "inputs": ["OA-21285"], "wired": False,
         "wired_at": None},
        {"id": "plogging-cnn", "name": "봉투 채움 이미지 분류기", "purpose": "수거 사진으로 학습한 CNN으로 v0 대체",
         "type": "이미지 분류", "status": "planned", "inputs": []},
        {"id": "realtime-reorder", "name": "실시간 혼잡 기반 순서 재조정", "module": None,
         "purpose": ("계획(코드 없음): OA-21285 실시간 혼잡 값이 예측과 다르면 순서를 바꾸는 경로는 없다. 있는 것은 "
                     "engine.replan 과 AI 여행 중 도구(replan_remaining·compare_modes)로, 지금 위치·시각에서 남은 일정을 "
                     "막차 안에 다시 짜거나 이동 수단을 비교한다. 이 둘은 실시간 혼잡 값을 쓰지 않는다"),
         "type": "온라인 재최적화", "status": "planned", "inputs": ["OA-21285"], "wired": False, "wired_at": None},
        {"id": "station-demand-gbm", "name": "행사일 역 승차 예측(GBM)", "module": None,
         "purpose": ("계획(코드 없음): OA-12921 일별 승하차로 행사일 피크를 학습해 ml-predict 의 도착 총량을 바꾼다. "
                     "지금 역 예측은 ml-predict(유체 대기열 + 감마 분포)다"),
         "type": "LightGBM 회귀", "status": "planned", "inputs": ["OA-12921", "OA-15486"], "wired": False,
         "wired_at": None},
    ]
