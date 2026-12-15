"""sources.json: per-file provenance, licence and attribution (SPEC §3).

Dataset names come from the Seoul catalog CSV (data/raw/seoul_opendata_catalog_2026-10.csv) and
licences from the cached dataset detail pages (raw/pages/*.html, "이용허락범위").
Run last: python -P app/pipeline/build_sources.py
"""
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import *  # noqa

WORK = PIPE / "work"
SEOUL = "출처: 서울 열린데이터광장(data.seoul.go.kr)"
KT = "출처: 서울특별시·KT, 서울시 통신데이터"


def catalog_names():
    import pandas as pd
    p = PROJECT / "data" / "raw" / "seoul_opendata_catalog_2026-10.csv"
    df = pd.read_csv(p, encoding="cp949")
    return dict(zip(df.iloc[:, 0], df.iloc[:, 2]))


def licence(inf_id):
    p = PAGES / f"{inf_id}.html"
    if not p.exists():
        return None
    t = p.read_text(encoding="utf-8", errors="replace")
    txt = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)))
    m = re.search(r"이용허락범위 -->\s*(?:이용허락범위\s*)?(.*?) AI유형", txt)
    return m.group(1).strip() if m else None


def ds(names, inf_id, note=None, kt=False):
    lic = licence(inf_id) or "상세 페이지 확인 필요"
    if lic == "제한 없음":
        lic = "이용허락범위 제한 없음"
    if inf_id == "OA-21285":
        lic += " - 재이용 시 출처 표시"
    d = {"id": inf_id, "name": names.get(inf_id, inf_id), "license": lic,
         "attribution": KT if kt else SEOUL,
         "url": f"https://data.seoul.go.kr/dataList/{inf_id}/S/1/datasetView.do"}
    if kt:
        d["license_note"] = ("KT 통신데이터 조건: 분석·가공 결과물의 상업적 이용 허용(출처 표시 필수), "
                             "원본의 유상 재배포·단순 변형 판매 금지")
    if note:
        d["note"] = note
    return d


def jload(name, default=None):
    p = WORK / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def main():
    n = catalog_names()
    built = now_iso()
    alleys = read_json("alleys.json")
    q = alleys[0]["quarter"] if alleys else None
    tm = jload("transit_meta.json", {})
    sm = jload("safety_meta.json", {})
    om = jload("od_meta.json", {})
    ps = jload("pois_stats.json", {})
    noise = jload("sdot_night.json", {})
    out = [
        {"file": "areas.json", "datasets": [], "method": "SPEC §2 bbox 그대로. center = bbox 중심.", "built_at": built},
        {"file": "places.json",
         "datasets": [ds(n, "OA-21285", "첨부 '서울시 주요 121장소 목록.xlsx'·'121장소 영역.zip'(WGS84 shp)")],
         "method": ("121곳 목록 + 영역 폴리곤(최대 면적 조각, shapely simplify로 60점 이하). lat/lng = 폴리곤 중심점"
                    "(중심이 밖이면 representative point). area = 중심점이 들어간 bbox, 없으면 폴리곤의 40% 이상이 "
                    "들어간 bbox(월드컵공원 POI106), 아니면 null. area_m2 = EPSG:5181 면적."),
         "built_at": built},
        {"file": "alleys.json",
         "datasets": [ds(n, "OA-15560", "상권 영역 shp, Korea 2000 Central Belt(EPSG:5181) -> WGS84"),
                      ds(n, "OA-15572", f"추정매출-상권, {q} 분기"), ds(n, "OA-15577", f"점포-상권, {q} 분기"),
                      ds(n, "OA-15568", f"길단위인구-상권, {q} 분기"), ds(n, "OA-15584", f"상주인구-상권, {q}"),
                      ds(n, "OA-15569", f"직장인구-상권, {q}"),
                      ds(n, "OA-15969", f"S-DoT 환경정보 {noise.get('period')} 1주, 소음 평균(dB)")],
         "method": (f"대상 bbox 안에 중심점이 있는 상권(골목상권·발달상권·전통시장·관광특구) 전부. 수치는 {q} 분기 원자료 "
                    "합계. 시트 원자료는 '내려받기(CSV)'(datafile.seoul.go.kr sheet download)로 받음."),
         "fields": {
             "stores": "점포-상권 전체_점포_수 합(전 업종)",
             "night_stores": "외식 10개 업종(한식·중식·일식·양식·제과점·패스트푸드·치킨·분식·호프-간이주점·커피-음료) 점포 수",
             "bar_stores": "호프-간이주점 점포 수",
             "sales_total": "추정매출 당월_매출_금액 합(전 업종, 원)",
             "sales_21_24 / sales_00_06 / sales_17_21": "시간대별 매출 금액 합",
             "night_sales_share": "sales_21_24 / sales_total (21~24시 매출 비중)",
             "food_night_sales_share": "외식 10개 업종만의 21~24시 매출 비중",
             "food_ticket_21_24 / food_tx_21_24": "야간 객단가(원/건) = 외식 10개 업종(CS100001~010) 21~24시 매출 금액 합 ÷ 21~24시 매출 건수 합(원자료 열 시간대_건수~24_매출_건수), 해당 분기. _4q = 최근 4개 분기 합산(E1 01_avg_ticket.py와 같은 정의). 카드 1건 = 일행 결제일 수 있음",
             "night_sales_share_prev_year": "1년 전 같은 분기의 night_sales_share",
             "footfall_total / footfall_21_24 / footfall_00_06": "길단위인구 총_유동인구_수, 시간대_21_24·00_06 유동인구 수(원자료 단위 그대로)",
             "night_footfall_share": "footfall_21_24 / footfall_total",
             "category_sales": "업종별 매출 금액(외식 10개 업종 + 편의점·노래방)",
             "residential_ratio": "상주인구 / (상주인구 + 직장인구). 둘 다 없으면 null",
             "noise_db_night": "S-DoT 센서 야간(22~05시) 소음 평균. 폴리곤 안 센서 평균, 없으면 300m(+상권 반경) 안 최근접 센서, 없으면 null",
             "franchise_share / open_rate / close_rate": "프랜차이즈·개업·폐업 점포 수 / 전체 점포 수",
         },
         "limitations": "추정매출은 카드사 기반 추정치(외국인 소비 일부 누락 가능). 상권 영역은 2023-10 판. 상권 0곳 매출 없음은 null.",
         "built_at": built},
        {"file": "alley_features_all.json", "datasets": [ds(n, x) for x in ("OA-15560", "OA-15572", "OA-15577", "OA-15568", "OA-15584", "OA-15569", "OA-15969")],
         "method": "alleys.json과 같은 필드, 서울 전체 1,650개 상권. 폴리곤 대신 중심점(lat/lng). area는 대상 지역 밖이면 null.",
         "built_at": built},
        {"file": "pois.json", "datasets": [ds(n, "OA-16094", "영업/정상만 (시트 UI 필터 영업상태명)"), ds(n, "OA-16095", "영업/정상만")],
         "method": ("좌표정보(X,Y)는 EPSG:5174 -> WGS84 (실제 주소 대조로 확인). kind: 호프/통닭·정종/대포집/소주방·감성주점·라이브카페=bar, "
                    "까페·커피숍·다방·전통찻집·기타 휴게음식점=cafe, 과자점·아이스크림·떡카페=dessert, 그 외 일반음식점·패스트푸드·일반조리판매=restaurant "
                    "(편의점·백화점·푸드트럭·출장조리 등 제외). 지역당 최대 1,500개: 상권 폴리곤 안 우선, (상권,kind) 라운드로빈. "
                    f"통계: {json.dumps(ps, ensure_ascii=False)}"),
         "built_at": built},
        {"file": "transit.json",
         "datasets": [ds(n, "OA-21232", "역 좌표"), ds(n, "OA-12252", f"{tm.get('month')} 월 시간대별 승하차(수준)"),
                      ds(n, "OA-12921", "2025년 일별 시간대별 승하차(평일/주말 비율)"), ds(n, "OA-15492", "막차"),
                      ds(n, "OA-13252", f"따릉이 대여소 정보 {tm.get('bike_file')}")],
         "method": ("hourly = 0~23시 승차+하차 하루 평균. 최근월 월합계 T_h를 2025년 같은 역·호선의 주말/평일 비율 r_h(없으면 서울교통공사 전체 비율)로 "
                    f"나눔: 평일 = T_h/(W+N*r_h), 주말·공휴일 = r_h*평일 (W={tm.get('working_days')}, N={tm.get('nonworking_days')}). "
                    "환승역은 호선 합. hourly_lines·hourly_ratio_source에 사용 호선/비율 출처 기록. last_train = 평일 방향별 막차 중 가장 늦은 시각 "
                    "(서울교통공사 노선만, 코레일·공항철도·신림선 등은 null). bike.racks = LCD+QR 거치대 수. "
                    "OA-21235(따릉이 대여소 마스터) 시트 다운로드는 서버가 거부해 OA-13252 첨부파일(거치대 수 포함)을 사용."),
         "built_at": built},
        {"file": "safety.json",
         "datasets": [ds(n, "OA-22205"), ds(n, "OA-21695"), ds(n, "OA-22586"), ds(n, "OA-20884"), ds(n, "OA-15069"),
                      ds(n, "OA-15067", "버스정류소 좌표 (휴지통 지오코딩용)"), ds(n, "OA-16094", "주소-좌표 사전 (휴지통 지오코딩용)"),
                      ds(n, "OA-22160", "행정동 경계 (지오코딩 검증용)"), ds(n, "OA-22489"), ds(n, "OA-21232"),
                      ds(n, "OA-11994"), ds(n, "OA-11986"), ds(n, "OA-12000")],
         "method": ("모두 대상 bbox 안만. streetlights: 서울시 관리 가로등(OA-22205, bbox 안 "
                    f"{sm.get('lamps_in_areas')}개)을 EPSG:5181 100m 격자로 집계(격자 중심, 개수). 자치구 관리 보안등은 포함 안 됨. "
                    "bins: OA-15069는 주소만 있어 직접 지오코딩: ① 설명의 버스정류소 ARS번호 ② 도로명주소 일치(인허가 주소-좌표 사전) "
                    "③ 지번 일치 ④ 같은 도로 ±10 건물번호 ⑤ 지하철역명 순. 결과가 해당 구 경계(+250m) 밖이면 버림. "
                    f"결과: {json.dumps(sm.get('bin_geocode'), ensure_ascii=False)} (설치 지점 {sm.get('bin_sites_seoul')}곳, 일반/재활용 통합). "
                    "lockers: 보관함 위치에 좌표가 없어 역 좌표 사용(location_precision=station). "
                    "trails: 시트에 SHAPE(선형)가 빠져 대표점 1개만(geometry=point_only). safe_routes: 안심귀갓길 경로 shp(2022~23)."),
         "built_at": built},
        {"file": "hourly_profiles.json",
         "datasets": [ds(n, "OA-12252"), ds(n, "OA-12921"), ds(n, "OA-15568"), ds(n, "OA-21285")],
         "method": ("앵커(대상 지역 안 121곳)별 0.5*지하철(600m 안 역 승하차 곡선) + 0.5*길단위인구(겹치는 상권의 시간대 구간을 시간당 균등 분배, "
                    "요일 비율로 평일/주말 조정), 평일·주말 통틀어 최대 1로 정규화. base_people = 주변 역 피크 시간 승하차(명/시간), 현장 인원 아님."),
         "built_at": built},
        {"file": "events.json",
         "datasets": [ds(n, "OA-15486", "공연·축제(문화포털). 행사시간 문구로 회차 시각 계산"),
                      ds(n, "OA-15497", "잠실종합운동장·주경기장·야구장·실내체육관 공연·경기 일정"),
                      ds(n, "OA-15487", "문화공간 좌표(객석수는 대부분 비어 있음)"),
                      ds(n, "OA-16021", "공연장 인허가 영업상태(좌표 EPSG:5174)"),
                      {"id": "15119078", "name": "문화체육관광부_전국공공체육시설 현황(2021-12 기준)",
                       "license": "공공누리 제1유형(출처표시), 상업 이용 가능", "attribution": "출처: 문화체육관광부, 공공데이터포털",
                       "url": "https://www.data.go.kr/data/15119078/fileData.do", "note": "대형 행사장 관람석 좌석수"}],
         "method": ("실제 행사 + 대형 행사장 샘플. source='seoul-culture'(OA-15486 공연·축제, 대상 bbox 안, 전시·교육·영화 제외, "
                    "31일 넘는 축제 제외), 'seoul-stadium'(OA-15497 잠실 시설의 공연·프로경기), 'sample'(ev-* 14건, 제목 [샘플], 이전 events.json = "
                    "events_sample.json 그대로. 공개 일정에 12월 대형 저녁 행사가 아직 없어 시연용으로 유지, 같은 장소·날짜의 실제 행사가 생기면 뺌). "
                    "한 행 = 한 밤(회차), 공연 한 편은 최대 7밤, occurrences 에 창 안 전체 날짜. times_known = 행사시간 문구에서 시각을 읽음. "
                    "expected_attendance = 좌석 수 × 가정 점유율(0.75, 경기 0.6) 또는 좌석 자료가 없으면 기본값(가정치), "
                    "근거는 attendance_basis. 집계: "
                    + json.dumps((jload("events_coverage.json") or {}).get("rows_per_area_source"), ensure_ascii=False)
                    + ", 창 " + json.dumps((jload("events_coverage.json") or {}).get("window"), ensure_ascii=False)),
         "built_at": built},
        {"file": "od_demand.json", "datasets": [ds(n, "OA-22300", f"일별 파일 {om.get('days')}", kt=True), ds(n, "OA-22160", "행정동 경계·구 중심점")],
         "method": ("실제 값. 출발 행정동 = 중심점이 대상 bbox 안인 행정동, 출발 시각 코드 22·23·00·01시(22~02시), 전 목적 합산. "
                    "share = 목적지별 이동량 / 전체, trips_per_night = 하루 평균 이동량, home_share = 목적코드 3(귀가로 추정) 비율. "
                    "서울은 구 단위(행정동 경계 합집합 중심점), 경기는 시 단위·인천은 1개(좌표는 시청 근사 좌표, 표시용), 그 밖은 '기타 지역'(좌표 null). "
                    f"요약: {json.dumps(om.get('areas'), ensure_ascii=False)}"),
         "built_at": built},
    ]
    write_json("sources.json", out, indent=1)


if __name__ == "__main__":
    main()
