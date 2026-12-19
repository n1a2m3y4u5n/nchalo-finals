"""본선 재실행(2026-12-18): 예선 E1 의 '석촌호수 빛축제 3만 명, 역 15분 피크 −23.4% 에 드는 예산(MEC 1,729만 대 휴리스틱 6,791만)'을
origin/main 엔진 externality.budget_comparison(area="jamsil", event_id="ev-005") 로 다시 계산한다. 환경변수 NCHALO_MAIN."""
import json, os, sys
from pathlib import Path
APP = Path(os.environ["NCHALO_MAIN"]); sys.path.insert(0, str(APP)); os.chdir(APP)
from engine import externality
bc = externality.budget_comparison(event_id="ev-005")
OUT = Path(__file__).resolve().parent / "out"
(OUT / "rerun_pigou_ev005.json").write_text(json.dumps(bc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
