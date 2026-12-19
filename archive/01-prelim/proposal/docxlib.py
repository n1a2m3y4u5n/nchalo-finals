"""대회 서식(docx)을 그대로 두고 내용만 채우는 lxml 도우미.

서식 원본의 표 스타일(테두리 999999, 머리글 음영 e6eaf3, 셀 여백 90)과 글꼴(Arial Unicode MS)을 그대로 쓴다.
"""
from __future__ import annotations

import copy
import re
import shutil
import zipfile
from pathlib import Path

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
NS = {"w": W, "r": R}
FONT = "Arial Unicode MS"
NAVY = "1f2a5a"


def q(tag: str) -> str:
    p, t = tag.split(":")
    return "{%s}%s" % ({"w": W, "r": R, "wp": WP, "a": A, "pic": PIC}[p], t)


def el(tag: str, attrs: dict | None = None, children=()):
    e = etree.Element(q(tag))
    for k, v in (attrs or {}).items():
        e.set(q(k) if ":" in k else k, str(v))
    for c in children:
        if c is not None:
            e.append(c)
    return e


# ---------------------------------------------------------------- runs & paragraphs
# 본문(학술 문단)은 명조 계열, 표·각주는 서식 원래 글꼴(고딕 계열)을 쓴다.
SERIF_EA, SERIF_LAT = "Noto Serif KR", "Times New Roman"
FONTS = {"sans": (FONT, FONT), "serif": (SERIF_EA, SERIF_LAT)}


def run(text: str, b=False, i=False, color=None, sz=None, hl=None, sup=False, sub=False, u=False, font="sans"):
    ea, lat = FONTS[font]
    rpr = el("w:rPr")
    rpr.append(el("w:rFonts", {"w:ascii": lat, "w:cs": lat, "w:eastAsia": ea, "w:hAnsi": lat}))
    if b:
        rpr.append(el("w:b", {"w:val": "1"})); rpr.append(el("w:bCs", {"w:val": "1"}))
    if i:
        rpr.append(el("w:i", {"w:val": "1"})); rpr.append(el("w:iCs", {"w:val": "1"}))
    if color:
        rpr.append(el("w:color", {"w:val": color}))
    if sz:
        rpr.append(el("w:sz", {"w:val": int(round(sz * 2))})); rpr.append(el("w:szCs", {"w:val": int(round(sz * 2))}))
    if hl:
        rpr.append(el("w:highlight", {"w:val": hl}))
    if u:
        rpr.append(el("w:u", {"w:val": "single"}))
    if sup or sub:
        rpr.append(el("w:vertAlign", {"w:val": "superscript" if sup else "subscript"}))
    # 라틴 문자·숫자는 영어 규칙으로 줄을 나눠 3.50%·15분 같은 숫자가 중간에서 갈라지지 않게 한다
    rpr.append(el("w:lang", {"w:val": "en-US", "w:eastAsia": "ko-KR"}))
    r = el("w:r", children=[rpr])
    t = el("w:t"); t.text = text; t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    r.append(t)
    return r


NUMJOIN = re.compile(r"(?<=[0-9])(?=[0-9.,%])|(?<=[0-9][.,])(?=[0-9])")


def tab_run():
    return el("w:r", children=[el("w:tab")])


MARK = re.compile(r"(\*\*.+?\*\*|\[\[.+?\]\]|\^\^.+?\^\^|__.+?__|//.+?//)")


def runs(text: str, sz=None, color=None, b=False, font="sans"):
    """인라인 표기: **굵게**, [[직접 작성 칸]], ^^위첨자^^, __아래첨자__, //기울임(변수)//."""
    out = []
    for part in MARK.split(text):
        if not part:
            continue
        if part.startswith("**"):
            out.extend(runs(part[2:-2], sz=sz, color=color, b=True, font=font))
        elif part.startswith("[["):
            out.append(run(part[2:-2], sz=sz, color="7a4b00", hl="yellow", b=b, font="sans"))
        elif part.startswith("^^"):
            out.append(run(part[2:-2], sz=sz, color=color, sup=True, font=font, b=b))
        elif part.startswith("__"):
            out.append(run(part[2:-2], sz=sz, color=color, sub=True, font=font, b=b))
        elif part.startswith("//"):
            out.append(run(part[2:-2], sz=sz, color=color, i=True, font="serif", b=b))
        else:
            out.append(run(part, sz=sz, color=color, b=b, font=font))
    return out


def para(content, sz=10, color=None, b=False, align=None, before=0, after=0, line=250, exact=None,
         ind_left=0, hanging=0, first=0, keep_next=False, shade=None, font="sans", tabs=None):
    ppr = el("w:pPr")
    if keep_next:
        ppr.append(el("w:keepNext", {"w:val": "1"}))
    ppr.append(el("w:widowControl", {"w:val": "0"}))
    if shade:
        ppr.append(el("w:shd", {"w:val": "clear", "w:color": "auto", "w:fill": shade}))
    if tabs:
        tb = el("w:tabs")
        for kind, pos in tabs:
            tb.append(el("w:tab", {"w:val": kind, "w:pos": pos}))
        ppr.append(tb)
    ppr.append(el("w:wordWrap", {"w:val": "1"}))  # 숫자·영문 단어 중간에서 줄이 나뉘지 않게
    if exact:
        ppr.append(el("w:spacing", {"w:before": before, "w:after": after, "w:line": exact, "w:lineRule": "exact"}))
    else:
        ppr.append(el("w:spacing", {"w:before": before, "w:after": after, "w:line": line, "w:lineRule": "auto"}))
    if ind_left or hanging or first:
        attrs = {"w:left": ind_left}
        if hanging:
            attrs["w:hanging"] = hanging
        elif first:
            attrs["w:firstLine"] = first
        ppr.append(el("w:ind", attrs))
    if align:
        ppr.append(el("w:jc", {"w:val": align}))
    p = el("w:p", children=[ppr])
    items = runs(content, sz=sz, color=color, b=b, font=font) if isinstance(content, str) else content
    for r_ in items:
        p.append(r_)
    return p


BODY_FONT = "sans"   # 가독성: 본문도 서식의 고딕 계열로 통일


def prose(text, sz=9.3, exact=272, first=0, before=0, after=40, b=False, keep_next=False, color=None):
    """서술 문단: 양쪽 정렬, 고정 줄 간격."""
    return para(text, sz=sz, exact=exact, align="both", first=first, before=before, after=after, font=BODY_FONT, b=b,
                keep_next=keep_next, color=color)


def eq_line(label, expr, number, sz=9.0, width=9026, label_w=1750, before=10, after=10):
    """왼쪽 이름 + 수식 + 오른쪽 번호 한 줄."""
    items = [run(label, sz=sz - 0.6, color="333333")] + [tab_run()] + runs(expr, sz=sz, font="serif") +             [tab_run(), run(f"({number})", sz=sz, font="serif")]
    return para(items, exact=int(sz * 20 * 1.55), before=before, after=after,
                tabs=[("left", label_w), ("right", width)])


def equation(expr, number, sz=9.5, width=9026, before=40, after=40):
    """가운데 수식 + 오른쪽 번호 (1). expr은 runs 표기(//변수//, __아래__, ^^위^^)."""
    p = para([tab_run()] + runs(expr, sz=sz, font="serif") + [tab_run(), run(f"({number})", sz=sz, font="serif")],
             exact=int(sz * 20 * 1.6), before=before, after=after, tabs=[("center", width // 2), ("right", width)])
    return p


def bullet(text, sz=10, mark="·", level=0, color=None, after=0, font="sans", exact=None):
    left = 220 + level * 220
    return para(f"{mark} " + text if mark else text, sz=sz, color=color, ind_left=left, hanging=200, after=after,
                font=font, exact=exact, align="both" if font == "serif" else None)


def note(text, sz=8, color="555555", before=30, after=0):
    return para(text, sz=sz, color=color, before=before, after=after, line=235)


def caption(text, sz=8.5, before=40, after=60, keep_next=False):
    """그림·표 번호 캡션: '그림 1.' 굵게 + 설명."""
    head, _, rest = text.partition(". ")
    items = [run(head + ". ", b=True, sz=sz, font=BODY_FONT)] + runs(rest, sz=sz, font=BODY_FONT)
    return para(items, before=before, after=after, exact=int(sz * 20 * 1.45), align="both", keep_next=keep_next)


# ---------------------------------------------------------------- body navigation
class Doc:
    def __init__(self, unpacked: Path):
        self.dir = Path(unpacked)
        self.path = self.dir / "word" / "document.xml"
        self.tree = etree.parse(str(self.path))
        self.body = self.tree.getroot().find("w:body", NS)

    @staticmethod
    def text(e) -> str:
        return "".join(e.itertext())

    def elements(self):
        return [e for e in self.body if etree.QName(e).localname in ("p", "tbl")]

    def find_p(self, startswith: str):
        for e in self.body:
            if etree.QName(e).localname == "p" and self.text(e).strip().startswith(startswith):
                return e
        raise KeyError(startswith)

    def next_tbl(self, after):
        e = after.getnext()
        while e is not None and etree.QName(e).localname != "tbl":
            e = e.getnext()
        if e is None:
            raise KeyError("no table after " + self.text(after)[:30])
        return e

    def remove_guides(self):
        """파란 안내문(0000ff)과 회색 빈 줄(777777)을 지운다. 표 안 파란 예시 글자는 셀을 채울 때 덮어쓴다."""
        for e in list(self.body):
            if etree.QName(e).localname != "p":
                continue
            cols = {c.get(q("w:val")).lower() for c in e.iter(q("w:color"))}
            t = self.text(e).strip()
            if "0000ff" in cols:
                self.body.remove(e)
            elif not t and not list(e.iter(q("w:drawing"))) and not list(e.iter(q("w:br"))):
                st = e.find("w:pPr/w:pStyle", NS)
                # 빈 Heading2(간격용)·빈 문단 정리
                self.body.remove(e)

    def set_heading_text(self, startswith: str, new: str):
        p = self.find_p(startswith)
        ts = list(p.iter(q("w:t")))
        ts[0].text = new
        for t in ts[1:]:
            t.text = ""

    def save(self):
        self.tree.write(str(self.path), xml_declaration=True, encoding="UTF-8", standalone=True)


# ---------------------------------------------------------------- tables
def rows(tbl):
    return tbl.findall("w:tr", NS)


def cells(tr):
    return tr.findall("w:tc", NS)


def set_cell(tc, paragraphs, shade=None, valign=None):
    for p in tc.findall("w:p", NS):
        tc.remove(p)
    for t in tc.findall("w:tbl", NS):
        tc.remove(t)
    tcpr = tc.find("w:tcPr", NS)
    if shade is not None and tcpr is not None:
        shd = tcpr.find("w:shd", NS)
        if shd is not None:
            shd.set(q("w:fill"), shade)
    if valign and tcpr is not None:
        va = tcpr.find("w:vAlign", NS)
        if va is not None:
            va.set(q("w:val"), valign)
    if isinstance(paragraphs, (str,)):
        paragraphs = [para(paragraphs)]
    for p in paragraphs:
        tc.append(p)
    if not paragraphs:
        tc.append(para(""))


def ensure_rows(tbl, n_body: int):
    """머리글 1행 + 본문 n_body행이 되도록 마지막 본문 행을 복제하거나 지운다."""
    rs = rows(tbl)
    body = rs[1:]
    while len(body) < n_body:
        new = copy.deepcopy(body[-1]); body[-1].addnext(new); body.append(new)
    while len(body) > n_body:
        tbl.remove(body.pop())
    return rows(tbl)


def set_grid(tbl, widths):
    grid = tbl.find("w:tblGrid", NS)
    for g in list(grid):
        grid.remove(g)
    for w_ in widths:
        grid.append(el("w:gridCol", {"w:w": w_}))
    for tr in rows(tbl):
        for tc, w_ in zip(cells(tr), widths):
            tcpr = tc.find("w:tcPr", NS)
            tw = tcpr.find("w:tcW", NS)
            if tw is None:
                tw = el("w:tcW"); tcpr.insert(0, tw)
            tw.set(q("w:w"), str(w_)); tw.set(q("w:type"), "dxa")


def tighten(tbl, tb=28, lr=75):
    """셀 위아래 여백을 줄인다(서식 기본 90). 표 모양은 그대로."""
    for m in tbl.iter(q("w:tcMar")):
        for side in m:
            name = etree.QName(side).localname
            side.set(q("w:w"), str(tb if name in ("top", "bottom") else lr))


def fill_table(tbl, header, body_rows, widths=None, hsz=9.5, bsz=9.5, first_col_bold=True, first_col_shade=None, tight=True):
    """header: list[str] 또는 None(유지). body_rows: list[list[cell]] — cell은 str 또는 paragraph 목록."""
    if tight:
        tighten(tbl)
    for cs in tbl.iter(q("w:cantSplit")):
        cs.set(q("w:val"), "1")  # 행이 쪽 경계에서 갈라지지 않게
    for th in tbl.iter(q("w:tblHeader")):
        th.set(q("w:val"), "0")  # 머리글 반복 끔(LibreOffice가 제목·표 전체를 한 덩어리로 다음 쪽에 미는 현상 방지)
    rs = ensure_rows(tbl, len(body_rows))
    if header:
        for tc, h in zip(cells(rs[0]), header):
            set_cell(tc, [para(h, sz=hsz, b=True, align="center")])
    for tr, row in zip(rs[1:], body_rows):
        for j, (tc, val) in enumerate(zip(cells(tr), row)):
            if isinstance(val, str):
                ps = [para(line, sz=bsz, b=(first_col_bold and j == 0)) for line in val.split("\n")]
            else:
                ps = val
            set_cell(tc, ps, shade=(first_col_shade if j == 0 and first_col_shade else None))
    if widths:
        set_grid(tbl, widths)
    return tbl


def clone_table(template_tbl, n_cols: int, widths, header, body_rows, **kw):
    """서식 표를 복제해 열 수를 맞춘 새 표를 만든다."""
    t = copy.deepcopy(template_tbl)
    for tr in rows(t):
        cs = cells(tr)
        while len(cs) < n_cols:
            new = copy.deepcopy(cs[-1]); cs[-1].addnext(new); cs.append(new)
        while len(cs) > n_cols:
            tr.remove(cs.pop())
    tblw = t.find("w:tblPr/w:tblW", NS)
    if tblw is not None:
        tblw.set(q("w:w"), str(sum(widths)))
    return fill_table(t, header, body_rows, widths=widths, **kw)


# ---------------------------------------------------------------- images
def add_image(doc: Doc, png: Path, width_cm: float, name="image1.png", rid="rIdImg1"):
    from PIL import Image
    media = doc.dir / "word" / "media"; media.mkdir(exist_ok=True)
    shutil.copy(png, media / name)
    rels = doc.dir / "word" / "_rels" / "document.xml.rels"
    s = rels.read_text(encoding="utf-8")
    if rid not in s:
        s = s.replace("</Relationships>",
                      f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{name}"/></Relationships>')
        rels.write_text(s, encoding="utf-8")
    ct = doc.dir / "[Content_Types].xml"
    c = ct.read_text(encoding="utf-8")
    if 'Extension="png"' not in c:
        c = c.replace("<Types ", "<Types ", 1).replace("</Types>", '<Default Extension="png" ContentType="image/png"/></Types>')
        ct.write_text(c, encoding="utf-8")
    w, h = Image.open(png).size
    cx = int(width_cm * 360000); cy = int(cx * h / w)
    xml = f'''<w:r xmlns:w="{W}" xmlns:wp="{WP}" xmlns:a="{A}" xmlns:pic="{PIC}" xmlns:r="{R}"><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{abs(hash(name)) % 10000 + 100}" name="{name}"/><wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="{name}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'''
    r_ = etree.fromstring(xml)
    p = para("", align="center")
    p.append(r_)
    return p


# ---------------------------------------------------------------- pack
def unpack(src: Path, dst: Path):
    if dst.exists():
        shutil.rmtree(dst)
    zipfile.ZipFile(src).extractall(dst)


def pack(src_dir: Path, out: Path):
    if out.exists():
        out.unlink()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        ct = src_dir / "[Content_Types].xml"
        z.write(ct, "[Content_Types].xml")
        for f in sorted(src_dir.rglob("*")):
            if f.is_file() and f.name != "[Content_Types].xml":
                z.write(f, f.relative_to(src_dir).as_posix())
