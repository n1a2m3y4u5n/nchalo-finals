"""N차로 ML·최적화 엔진 (SPEC §4). 순수 파이썬 dict/list 입출력.

모듈: data, alley_score, congestion, pricing, grouping, router(+dispersion), simulate, running, plogging, nlp, registry.
무거운 의존성(scikit-learn, scipy)은 해당 함수 안에서 불러온다.
"""
__version__ = "0.3.0"
__all__ = ["data", "alley_score", "congestion", "pricing", "grouping", "router", "dispersion", "simulate",
           "running", "plogging", "nlp", "registry"]
