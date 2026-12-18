"""배포 뒤 옛 화면이 남지 않게 css·js 를 빌드별 경로로 내린다(#401)."""
import re

from fastapi.testclient import TestClient

from server.main import app


def test_index_points_assets_to_build_path():
    c = TestClient(app)
    r = c.get("/")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-cache"
    m = re.search(r'src="/b/([0-9a-f]{10})/js/main\.js"', r.text)
    assert m, "main.js 가 빌드 경로로 바뀌어야 한다"
    assert 'href="css/' not in r.text and 'src="js/' not in r.text
    build = m.group(1)
    js = c.get(f"/b/{build}/js/main.js")
    assert js.status_code == 200
    assert "immutable" in js.headers["cache-control"]
    # 옛 빌드 id 로 와도 지금 파일을 준다
    assert c.get("/b/0000000000/css/onboard.css").status_code == 200
    # 웹 폴더 밖은 막는다
    assert c.get("/b/x/../server/main.py").status_code == 404
