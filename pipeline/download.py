"""Idempotent downloader for Seoul open-data file attachments (no API key).

Usage:
  python -P app/pipeline/download.py                # download everything in MANIFEST (skips existing)
  python -P app/pipeline/download.py list OA-15572  # show attachment list of datasets
  python -P app/pipeline/download.py only OA-15572  # download only these dataset ids

Mechanism (SPEC §0): open the dataset detail page, read downloadFile('<seq>') values and the
`infSeq` hidden input inside <form id="frmFile">, then POST to
https://datafile.seoul.go.kr/bigfile/iot/inf/nio_download.do?&useCache=false
with infId/seqNo/seq/infSeq and the detail page as Referer.
Downloads land in app/pipeline/raw/<ID>/<original file name>.
"""
from __future__ import annotations

import html
import re
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -P drops script dir
from common import RAW, PAGES

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) nchalo-hackathon-pipeline"
DL_URL = "https://datafile.seoul.go.kr/bigfile/iot/inf/nio_download.do?&useCache=false"
MIN_INTERVAL = 0.6  # seconds between requests (<= 2 req/s)
_last = [0.0]

# File attachments: id -> list of regexes matched against attachment titles (first match per
# regex, page order = newest first). None = all attachments.
MANIFEST: dict[str, list[str] | None] = {
    # --- P0
    "OA-21285": [r"121장소 영역"],                    # 121 places polygons (seq 24, infSeq 2)
    "OA-15560": [r"영역-상권"],                       # 상권 영역 shapefile
    "OA-15572": [r"2025"],                            # 추정매출-상권 2025 (fallback if sheet fails)
    "OA-15577": [r"2025"],                            # 점포-상권 2025 (fallback)
    "OA-15069": [r"설치정보_\d{6}"],                  # 가로휴지통 (latest)
    "OA-22205": [r"가로등 위치"],                      # 가로등
    "OA-13252": [r"대여소 정보"],                      # 따릉이 대여소 정보 (latest xlsx; OA-21235 sheet is refused)
    "OA-12921": [r"일별 시간대별 승하차인원_2025"],     # 서울교통공사 daily x hourly (2025)
    "OA-15067": [r"버스정류소위치정보\("],             # bus stop coords (ARS id) -> geocode bins at stops
    "OA-22160": [r"영역-행정동"],                     # 행정동 polygons (OD origins, 구 centroids)
    # --- P1
    "OA-22489": None,                                  # 물품보관함 위치정보 (csv)
    "OA-21695": [r"경로 데이터_SHP"],                  # 안심귀갓길 경로 shp
    "OA-11994": None,                                  # 지천길 선형 (WGS84)
    "OA-11986": None,                                  # 둘레길 선형 (WGS84)
    "OA-12000": None,                                  # 한양도성길 선형 (WGS84)
    "OA-15969": [r"설치 위치정보", r"S-DoT_NATURE_2026\.11\.09"],  # S-DoT sensor locations + 1 week
    "OA-22300": [r"20261030", r"20261031"],            # 수도권 생활이동 Fri+Sat (2 days only)
}

# Sheet-only datasets: downloaded with the page's own "내려받기(CSV)" form (frmSheet) posted with
# its default values (default strWhere/strOrderby exactly as the browser sends them). The only
# override used is the page's own UI filter (filterCol/txtFilter), e.g. 영업상태명 = 영업/정상.
SHEETS: dict[str, dict] = {
    "OA-15584": {},  # 상주인구-상권 (all quarters)
    "OA-15569": {},  # 직장인구-상권
    "OA-15568": {},  # 길단위인구-상권
    "OA-15572": {},  # 추정매출-상권 (sheet default = recent quarters incl. 2026)
    "OA-15577": {},  # 점포-상권 (sheet default = recent quarters)
    "OA-21232": {},  # 역사마스터 (station coordinates)
    "OA-12252": {},  # 호선별 역별 시간대별 승하차 (monthly)
    "OA-15492": {},  # 첫차·막차
    # "OA-21235": {},  # 따릉이 대여소 마스터 -> server answers "잘못된 접근입니다"; OA-13252 file used
    "OA-22586": {},  # 공중화장실
    "OA-16094": {"filterCol": "TRDSTATENM", "txtFilter": "영업/정상"},  # 일반음식점 (operating)
    "OA-16095": {"filterCol": "TRDSTATENM", "txtFilter": "영업/정상"},  # 휴게음식점 (operating)
    "OA-20884": {},  # 공원음수대
    "OA-22438": {},  # 서울둘레길 코스정보 (text only)
    "OA-11994": {},  # 지천길 선형 (WGS84) - geometry columns in the sheet
    "OA-11986": {},  # 둘레길 선형 (WGS84)
    "OA-12000": {},  # 한양도성길 선형 (WGS84)
}

SHEET_URL = "https://datafile.seoul.go.kr/bigfile/iot/sheet/{fmt}/download.do"


def _sleep():
    dt = time.time() - _last[0]
    if dt < MIN_INTERVAL:
        time.sleep(MIN_INTERVAL - dt)
    _last[0] = time.time()


def client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": UA}, timeout=httpx.Timeout(60.0, read=600.0), follow_redirects=True)


def detail_page(c: httpx.Client, inf_id: str, refresh=False) -> tuple[str, str]:
    """Return (html, url). Tries S, F, A variants; caches in raw/pages/."""
    cache = PAGES / f"{inf_id}.html"
    urlf = PAGES / f"{inf_id}.url"
    if cache.exists() and urlf.exists() and not refresh:
        return cache.read_text(encoding="utf-8", errors="replace"), urlf.read_text().strip()
    last = None
    for kind in ("S", "F", "A", "L"):
        url = f"https://data.seoul.go.kr/dataList/{inf_id}/{kind}/1/datasetView.do"
        _sleep()
        r = c.get(url)
        last = (r.text, url)
        if r.status_code == 200 and ("downloadFile(" in r.text or "frmFile" in r.text):
            if "downloadFile(" in r.text:
                break
    text, url = last
    cache.write_text(text, encoding="utf-8")
    urlf.write_text(url)
    return text, url


def parse_files(text: str):
    """Return (infSeq, [ {seq,title,size,date} ])."""
    m = re.search(r'<form[^>]*id="frmFile"[^>]*>(.*?)</form>', text, re.S)
    inf_seq = None
    if m:
        m2 = re.search(r'name="infSeq"\s+value="(\d+)"', m.group(1))
        inf_seq = m2.group(1) if m2 else None
    files = []
    seen = set()
    for tr in re.finditer(r'<tr id="fileTr_\d+">(.*?)</tr>', text, re.S):
        row = tr.group(1)
        ms = re.search(r"downloadFile\('(\d+)'\)", row)
        mt = re.search(r'<span title="([^"]+)"', row)
        tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if not ms:
            continue
        seq = ms.group(1)
        if seq in seen:
            continue
        seen.add(seq)
        title = html.unescape(mt.group(1)) if mt else f"file_{seq}"
        size = re.sub(r"<[^>]+>", "", tds[3]).strip() if len(tds) > 3 else ""
        date = re.sub(r"<[^>]+>", "", tds[4]).strip() if len(tds) > 4 else ""
        files.append({"seq": seq, "title": title, "size": size, "date": date})
    if not files:  # fallback: bare downloadFile calls
        for s in sorted(set(re.findall(r"downloadFile\('(\d+)'\)", text)), key=int):
            files.append({"seq": s, "title": f"file_{s}", "size": "", "date": ""})
    return inf_seq, files


def safe_name(title: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", title).strip()


def download(c: httpx.Client, inf_id: str, f: dict, inf_seq: str, referer: str, force=False) -> Path:
    d = RAW / inf_id
    d.mkdir(parents=True, exist_ok=True)
    out = d / safe_name(f["title"])
    if out.exists() and out.stat().st_size > 0 and not force:
        print(f"  skip (exists) {out.relative_to(RAW)} {out.stat().st_size/1e6:.1f} MB")
        return out
    _sleep()
    data = {"infId": inf_id, "seqNo": "", "seq": f["seq"], "infSeq": inf_seq}
    tmp = out.with_suffix(out.suffix + ".part")
    with c.stream("POST", DL_URL, data=data, headers={"Referer": referer}) as r:
        r.raise_for_status()
        with open(tmp, "wb") as fh:
            for chunk in r.iter_bytes(1 << 20):
                fh.write(chunk)
    head = tmp.read_bytes()[:200]
    if head.lstrip().lower().startswith(b"<!doctype") or head.lstrip().lower().startswith(b"<html"):
        tmp.rename(out.with_suffix(".error.html"))
        raise RuntimeError(f"{inf_id} seq {f['seq']}: server returned HTML instead of file")
    tmp.replace(out)
    print(f"  got {out.relative_to(RAW)} {out.stat().st_size/1e6:.1f} MB")
    return out


def run(ids=None, patterns_override=None):
    with client() as c:
        for inf_id, pats in MANIFEST.items():
            if ids and inf_id not in ids:
                continue
            if patterns_override is not None:
                pats = patterns_override
            text, url = detail_page(c, inf_id)
            inf_seq, files = parse_files(text)
            print(f"{inf_id}: infSeq={inf_seq} files={len(files)}")
            if not files or not inf_seq:
                print(f"  !! no file attachments on {url} (sheet/API-only dataset)")
                continue
            chosen = []
            if pats is None:
                chosen = files
            else:
                for p in pats:
                    for f in files:  # newest first on the page
                        if re.search(p, f["title"]) and f not in chosen:
                            chosen.append(f)
                            break
            for f in chosen:
                try:
                    download(c, inf_id, f, inf_seq, url)
                except Exception as e:  # keep going
                    print(f"  !! failed {f['title']}: {e}")


def sheet_form(c: httpx.Client, inf_id: str, refresh=False) -> dict:
    cache = PAGES / f"{inf_id}.sheet.html"
    if cache.exists() and not refresh:
        text = cache.read_text(encoding="utf-8", errors="replace")
    else:
        _sleep()
        r = c.get(f"https://data.seoul.go.kr/dataList/sheetView.do?infId={inf_id}&srvType=S",
                  headers={"Referer": f"https://data.seoul.go.kr/dataList/{inf_id}/S/1/datasetView.do"})
        text = r.text
        cache.write_text(text, encoding="utf-8")
    m = re.search(r'<form name="frmSheet"[^>]*>(.*?)</form>', text, re.S)
    if not m:
        raise RuntimeError(f"{inf_id}: no frmSheet (not a sheet dataset?)")
    form = {}
    for inp in re.finditer(r'<input(?:\s+[\w:-]+(?:="[^"]*")?)*\s*/?>', m.group(1)):
        tag = inp.group(0)
        if 'type="hidden"' not in tag:
            continue
        n = re.search(r'name="([^"]+)"', tag)
        v = re.search(r'value="([^"]*)"', tag)
        if n:
            form[n.group(1)] = html.unescape(v.group(1)) if v else ""
    form.setdefault("filterCol", "")
    form.setdefault("txtFilter", "")
    form["serviceKind"] = "1"
    return form


def download_sheet(c: httpx.Client, inf_id: str, fmt="csv", force=False, extra: dict | None = None) -> Path:
    d = RAW / inf_id
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"sheet.{fmt}"
    if out.exists() and out.stat().st_size > 1000 and not force:
        print(f"  skip (exists) {out.relative_to(RAW)} {out.stat().st_size/1e6:.1f} MB")
        return out
    form = sheet_form(c, inf_id)
    form.update(extra or {})
    print(f"  sheet form strWhere={form.get('strWhere')!r} order={form.get('strOrderby')!r}")
    _sleep()
    tmp = out.with_suffix(".part")
    ref = f"https://data.seoul.go.kr/dataList/{inf_id}/S/1/datasetView.do"
    with c.stream("POST", SHEET_URL.format(fmt=fmt), data=form, headers={"Referer": ref}) as r:
        r.raise_for_status()
        with open(tmp, "wb") as fh:
            for chunk in r.iter_bytes(1 << 20):
                fh.write(chunk)
    tmp.replace(out)
    print(f"  got {out.relative_to(RAW)} {out.stat().st_size/1e6:.1f} MB")
    return out


def run_sheets(ids=None):
    with client() as c:
        for inf_id, extra in SHEETS.items():
            if ids and inf_id not in ids:
                continue
            print(f"{inf_id}: sheet csv {extra or ''}")
            try:
                download_sheet(c, inf_id, extra=extra)
            except Exception as e:
                print(f"  !! sheet failed: {e}")


# data.go.kr file datasets (district-level bin files; checked 2026-11-24: no coordinates, unused). Free file data, no login; the
# portal's own flow: selectFileDataDownload.do -> check-limit.json -> fileDownload.do
DATAGOKR: dict[str, str] = {
    "15096706": "송파구 가로휴지통 설치 위치",
    "15086841": "마포구 가로 쓰레기통",
    "15133750": "영등포구 가로 쓰레기통",
    "15038389": "서대문구 가로휴지통",
    "15038108": "동작구 가로쓰레기통",
    "15151144": "강남구 가로쓰레기통",
    "15119078": "문화체육관광부_전국공공체육시설 현황",  # 관람석 수 (events.json 대형 행사장 수용 인원)
}


def run_datagokr(ids=None):
    import json as _json
    base = "https://www.data.go.kr"
    with client() as c:
        for pk, label in DATAGOKR.items():
            if ids and pk not in ids:
                continue
            d = RAW / f"DGK-{pk}"
            d.mkdir(parents=True, exist_ok=True)
            done = [p for p in d.iterdir() if p.is_file() and not p.name.endswith((".part", ".json"))]
            if done:
                print(f"DGK-{pk}: skip (exists) {done[0].name}")
                continue
            _sleep()
            page = c.get(f"{base}/data/{pk}/fileData.do").text
            (PAGES / f"dgk_{pk}.html").write_text(page, encoding="utf-8")
            m = re.search(r"fn_fileDataDown\('(\d+)',\s*'([^']+)',\s*'([^']*)',\s*'(\d+)',\s*'(\d+)'\)", page)
            if not m:
                print(f"DGK-{pk}: no download button found")
                continue
            ppk, dpk, atch, sn, hist = m.groups()
            _sleep()
            r = c.post(f"{base}/tcs/dss/selectFileDataDownload.do",
                       data={"publicDataDetailPk": dpk, "publicDataPk": ppk, "atchFileId": atch,
                             "fileDetailSn": sn, "publicDataTyCode": "PR0051"},
                       headers={"Referer": f"{base}/data/{pk}/fileData.do", "X-Requested-With": "XMLHttpRequest"})
            try:
                j = _json.loads(r.text)
            except Exception:
                print(f"DGK-{pk}: unexpected response {r.text[:200]!r}")
                continue
            (d / "meta.json").write_text(_json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")
            if not j.get("status"):
                print(f"DGK-{pk}: refused {j.get('error')}")
                continue
            atch, sn = j["atchFileId"], j["fileDetailSn"]
            info = j.get("dataSetFileDetailInfo", {})
            nm = info.get("dataNm") or label
            _sleep()
            lim = c.post(f"{base}/cmm/cmm/check-limit.json", data={"atchFileId": atch, "fileDetailSn": sn},
                         headers={"Referer": f"{base}/data/{pk}/fileData.do", "X-Requested-With": "XMLHttpRequest"})
            try:
                need = bool(_json.loads(lim.text).get("needCaptcha"))
            except Exception:
                need = False
            if need:
                print(f"DGK-{pk}: captcha required, stop")
                continue
            _sleep()
            r = c.get(f"{base}/cmm/cmm/fileDownload.do", params={"atchFileId": atch, "fileDetailSn": sn, "dataNm": nm},
                      headers={"Referer": f"{base}/data/{pk}/fileData.do"})
            cd = r.headers.get("content-disposition", "")
            ext = ".csv"
            mm = re.search(r"\.(csv|xlsx|xls|zip|json)", cd, re.I)
            if mm:
                ext = "." + mm.group(1).lower()
            if r.content[:15].lower().startswith((b"<!doctype", b"<html")):
                print(f"DGK-{pk}: got HTML instead of file")
                continue
            out = d / (safe_name(nm) + ext)
            out.write_bytes(r.content)
            print(f"DGK-{pk}: got {out.name} {len(r.content)/1e3:.0f} KB")


def list_files(ids):
    with client() as c:
        for inf_id in ids:
            text, url = detail_page(c, inf_id)
            inf_seq, files = parse_files(text)
            t = re.search(r"<title>(.*?)</title>", text, re.S)
            print(f"== {inf_id} infSeq={inf_seq} {url} {t.group(1).strip() if t else ''}")
            for f in files:
                print(f"   seq={f['seq']:>4}  {f['size']:>8}  {f['date']:<12} {f['title']}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "list":
        list_files(a[1:])
    elif a and a[0] == "only":
        run(ids=set(a[1:]))
        run_sheets(ids=set(a[1:]))
    elif a and a[0] == "dgk":
        run_datagokr(ids=set(a[1:]) or None)
    elif a and a[0] == "sheet":
        run_sheets(ids=set(a[1:]) or None)
    elif a and a[0] == "get":  # get <ID> <regex>  ad-hoc single file
        inf, pat = a[1], a[2]
        MANIFEST.setdefault(inf, [pat])
        run(ids={inf}, patterns_override=[pat])
    else:
        run()
        run_sheets()
        # run_datagokr() is optional (`download.py dgk`): district bin files on data.go.kr were tried
        # but carry addresses only (no coordinates), so the Seoul-wide OA-15069 file is geocoded instead.
