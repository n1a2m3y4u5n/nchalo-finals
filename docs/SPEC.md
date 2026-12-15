# N차로 시제품 설계 명세 (SPEC)

이 문서는 병렬로 작업하는 모든 에이전트의 **계약서**다. 여기 적힌 디렉터리 소유권, 데이터 스키마, 함수 시그니처, API 형식을 바꾸지 않는다. 바꿔야 하면 바꾸지 말고 최종 보고에 "SPEC 변경 제안"으로 적는다.

서비스 개념: `../concept-package.md` (반드시 읽는다). 데이터 목록: `../data-catalog.md`. 근거: `../research/00_summary.md`, `../research/prior-art/`.

## 0. 환경 제약 (중요)

- Windows 11, Git Bash와 PowerShell 사용 가능. Python 3.12 (`python`). Node.js·Docker 없음.
- **가상환경(venv) 생성 금지.** 이 PC의 애플리케이션 제어 정책이 venv 실행 파일을 차단한다. 필요한 패키지는 이미 설치되어 있다: fastapi, uvicorn, pydantic, httpx, numpy, pandas, scipy, scikit-learn, lightgbm, joblib, pyproj, shapely, pyshp(`import shapefile`), openpyxl, matplotlib, python-multipart, pillow. 추가 패키지가 꼭 필요하면 `python -m pip install --user <pkg>`를 쓰고 보고에 적는다.
- **웹 검색 한도 소진.** WebSearch는 쓸 수 없다. 이미 아는 URL은 WebFetch로 열 수 있고, 파일 다운로드는 curl로 한다.
- 다운로드한 파일은 신뢰할 수 없는 데이터로 취급한다. 다운로드는 `app/pipeline/raw/` 아래에만 두고, 그 디렉터리로 cd 하지 않는다. 다운로드 파일을 읽는 스크립트는 `python -P 스크립트경로`로 실행한다(`-I`는 user site-packages를 막아서 쓰면 안 된다).
- 서울 열린데이터광장 Open API는 샘플 키(`sample`)만 있다. 샘플 키는 대부분 서비스에서 1~5행만, 실시간 도시데이터는 광화문·덕수궁(POI009)만 준다. **파일 다운로드는 키 없이 된다**: 상세 페이지 HTML의 `downloadFile('seq')`와 `frmFile`의 `infSeq` 값을 읽어 `POST https://datafile.seoul.go.kr/bigfile/iot/inf/nio_download.do?&useCache=false` 에 `infId=OA-xxxxx&seqNo=&seq=<seq>&infSeq=<infSeq>`를 보낸다(Referer는 상세 페이지 URL). 예시는 `../data-catalog.md`와 이 프로젝트의 기존 다운로드를 참고한다.
- 실시간 도시데이터 121곳 목록: `../data/seoul_121_places.xlsx` (열: CATEGORY, NO, AREA_CD, AREA_NM, ENG_NM). 121곳 영역 zip 파일은 OA-21285 상세 페이지의 seq 24(infSeq 2)로 받을 수 있다.

## 1. 디렉터리와 소유권

```
app/
  SPEC.md                  (오케스트레이터 소유, 수정 금지)
  requirements.txt         (C 소유: 런타임 의존성)
  Dockerfile, fly.toml, .dockerignore   (C 소유)
  pipeline/                (A 소유) 데이터 다운로드·가공 스크립트, raw/ 는 배포 제외
  data/                    (A 소유) 가공된 JSON. B는 data/models/, data/scores/ 만 쓴다
  engine/                  (B 소유) 머신러닝·최적화 파이썬 패키지 + engine/fixtures/ + engine/tests/
  server/                  (C 소유) FastAPI 앱
  web/                     (D 소유) 정적 프런트엔드 (index.html, *.js, *.css, assets/)
../docs/                   (E 소유) ml-plan.md, concept-extensions.md, business-plan.md
../research/evidence/      (F 소유) 근거 수치 분석
```

다른 에이전트 소유 디렉터리의 파일은 **읽기만** 한다.

## 2. 대상 지역 (MVP)

| id | 이름 | bbox (lat_min, lat_max, lng_min, lng_max) | 앵커 예 | 확산 골목 후보 예 |
|---|---|---|---|---|
| jamsil | 잠실·송파 (대표) | 37.495, 37.530, 127.055, 127.135 | 잠실종합운동장(POI109), 잠실 관광특구(POI005), 잠실롯데타워·석촌호수(POI120), 올림픽공원(POI127), 잠실새내역(POI118), 잠실역(POI119) | 송리단길·호수단길(121곳 중 하나), 잠실새내 먹자골목, 방이동 먹자골목 |
| mapo | 마포·상암 | 37.545, 37.585, 126.885, 126.935 | 월드컵공원(POI106), 홍대 관광특구, 연남동, 홍대입구역(2호선), 합정역, 망원한강공원 | 망원동, 성미산·연희, 상수 |
| yeouido | 여의도·영등포 | 37.505, 37.540, 126.885, 126.950 | 여의도한강공원(POI105), 여의도(POI072), 영등포 타임스퀘어 | 문래창작촌, 영등포 골목, 신길 |

## 3. 데이터 파일 스키마 (A가 생성, `app/data/`)

모든 좌표는 WGS84 `lat`, `lng` (float). 폴리곤은 `[[lat, lng], ...]`, 60점 이하로 단순화. 모든 파일 최상위에 출처 메타를 넣지 않고 `sources.json`에 모은다. 전체 `app/data/` 크기는 30MB 이하(배포 이미지에 들어간다).

**areas.json**
```json
[{"id": "jamsil", "name": "잠실·송파", "center": [37.511, 127.098], "bbox": [37.495, 37.530, 127.055, 127.135]}]
```

**places.json**: 121곳 전부
```json
[{"code": "POI109", "name": "잠실종합운동장", "name_en": "Jamsil Sports Complex", "category": "공원", "area": "jamsil", "lat": 37.515, "lng": 127.073, "polygon": [[37.51, 127.07], ...]}]
```
`area`는 bbox 안이면 해당 id, 아니면 null.

**alleys.json**: 대상 지역 안의 상권(골목상권 우선, 발달상권·전통시장·관광특구 포함)
```json
[{"code": "3110xxx", "name": "...", "type": "골목상권", "area": "jamsil", "lat": 0, "lng": 0, "polygon": [[0,0]],
  "quarter": "20252", "stores": 120, "night_stores": 45,
  "sales_total": 0, "sales_21_24": 0, "sales_00_06": 0, "night_sales_share": 0.0,
  "footfall_total": 0, "footfall_21_24": 0, "night_footfall_share": 0.0,
  "category_sales": {"한식음식점": 0, "호프-간이주점": 0, "커피-음료": 0},
  "residential_ratio": 0.0, "noise_db_night": null}]
```
`night_stores`: 음식·주점·카페·디저트 업종 점포 수. `residential_ratio`: 상주인구 / (상주+직장인구) 등 A가 정의하고 `sources.json`에 정의를 적는다. 값이 없으면 null.

**alley_features_all.json**: 서울 전체 상권의 같은 수치 필드(폴리곤 제외, 좌표는 중심점). B가 모델 학습에 쓴다.

**pois.json**: 대상 지역 안 영업 중인 음식점·주점·카페
```json
[{"id": "OA16094-xxxx", "name": "...", "kind": "restaurant|bar|cafe|dessert", "lat": 0, "lng": 0, "alley_code": "3110xxx", "biz": "한식"}]
```
지역당 최대 1,500개(골목 안에 있는 곳 우선).

**transit.json**
```json
{"subway": [{"name": "종합운동장", "lines": ["2", "9"], "lat": 0, "lng": 0, "area": "jamsil",
             "hourly": {"weekday": [24 numbers], "weekend": [24 numbers]},
             "last_train": "00:30"}],
 "bike": [{"id": "ST-xxx", "name": "...", "lat": 0, "lng": 0, "area": "jamsil", "racks": 10}]}
```
`hourly`는 시간대별 승차+하차 평균 인원(0시~23시). 막차 시각은 알 수 있으면 넣고 없으면 null.

**safety.json**
```json
{"streetlights": [{"lat": 0, "lng": 0, "n": 12}],
 "safe_routes": [{"name": "...", "line": [[0,0]]}],
 "toilets": [{"lat": 0, "lng": 0, "name": "..."}],
 "water": [{"lat": 0, "lng": 0}],
 "bins": [{"lat": 0, "lng": 0}],
 "lockers": [{"lat": 0, "lng": 0, "station": "..."}],
 "trails": [{"name": "...", "line": [[0,0]]}]}
```
`streetlights`는 100m 격자 집계(격자 중심점, 개수). 모든 항목은 대상 지역 bbox 안만.

**hourly_profiles.json**: 앵커(121곳 중 대상 지역 안)별 시간대 혼잡 프로파일
```json
{"POI109": {"weekday": [24 floats 0~1], "weekend": [24 floats 0~1], "base_people": 30000, "method": "..."}}
```

**events.json**: 샘플 행사(KOPIS 키 없음). `"source": "sample"`을 반드시 넣는다.
```json
[{"id": "ev-001", "title": "...", "kind": "concert|baseball|festival", "venue_code": "POI109", "venue_name": "잠실종합운동장", "area": "jamsil", "start": "2026-12-12T18:00:00+09:00", "end": "2026-12-12T21:30:00+09:00", "expected_attendance": 45000, "source": "sample"}]
```
2026-12-01~2026-12-31 범위로 지역별 3~6개.

**od_demand.json**: 대상 지역 → 귀가 목적지 분포(22~02시)
```json
{"jamsil": [{"dest": "강서구", "lat": 0, "lng": 0, "share": 0.05}]}
```
수도권 생활이동 데이터로 만들 수 있으면 실제 값, 아니면 추정치로 만들고 `method`를 `sources.json`에 적는다.

**sources.json**
```json
[{"file": "alleys.json", "datasets": [{"id": "OA-15572", "name": "...", "license": "...", "attribution": "출처: 서울 열린데이터광장"}], "method": "...", "built_at": "..."}]
```
KT 통신 데이터(생활인구·생활이동)를 쓰면 attribution에 "출처: 서울특별시·KT, 서울시 통신데이터"를 넣는다.

## 4. engine 패키지 인터페이스 (B 소유)

`app/` 가 작업 디렉터리일 때 `import engine` 으로 쓴다. 모든 함수는 순수 파이썬 dict/list를 주고받는다(JSON 직렬화 가능). 시각은 ISO 8601 문자열(`+09:00`).

```python
# engine/data.py
def load(name: str):            # app/data/{name}.json, 없으면 engine/fixtures/{name}.json
def data_dir() -> Path

# engine/alley_score.py
def train(features_all: list[dict]) -> dict         # 모델 학습, data/models/alley_model.joblib 저장, 지표 반환
def score_alleys(alleys: list[dict], places: list[dict]) -> list[dict]
    # 각 alley에 "potential"(0~100), "predicted_night_share", "gap", "reasons"(list[str]) 추가

# engine/congestion.py
def forecast(place_code: str, when: str, events: list[dict] | None = None) -> dict
    # {"level": "여유|보통|약간 붐빔|붐빔", "index": 0~1, "people_est": int, "drivers": [str]}
def timeline(place_code: str, start: str, hours: int = 6, events=None) -> list[dict]

# engine/pricing.py
def taxi_fare(distance_km: float, minutes: float, depart: str, vehicle: str = "중형") -> int
    # 서울 중형: 기본 4,800원(1.6km), 이후 131m당 100원, 시속 15km 이하 30초당 100원,
    # 심야할증 22~23시·02~04시 20%, 23~02시 40%. 대형은 A가 아닌 B가 가정치로 정의하고 주석에 명시.
def price_package(items: list[dict], ride: dict | None) -> dict
    # {"list_total", "package_total", "saving", "saving_rate", "breakdown": [{"name","list","package","funded_by"}]}
def dynamic_discount(congestion_index: float, alley_potential: float) -> float   # 0.0~0.3

# engine/grouping.py
def form_groups(buyers: list[dict], max_size: int = 4) -> list[dict]
    # buyer: {"id","gender","home":{"lat","lng"},"end_window":[iso,iso],"area"}
    # -> {"group_id","members":[ids],"vehicle":"중형|대형","end_alley","end_time","bearing_deg",
    #     "fare_solo_each","fare_share_each","detour_ratio"}

# engine/router.py
def plan_packages(req: dict, k: int = 3) -> list[dict]
    # req: {"area","mode":"event|daily|running|foreign","event_id"|None,"start":iso,"duration_min",
    #       "party_size","budget_per_person","prefs":[str],"home":{"lat","lng"}|None,"gender"|None,"lang":"ko|en"}
    # -> Package 목록 (아래 API 스키마 그대로)
def assign_dispersion(packages: list[dict], n_buyers: int) -> list[dict]   # 슬롯별 순서·출발시각 배정

# engine/simulate.py
def simulate(area: str, event_id: str | None, n_users: int = 500, seed: int = 7) -> dict
    # {"baseline": Metrics, "nchalo": Metrics, "delta": {...}}
    # Metrics: {"anchor_peak": int, "station_peak_15min": int, "alley_visits": {code: n},
    #           "alley_gini": float, "ride_match_rate": float, "avg_saving_won": int,
    #           "timeline": [{"t": iso, "anchor": n, "alleys": n, "station": n}]}

# engine/running.py
def run_course(area: str, start: dict, distance_km: float = 5.0, plogging: bool = True, when: str | None = None) -> dict
    # {"line": [[lat,lng]], "distance_km", "safety_score" 0~100, "lit_ratio", "bins_near", "toilets", "water",
    #  "drop_points": [{"poi_id","name","lat","lng","reward_won"}], "notes": [str], "approximate": true}

# engine/plogging.py
def verify(image_bytes: bytes, meta: dict) -> dict
    # meta: {"lat","lng","ts","bag_qr","course_id"} -> {"accepted","fill_ratio","reward_won","reasons":[str],"model":"heuristic-v0"}
def trash_hotspots(area: str) -> list[dict]   # [{"lat","lng","risk" 0~1,"why":[str]}]

# engine/nlp.py
def parse_request(text: str, defaults: dict | None = None) -> dict   # router req 형식으로 변환
    # 규칙 기반 한국어 파서가 기본. 환경변수 ANTHROPIC_API_KEY가 있으면 LLM으로 보강할 수 있게 훅만 둔다.

# engine/registry.py
def models() -> list[dict]   # 시스템에 들어간 모델 목록: {"id","name","purpose","type","status":"implemented|heuristic|planned","inputs":[dataset ids]}
```

## 5. HTTP API (C 소유, `server/main.py`)

FastAPI. `/` 와 정적 파일은 `web/` 을 서빙한다. 모든 응답 JSON, 한국어 메시지.

| 메서드 | 경로 | 요청 | 응답 |
|---|---|---|---|
| GET | /api/health | | {"ok": true, "version": "..."} |
| GET | /api/areas | | areas.json |
| GET | /api/places?area= | | places + "congestion": forecast(now) |
| GET | /api/alleys?area= | | score_alleys 결과 |
| GET | /api/events?area= | | events |
| POST | /api/parse | {"text"} | parse_request 결과 |
| POST | /api/plan | router req | {"request": req, "packages": [Package]} |
| POST | /api/simulate | {"area","event_id","n_users"} | simulate 결과 |
| POST | /api/groups | {"buyers": [...]} | {"groups": [...]} |
| POST | /api/run-course | {"area","start","distance_km","plogging"} | run_course 결과 |
| POST | /api/plogging/verify | multipart: photo, meta(JSON 문자열) | verify 결과 |
| GET | /api/trash-hotspots?area= | | [...] |
| GET | /api/realtime/{code} | | 실시간 도시데이터 요약. SEOUL_API_KEY 환경변수 있으면 실제 호출, 없으면 POI009만 샘플키 실제 호출, 나머지는 congestion.forecast 결과에 "simulated": true |
| GET | /api/models | | registry.models() |
| GET | /api/sources | | sources.json + 필수 출처 문구 |

**Package 스키마**
```json
{"id": "pkg-...", "title": "공연 끝, 송리단길 2차", "mode": "event", "area": "jamsil",
 "stops": [{"order": 1, "kind": "anchor|alley|run|home", "ref": "POI109|3110xxx|poi id", "name": "...", "lat": 0, "lng": 0,
            "arrive": "iso", "depart": "iso", "congestion": {"level": "...", "index": 0.0},
            "item": {"name": "1인 세트", "list": 22000, "package": 17600, "funded_by": "가게 20%"} }],
 "legs": [{"from": 1, "to": 2, "mode": "walk|bike|run|bus|taxi_share", "minutes": 12, "distance_km": 0.9, "line": [[0,0]]}],
 "price": {"list_total": 69000, "package_total": 41700, "saving": 27300, "saving_rate": 0.4, "breakdown": []},
 "ride_home": {"group_size": 3, "vehicle": "중형", "depart": "iso", "fare_solo": 39000, "fare_each": 17000, "end_alley": "..."},
 "dispersion": {"slot": "B→A→C", "start_offset_min": 15, "why": "..."},
 "explain": ["..."], "data_sources": ["OA-21285", "OA-15572"]}
```

## 6. 프런트엔드 (D 소유, `web/`)

- 빌드 도구 없음. `index.html` + ES 모듈 JS + CSS. 외부 라이브러리는 CDN(cdnjs/unpkg/jsdelivr, 버전 고정): Leaflet 1.9.4, Chart.js 4.4.x. 지도 타일은 OpenStreetMap 또는 CARTO(출처 표기).
- API 베이스는 같은 출처(`/api/...`). `?mock=1` 이면 `web/mock/*.json` 으로 동작(D가 SPEC 스키마대로 목 데이터 작성).
- 모바일 우선(360px~), 한국어. 화면: ① 시작(자연어 입력 + 모드 칩: 공연·경기 / 러닝·플로깅 / 데일리 / 외국인, 인원, 예산, 귀가 동네) ② 패키지 3개 카드(단품 합계 vs 패키지, 절감액, 혼잡 배지, 귀가 동승) ③ 상세(지도 동선, 시간표, 귀가 그룹, 분산 슬롯, 데이터 출처) ④ 러닝·플로깅(코스 지도, 안전 점수, 반납 가게, 사진 인증 업로드) ⑤ 정책·상권 대시보드(골목 잠재력 지도, 분산 시뮬레이션 기존 vs N차로 차트, 쓰레기 위험 지도, 모델 목록) ⑥ 데이터 출처.
- "시뮬레이션", "샘플 데이터", "가정치"인 값은 화면에 그렇게 표시한다.

## 7. 배포 (C 소유)

- `Dockerfile`: python:3.12-slim, `requirements.txt` 설치, `engine/ server/ web/ data/` 복사(`pipeline/raw` 제외), `uvicorn server.main:app --host 0.0.0.0 --port 8080`.
- `fly.toml`: app 이름은 `nchalo-seoul-night`(이미 있으면 오케스트레이터가 바꾼다), primary_region `nrt`, internal_port 8080, auto_stop_machines = "stop", min_machines_running = 0, VM 512MB.
- **배포 명령(`fly launch`, `fly deploy`)은 실행하지 않는다.** 오케스트레이터가 한다.

## 8. 완료 기준

- 각 에이전트는 자기 영역을 스스로 실행해 검증한다(A: 파일 생성·스키마 검증 스크립트, B: `python -m pytest engine/tests` 또는 `python -m unittest`, C: 로컬 uvicorn 기동 후 모든 엔드포인트 호출, D: 목 모드로 렌더 확인 가능한 범위, E·F: 문서 완성).
- 최종 보고: 만든 파일 목록, 검증 결과(실패 포함 그대로), SPEC과 달라진 점, 남은 일. 15~25줄.
