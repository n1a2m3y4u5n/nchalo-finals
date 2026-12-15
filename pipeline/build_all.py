"""Rebuild every app/data file in dependency order, then validate.

  python -P app/pipeline/download.py     # once (idempotent; skips files already in raw/)
  python -P app/pipeline/build_all.py
"""
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

STEPS = ["build_places", "build_noise", "build_alleys", "build_pois", "build_transit", "build_safety",
         "build_profiles", "build_events", "build_od", "build_sources", "validate"]

if __name__ == "__main__":
    only = set(sys.argv[1:])
    for s in STEPS:
        if only and s not in only:
            continue
        print(f"\n===== {s} =====", flush=True)
        try:
            runpy.run_path(str(HERE / f"{s}.py"), run_name="__main__")
        except SystemExit as e:
            if e.code not in (0, None):
                raise
