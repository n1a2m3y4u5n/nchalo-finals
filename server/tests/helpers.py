from __future__ import annotations

import json
import logging
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", message=".*httpx.*", category=DeprecationWarning)
warnings.filterwarnings("ignore", message=".*httpx2.*")

from fastapi.testclient import TestClient  # noqa: E402

from server.engine_bridge import EngineBridge  # noqa: E402
from server.guards import RateLimitConfig  # noqa: E402
from server.main import create_app  # noqa: E402
from server.realtime import RealtimeService  # noqa: E402
from server.tests import fake_engine  # noqa: E402

logging.getLogger("nchalo.server").setLevel(logging.CRITICAL)  # 테스트 출력에서 의도된 오류 로그 숨김

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_CITYDATA = FIXTURES / "sample_citydata.json"


def load_sample() -> dict:
    with SAMPLE_CITYDATA.open(encoding="utf-8") as f:
        return json.load(f)


class Env:
    """임시 data/·web/ 디렉터리와 가짜 엔진으로 앱을 만든다."""

    def __init__(self, drop: tuple[str, ...] = (), rate: RateLimitConfig | None = None,
                 realtime: RealtimeService | None = None, alley_scores=None, with_web: bool = True,
                 home_cache: bool | None = None):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.data_dir = root / "data"
        self.data_dir.mkdir()
        if alley_scores is not None:
            (self.data_dir / "scores").mkdir()
            (self.data_dir / "scores" / "alley_scores.json").write_text(
                json.dumps(alley_scores, ensure_ascii=False), encoding="utf-8")
        self.web_dir = root / "web"
        if with_web:
            self.web_dir.mkdir()
            (self.web_dir / "index.html").write_text("<!doctype html><title>N차로</title><h1>N차로</h1>", encoding="utf-8")
            (self.web_dir / "app.js").write_text("console.log('n');\n" * 200, encoding="utf-8")
            (self.web_dir / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
        fake_engine.CALLS.clear()
        self.engine = EngineBridge(modules=fake_engine.make_modules(drop))
        self.realtime = realtime or RealtimeService()
        self.app = create_app(engine=self.engine, data_dir=self.data_dir, fixtures_dir=root / "nofixtures",
                              web_dir=self.web_dir, realtime=self.realtime, warm=False,
                              rate_limit=rate or RateLimitConfig(capacity=10_000, refill_per_sec=1000),
                              home_cache=home_cache)
        self.client = TestClient(self.app, raise_server_exceptions=False)

    def close(self):
        self.client.close()
        self.tmp.cleanup()
