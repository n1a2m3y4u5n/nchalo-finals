# app/pipeline — N차로 data pipeline (agent A)

Builds every file in SPEC §3 (`app/data/*.json`) from real Seoul open data. Events are the only
intentionally synthetic file. Downloads live in `app/pipeline/raw/` (not deployed, never `cd` into it).
Intermediate files go to `app/pipeline/work/`.

```bash
python -P app/pipeline/download.py        # idempotent: skips files already in raw/ (~0.5 GB, mostly OA-22300/OA-15969/OA-15572)
python -P app/pipeline/build_all.py       # all build steps in order + validate (~30 s)
python -P app/pipeline/validate.py        # schema / count / size check, exit 1 if a P0 file fails
python -P app/pipeline/download.py list OA-15572   # show a dataset's attachments
```

`-P` keeps the script's directory off `sys.path`; each script adds `app/pipeline/` itself.

## How downloads work (no API key)

* **File attachments**: parse `downloadFile('<seq>')` and the `infSeq` inside `<form id="frmFile">` on the
  detail page, POST `infId/seqNo/seq/infSeq` to `datafile.seoul.go.kr/bigfile/iot/inf/nio_download.do`
  with the page as Referer (`download.py: MANIFEST`).
* **Sheet-only datasets**: the page's own "내려받기(CSV)" form. `sheetView.do?infId=..` holds `<form name="frmSheet">`;
  its hidden inputs are posted unchanged to `datafile.seoul.go.kr/bigfile/iot/sheet/csv/download.do`
  (`download.py: SHEETS`). The only change is the page's own UI filter (`filterCol/txtFilter`), used to keep
  just 영업/정상 rows of the licence datasets. Sheet defaults decide the period: 추정매출/점포 sheets hold
  2025Q1–2026Q2, the population sheets hold every quarter.
* Rate limit: ≥0.6 s between requests. Cached detail pages: `raw/pages/`.

## Output files

| file | rows (2026-11-24 build) | built by | source data | real / derived |
|---|---|---|---|---|
| areas.json | 3 | build_places | SPEC §2 | given |
| places.json | 121 (23 in areas) | build_places | OA-21285 121장소 목록 + 영역 shp | real polygons, simplified to ≤60 pts |
| alleys.json | 218 (jamsil 65, mapo 76, yeouido 77) | build_alleys | OA-15560, 15572, 15577, 15568, 15584, 15569, 15969 | real values for quarter **20262** |
| alley_features_all.json | 1,650 (all Seoul 상권) | build_alleys | same | same fields + centroid, no polygon |
| pois.json | 4,500 (1,500/area) | build_pois | OA-16094 일반음식점, OA-16095 휴게음식점 (영업/정상) | real |
| transit.json | 47 stations, 455 bike stations | build_transit | OA-21232, 12252, 12921, 15492, 13252 | real; weekday/weekend split derived |
| safety.json | lights 804 cells (4,843 lamps), bins 570, toilets 670, water 258, safe_routes 53, lockers 42, trails 7 | build_safety | OA-22205, 15069 (+15067, 16094, 22160 for geocoding), 22586, 20884, 21695, 22489, 11994/11986/12000 | real; bins geocoded, lockers at station coords, trails point-only |
| hourly_profiles.json | 23 anchors | build_profiles | transit.json + OA-15568 | derived (method in file) |
| od_demand.json | 3 areas × 55 destinations | build_od | OA-22300 수도권 생활이동 (KT), OA-22160 | real (2 nights: 2026-10-30 Fri, 10-31 Sat) |
| events.json | 30 = 16 real (jamsil 7, mapo 2, yeouido 7) + 14 sample | build_events | OA-15486, OA-15497, OA-15487, OA-16021, data.go.kr 15119078 | real rows `source: "seoul-culture"`/`"seoul-stadium"`, samples `ev-*` (backup: events_sample.json) |
| linger.json | ELI v2 (+v1) | build_linger | OA-12921, **OA-22441**, OA-12252 | derived |
| sources.json | 10 entries | build_sources | catalog CSV + cached pages | licences parsed from the detail pages |

Total `app/data/` ≈ 3.5 MB.

## Field definitions (alleys / alley_features_all)

* `quarter` = `20262` (latest quarter present in all five 상권 datasets).
* `stores` = 전체_점포_수 summed over all 업종; `night_stores` = 10 food & drink 업종 (한식·중식·일식·양식·제과점·
  패스트푸드·치킨·분식·호프-간이주점·커피-음료); `bar_stores` = 호프-간이주점 only.
* `sales_*` = 추정매출 amounts (원자료 `당월_매출_금액` and time-band columns, summed over 업종).
  `night_sales_share = sales_21_24 / sales_total`; `food_night_sales_share` is the same for the 10 food 업종.
  `food_ticket_21_24` = night ticket (원 per card transaction) = 21–24시 sales ÷ 21–24시 transactions of the 10 food
  업종 (CS100001–010; count column `시간대_건수~24_매출_건수`), quarter 20262, with the count in `food_tx_21_24`;
  `_4q` = pooled over the last 4 quarters (2025Q3–2026Q2). Same definition as research/impact/econ/scripts/01_avg_ticket.py
  (Seoul 골목상권 median 50,238원 for 20262, identical).
  `night_sales_share_prev_year` = same quarter of 2025.
* `footfall_*` = 길단위인구 (raw units), `night_footfall_share = footfall_21_24 / footfall_total`.
* `residential_ratio = 상주인구 / (상주인구 + 직장인구)`.
* `noise_db_night` = mean "소음 평균(dB)" of S-DoT sensors between 22:00 and 05:59 over one week
  (2026-11-09..15); sensors inside the polygon, else the nearest within 300 m (+ half the 상권's size), else null.
* Extra fields kept for modelling: `bar_stores, franchise_share, open_rate, close_rate, sales_17_21,
  food_sales_total, weekend_sales_share, sales_2030_share, footfall_00_06, footfall_2030_share,
  footfall_weekend_share, residents, workers, area_m2, district, dong, dong_code`.

## Coordinate systems

* 상권/행정동 shp (OA-15560, OA-22160): `.prj` = Korea 2000 Central Belt → EPSG:5181 → WGS84.
* 인허가 X/Y (OA-16094/16095): EPSG:5174. Checked against known addresses (올림픽로 300, 세종대로 110,
  통일로 842): 20–100 m error for 5174 versus 190–320 m for EPSG:2097/5181.
* Everything else is already WGS84. Output coordinates are rounded to 6 decimals.

## Methods and limitations

* **transit.hourly**: `0..23` = 승차+하차 per day. Level = OA-12252 for 2026-10 (all operators). The
  weekday/weekend split uses r_h = weekend/weekday from the 2025 daily file OA-12921 for the same station and line
  (서울교통공사 lines 1–8), or the system-wide 2025 ratio for other lines (9호선, 코레일, 공항철도, 신림선…).
  Formula: weekday = T_h/(W + N·r_h), weekend = r_h·weekday. October 2026 has W=20, N=11 (weekends, 10/5 substitute
  holiday, 10/9). Hours 01–04 are 0 for most stations. `hourly_lines` and `hourly_ratio_source` record what was used.
* **transit.last_train**: latest weekday last departure over all directions (OA-15492, 서울교통공사 only;
  times after midnight are e.g. `00:58`). Also `last_train_weekend` and a `last_trains` list. Null for
  가좌, 수색 and 서울지방병무청 (코레일 and 신림선 lines).
* **bike**: OA-21235 (대여소 마스터) sheet download is refused by the server ("잘못된 접근입니다"), so the OA-13252
  attachment `공공자전거 대여소 정보(26.6월 기준).xlsx` is used. `racks` = LCD + QR 거치대 수. The id is
  `OA13252-<대여소번호>` (this is not the `ST-` id of the master).
* **streetlights**: OA-22205 only has city-managed lamps (19,031 Seoul-wide, 4,843 in the bboxes). District-managed
  보안등 are missing, so sparse cells do not mean "dark". Edge cells whose centre falls outside the bbox are clamped to
  the bbox edge (≤50 m).
* **bins**: OA-15069 (2025-11) has addresses only. District files on data.go.kr were checked and have no coordinates
  either. Geocoding order: bus-stop ARS id in the text (OA-15067), exact road address, exact jibun address
  (address→coordinate table built from licence records), same road ±10 building numbers, subway station name.
  Results outside the stated 구 (+250 m) are rejected. Seoul-wide: 4,580 sites. bus_stop 1,919 · road 1,234 ·
  road_nearest 765 · jibun 176 · station 119 · unmatched 367. Each row carries `geocode`.
* **lockers**: OA-22489 lists lockers by station name only, so the station coordinate is used
  (`location_precision: "station"`, banks counted). OA-22731 is API-only.
* **trails**: the sheet export of OA-11994/11986/12000 drops the SHAPE column (`[B@…`), and the ITRF2000
  twins and OA-22992 (images, 공공누리 4유형) don't help. So each trail is a single representative point
  (`geometry: "point_only"`). The engine should use safe_routes and streetlights for night walking routes.
* **pois**: ≤1,500 per area. POIs inside an alleys.json polygon come first (골목상권 wins when polygons overlap),
  then round-robin over (alley, kind) so all alleys get some POIs. Kinds: bar = 호프/통닭, 정종/대포집/소주방,
  감성주점, 라이브카페; cafe = 까페, 커피숍, 다방, 전통찻집, 기타 휴게음식점; dessert = 과자점, 아이스크림, 떡카페;
  everything else = restaurant. Excluded: 편의점, 백화점, 푸드트럭, 출장/이동조리, 키즈카페 and similar.
  About 11k licence rows without X/Y are dropped.
* **hourly_profiles**: 0.5 × subway curve (stations within 600 m of the place polygon) + 0.5 × footfall curve
  (OA-15568 time bands of the overlapping 상권, spread evenly within each band, weekday/weekend scaled by
  day-of-week columns). The max over both day types is 1. `base_people` = peak hourly 승하차 of those stations
  (people per hour, a scale reference rather than a head count). Places without 상권 overlap (한강공원 등,
  잠실종합운동장) use the subway curve only.
* **od_demand**: origins are 행정동 whose centroid is in the bbox (23/15/16). Departures use hour codes
  22, 23, 00, 01, all 7 purposes summed. Purpose code 3 is inferred to be 귀가 (largest non-기타 class at night)
  and reported as `home_share`. Seoul destinations are 구 (centroid of the 행정동 union). 경기 is grouped by 시 and
  인천 is one row; their coordinates are **approximate city-hall points hard-coded for display**. Other regions →
  "기타 지역" with null coordinates. Only 2 days (≈157 MB of zips) were used, not a full month.
  Attribution: "출처: 서울특별시·KT, 서울시 통신데이터".
* **events** (`SEOUL_API_KEY=... python -P app/pipeline/build_events.py`; the key is read from the environment only,
  raw files hold rows only; without a key the newest cached raw file is used): window = today .. +45 days.
  OA-15486 문화행사 rows inside the bboxes, categories 콘서트·클래식·국악·독주/독창회·뮤지컬/오페라·연극·무용 + 축제
  (≤ 31 days); 전시·교육/체험·영화·기타 are dropped (no exit wave). One row per night (≤ 7 nights per run, all dates
  in `occurrences`); start/end parsed from `PRO_TIME` (`times_known`), else 19:30 + 120 min. OA-15497 (잠실 시설
  공연·프로경기) uses the same parser on `USE_TIME`; it is posted monthly (2026-11-24: last row 11-30, none at 잠실
  in the window). `expected_attendance` = seats × 0.75 (sports 0.6) when seats are known: big venues from
  data.go.kr 15119078 공공체육시설 현황 (2021-12: 잠실 주경기장 69,599 · 야구장 24,278 · 실내체육관 11,044 ·
  학생체육관 5,400 · KSPO DOME(제1체육관) 14,595 · 서울월드컵경기장 66,704 · 고척 16,744, outside the areas),
  롯데콘서트홀 2,036 / 샤롯데씨어터 1,241 as labelled assumptions; else 150 (performance) / 500 (festival), labelled
  `assumed_default`. OA-15487 SEAT_CNT is empty for 154/156 in-area spaces. The 14 sample events of the old file are
  kept unchanged (ids `ev-*`, titles `[샘플]`) unless a real event at the same venue and date replaces them.
  Coverage report: `work/events_coverage.json`. OA-23041 (aiViewCulture) returns the same 19,789 rows as OA-15486.
* **linger (ELI v2)**: `build_linger.py` adds OA-22441 (9호선 2·3단계 역별 일별 시간대, 2023–2025 files, cp949,
  thousands separators). Its `00시-01시` column belongs to the same service day (Fri rows avg 33 vs Sat/Sun 0.2), so
  23–01 = `23시-24시` + `00시-01시`. Venue stations gain 종합운동장(9), 올림픽공원(9), 한성백제(9); event nights,
  neighbours and baselines are unchanged, so v1 → v2 differs only by station coverage (`eli_v1`, `comparison`).
  여의도(9)/샛강 are 9호선 1단계 (not in OA-22441) and keep the OA-12252 monthly correction.
  Extra fields (headline v2 unchanged): `eli_ext` for 잠실종합운동장 = v2 neighbours + 삼성(2)·봉은사(9) (the alleys
  the engine routes buyers to; same method, bootstrap, placebo; `eli_ext_meta` has delta vs v2 and per-night SD), and
  `return_boarding` = RR per night (venue station 18–25시 승차 ÷ 15–21시 하차, same service day; `rr` on each night)
  with strata SDs of log RR and nights per arm for a −5% effect. The 잠실 calendar strata use OA-15497.
  `eli_dest` (all four venues): neighbours = the stations where the engine's packages send buyers home
  (`home_plan.station` of `engine.router.plan_packages`, district_scope default, OD-weighted homes × party 1/2/4 ×
  prefs none/술, k=3), derived by `derive_dest_stations.py` → `work/dest_stations.json` (≥ 2% of weight, venue stations
  removed). Run `derive_dest_stations.py` before `build_linger.py` whenever events or alleys change.
* Sheet CSVs are cp949, so some special characters become `?` (e.g. `종로?청계`). Names come from the shapefile,
  which is utf-8.

## Scripts

`common.py` (paths, AREAS, encoding detection, zip extraction with cp949 names, projections, simplification),
`download.py`, `build_places.py`, `build_noise.py`, `build_alleys.py`, `build_pois.py`, `build_transit.py`,
`build_safety.py`, `build_profiles.py`, `build_events.py`, `build_od.py`, `build_sources.py`, `build_all.py`,
`validate.py`.
