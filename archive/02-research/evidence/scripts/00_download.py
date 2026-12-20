"""Download and unpack the raw files used by the evidence scripts (no API key needed).

Seoul open-data file download = POST to nio_download.do with infId / seq / infSeq, detail page as Referer.
Existing files are kept (delete raw/<file> to force a re-download).
Run from research/evidence:  python -P scripts/00_download.py
"""
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -P drops the script dir

from common import RAW

URL = "https://datafile.seoul.go.kr/bigfile/iot/inf/nio_download.do?&useCache=false"
FILES = [  # (infId, seq, infSeq, page kind, local name, original file name)
    ("OA-12921", "46", "1", "F", "OA-12921_seq46.csv", "서울교통공사_역별 일별 시간대별 승하차인원_20251231.csv"),
    ("OA-12921", "44", "1", "F", "OA-12921_seq44.csv", "서울교통공사_역별 시간대별 승하차인원(24.1~24.12).csv"),
    ("OA-15572", "51", "3", "S", "OA-15572_seq51.zip", "서울시 상권분석서비스(추정매출-상권)_2025년.zip"),
    ("OA-15572", "50", "3", "S", "OA-15572_seq50.zip", "서울시 상권분석서비스(추정매출-상권)_2024년.zip"),
    ("OA-15560", "5", "3", "S", "OA-15560_seq5.zip", "서울시 상권분석서비스(영역-상권).zip"),
]
UNZIP = {  # zip -> (folder, base name for every member, keeping the extension)
    "OA-15572_seq51.zip": ("OA-15572_2025", "sales_2025"),
    "OA-15572_seq50.zip": ("OA-15572_2024", "sales_2024"),
    "OA-15560_seq5.zip": ("OA-15560", "area"),
}


def download(inf_id, seq, inf_seq, kind, name):
    dest = RAW / name
    if dest.exists() and dest.stat().st_size > 0:
        print("keep", dest.name)
        return
    data = urllib.parse.urlencode({"infId": inf_id, "seqNo": "", "seq": seq, "infSeq": inf_seq}).encode()
    req = urllib.request.Request(URL, data=data, headers={
        "User-Agent": "Mozilla/5.0",
        "Referer": f"https://data.seoul.go.kr/dataList/{inf_id}/{kind}/1/datasetView.do"})
    with urllib.request.urlopen(req, timeout=300) as r:
        dest.write_bytes(r.read())
    print("got", dest.name, dest.stat().st_size)


def unpack(zip_name, folder, base):
    out = RAW / folder
    out.mkdir(exist_ok=True)
    with zipfile.ZipFile(RAW / zip_name) as z:
        for m in z.infolist():
            ext = Path(m.filename).suffix  # members have cp437-mangled Korean names; keep only the extension
            target = out / f"{base}{ext}"
            if not target.exists():
                target.write_bytes(z.read(m))
            print("  ", target.relative_to(RAW))


def main():
    RAW.mkdir(exist_ok=True)
    for inf_id, seq, inf_seq, kind, name, _orig in FILES:
        download(inf_id, seq, inf_seq, kind, name)
    for zip_name, (folder, base) in UNZIP.items():
        unpack(zip_name, folder, base)


if __name__ == "__main__":
    main()
