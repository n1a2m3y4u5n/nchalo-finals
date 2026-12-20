"""예선 기획안 docx 생성(학술 문체판): 대회 서식을 그대로 쓰고 내용만 채운다.

실행: python -P docs/proposal/build_proposal.py
입력: docs/proposal/template.docx (대회 서식 사본), docs/proposal/fig/*.png, content.py
출력: docs/proposal/out/N차로_예선기획안.docx
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from docxlib import (Doc, NAVY, add_image, bullet, caption, cells, clone_table, el, eq_line, equation, fill_table, note,  # noqa: E402
                     pack, para, prose, rows, run, runs, set_cell, unpack)
from content import C  # noqa: E402
from docxlib import tab_run  # noqa: E402


def float_over(inline_run, x_emu, y_emu):
    """인라인 그림 런을 글자 위에 겹쳐 뜨는 그림(wrapNone)으로 바꾼다. 위치는 칸(column)·문단 기준 EMU."""
    from lxml import etree
    WPNS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
    inl = inline_run.find(".//{%s}inline" % WPNS)
    ext = inl.find("{%s}extent" % WPNS)
    anchor = etree.SubElement(inl.getparent(), "{%s}anchor" % WPNS)
    for k, v in (("distT", "0"), ("distB", "0"), ("distL", "0"), ("distR", "0"), ("simplePos", "0"), ("relativeHeight", "251659264"),
                 ("behindDoc", "0"), ("locked", "0"), ("layoutInCell", "1"), ("allowOverlap", "1")):
        anchor.set(k, v)
    etree.SubElement(anchor, "{%s}simplePos" % WPNS, x="0", y="0")
    ph = etree.SubElement(anchor, "{%s}positionH" % WPNS, relativeFrom="column")
    etree.SubElement(ph, "{%s}posOffset" % WPNS).text = str(x_emu)
    pv = etree.SubElement(anchor, "{%s}positionV" % WPNS, relativeFrom="paragraph")
    etree.SubElement(pv, "{%s}posOffset" % WPNS).text = str(y_emu)
    anchor.append(ext)
    etree.SubElement(anchor, "{%s}effectExtent" % WPNS, l="0", t="0", r="0", b="0")
    etree.SubElement(anchor, "{%s}wrapNone" % WPNS)
    for tag in ("docPr", "cNvGraphicFramePr"):
        el_ = inl.find("{%s}%s" % (WPNS, tag))
        if el_ is not None:
            anchor.append(el_)
    anchor.append(inl.find("{http://schemas.openxmlformats.org/drawingml/2006/main}graphic"))
    inl.getparent().remove(inl)
    return inline_run

SRC = HERE / "template.docx"
WORK = HERE / "out" / "_unpacked"
OUT = HERE / "out" / "N차로_예선기획안.docx"

TB = 8.5      # 표 본문
TBX = 205     # 표 줄 간격(고정, 1/20pt)
SN = 7.8      # 각주


def tcell(v, sz=TB):
    """표 셀: 문자열 또는 문자열 목록. '> '로 시작하면 회색 작은 각주."""
    lines = v if isinstance(v, list) else v.split("\n")
    out = []
    for ln in lines:
        if ln.startswith("> "):
            out.append(para(ln[2:], sz=SN - 0.3, color="555555", exact=int((SN - 0.3) * 20 * 1.35), before=20))
        else:
            out.append(para(ln, sz=sz, exact=TBX))
    return out


def notes(lines):
    return [para(x[2:] if x.startswith("> ") else x, sz=SN, color="555555", exact=int(SN * 20 * 1.4), before=30,
                 align="both") for x in lines]


def box(tbl, paragraphs, split=False):
    set_cell(rows(tbl)[0].findall("{*}tc")[0], paragraphs)
    for cs in tbl.iter("{*}cantSplit"):  # 작은 상자는 두 쪽으로 갈라지지 않게, 큰 상자는 허용
        cs.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val", "0" if split else "1")


def insert_after(anchor, items):
    for it in items:
        anchor.addnext(it)
        anchor = it
    return anchor


def sub(text):
    """절 안의 소제목(가. 나. 다.): 별도 줄, 굵게, 다음 문단과 붙인다."""
    return para(text, sz=9.6, b=True, color="1f2328", before=90, after=30, keep_next=True)


def keep(p_):
    ppr = p_.find("{*}pPr")
    ppr.insert(0, el("w:keepNext", {"w:val": "1"}))
    return p_


def compact_rows(tbl, mar=40):
    """서식 표의 칸 여백과 문단 앞뒤 간격을 줄이고 세로 가운데 정렬한다(내용은 그대로)."""
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    for tc in tbl.iter(W + "tc"):
        for side in ("top", "bottom"):
            m = tc.find(f"{W}tcPr/{W}tcMar/{W}{side}")
            if m is not None:
                m.set(W + "w", str(mar))
        va = tc.find(f"{W}tcPr/{W}vAlign")
        if va is not None:
            va.set(W + "val", "center")
        for sp in tc.iter(W + "spacing"):
            sp.set(W + "before", "0"); sp.set(W + "after", "0")


def main():
    unpack(SRC, WORK)
    d = Doc(WORK)
    for tb in list(d.body):
        if tb.tag.endswith("}tbl") and "평가 내용" in Doc.text(tb):
            d.body.remove(tb)
    d.remove_guides()
    W_ = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    for p_ in d.body.iter("{*}p"):
        st = p_.find("{*}pPr/{*}pStyle"); sp = p_.find("{*}pPr/{*}spacing")
        if st is None or sp is None:
            continue
        if st.get(W_ + "val") == "Heading2":
            sp.set(W_ + "before", "250"); sp.set(W_ + "after", "100")
        elif st.get(W_ + "val") == "Heading3":
            sp.set(W_ + "before", "140"); sp.set(W_ + "after", "60")

    d.set_heading_text("예선 기획안", "예선 기획안 · " + C["service_name_short"])

    # 1. 팀 정보
    t = d.next_tbl(d.find_p("1. 팀 정보"))
    r = rows(t)
    for i, key in enumerate(["team_name", "service_name", "topic", "team_size"], start=1):
        set_cell(cells(r[i])[1], [para(C[key], sz=10)])
    t2 = t.getnext()
    while t2 is not None and t2.tag != t.tag:
        t2 = t2.getnext()
    for i, tr in enumerate(rows(t2)[1:]):
        if i >= len(C["members"]):   # 쓰지 않는 팀원 줄은 지워 공간을 확보한다
            tr.getparent().remove(tr)
            continue
        for tc, v in zip(cells(tr)[1:], C["members"][i]):
            set_cell(tc, [para(v, sz=9.5, align="center" if v in ("☐", "☑", "가능") else None)])
    compact_rows(t, 35)
    compact_rows(t2, 35)

    # 2. 아이디어 개요
    box(d.next_tbl(d.find_p("한 줄 소개")), [para(C["one_liner"], sz=11, b=True, color=NAVY)])
    box(d.next_tbl(d.find_p("서비스 요약")), [prose(C["summary"], after=0)])
    img = add_image(d, HERE / "fig" / "fig_hero.png", width_cm=15.4)
    box(d.next_tbl(d.find_p("대표 이미지")), [img, caption(C["fig1_caption"], before=20, after=0)])
    d.set_heading_text("대표 이미지", "대표 이미지")

    # 3. 문제 정의
    pr = [prose(x, after=30) for x in C["problem"] if not x.startswith("> ")] + notes([x for x in C["problem"] if x.startswith("> ")])
    box(d.next_tbl(d.find_p("3-1.")), pr)
    fill_table(d.next_tbl(d.find_p("3-2.")), None, [[tcell(a), tcell(b)] for a, b in C["policy"]], widths=[2100, 7260])

    # 4. 서비스 내용: 새 쪽에서 시작(4-1 표 머리글이 앞 쪽 끝에 홀로 남지 않게)
    h4 = d.find_p("4. 서비스 내용")
    blk = [prose(C["structure_intro"], before=20, after=10)]
    for h_, x in C["structure"]:
        blk += [sub(h_), prose(x, after=10)]
    insert_after(h4, blk)
    t41 = d.next_tbl(d.find_p("4-1."))
    fill_table(t41, None, [[tcell(a), tcell(b)] for a, b in C["target"]], widths=[1700, 7660])
    for p_ in rows(t41)[0].iter("{*}p"):   # 머리글 행이 앞 쪽 끝에 홀로 남지 않게
        keep(p_)
    insert_after(t41, [prose(C["merchant_ops"], before=80, after=0)])
    insert_after(d.find_p("4-2."), [prose(C["scenario"][0], after=40)] +
                 [para(x, sz=9.2, exact=266, ind_left=330, hanging=330, align="both", after=20) for x in C["scenario"][1:]])
    fill_table(d.next_tbl(d.find_p("4-3.")), None, [[tcell(a), tcell(b), tcell(c)] for a, b, c in C["features"]],
               widths=[1850, 4710, 2800])
    box(d.next_tbl(d.find_p("4-4.")), [prose(C["diff"], after=0)])

    # 4-5. 핵심 알고리즘·모델과 검증 실험 (서식 밖 추가 절)
    diff_tbl = d.next_tbl(d.find_p("4-4."))
    h45 = copy.deepcopy(d.find_p("4-4."))
    for bm in list(h45.iter("{*}bookmarkStart")) + list(h45.iter("{*}bookmarkEnd")):
        bm.getparent().remove(bm)
    ts = list(h45.iter("{*}t"))
    ts[0].text = "4-5. 핵심 알고리즘·모델과 검증 실험"
    for x in ts[1:]:
        x.text = ""
    diff_tbl.addnext(h45)
    items = [prose(C["tech_intro"], after=20)]
    fig2 = add_image(d, HERE / "fig" / "fig_experiments.png", width_cm=15.0, name="image2.png", rid="rIdImg2")
    fig2.find("{*}pPr").insert(0, el("w:keepNext", {"w:val": "1"}))
    for head, blocks in C["tech45"]:
        items.append(sub(head))
        for blk in blocks:
            if blk[0] == "p":
                items.append(prose(blk[1], after=20))
            else:
                items.append(eq_line(blk[1], blk[2], blk[3], sz=8.8, label_w=1500, before=20, after=20))
        if head.startswith("라."):
            items += [fig2, caption(C["fig2_caption"], before=20, after=40)]
    if C["limits"]:
        items.append(prose(C["limits"], before=20, after=0))
    insert_after(h45, items)

    # 5. 데이터
    dt = d.next_tbl(d.find_p("5. 서울 열린데이터"))
    fill_table(dt, None, [[tcell(a, 8.3), tcell(b, 8.3), tcell(c, 8.3), tcell(e, 8.3)] for a, b, c, e in C["data"]],
               widths=C.get("data_widths", [3300, 1500, 1100, 3460]), bsz=8.3)
    if C.get("data_header_src"):   # 대회 규칙(사전 수집 데이터의 출처와 수집 기간)에 맞춰 출처 열 머리글을 바꾼다
        ts_ = [x for x in cells(rows(dt)[0])[1].iter("{*}t")]
        ts_[0].text = C["data_header_src"]
        for x in ts_[1:]:
            x.text = ""
    insert_after(dt, notes(C["data_after"]))

    # 6. 구현
    st61 = d.next_tbl(d.find_p("6-1."))
    fill_table(st61, None, [[tcell(a), tcell(b)] for a, b in C["stack"]], widths=[1700, 7660])
    for p_ in rows(st61)[0].iter("{*}p"):   # 머리글 행이 쪽 끝에 홀로 남지 않게
        keep(p_)
    fill_table(d.next_tbl(d.find_p("6-2.")), None, [[tcell(a), tcell(b)] for a, b in C["mvp"]], widths=[1700, 7660])

    # 7. 사업화
    nested = clone_table(d.next_tbl(d.find_p("4-3.")), 5, C.get("biz_table_widths", [2700, 3350, 650, 650, 1610]),
                         ["고객 (구매 대상)", "단가 (벤치마크)", "TAM", "SAM", "SOM 1→3년차"],
                         [[tcell(x, 8.2) for x in r_] for r_ in C["biz_table"]], hsz=8.3, bsz=8.2)
    figb = add_image(d, HERE / "fig" / "fig_business.png", width_cm=10.6, name="image3.png", rid="rIdImg3")
    ppr_ = figb.find("{*}pPr")
    sp_ = ppr_.find("{*}spacing")
    if sp_ is None:
        sp_ = el("w:spacing"); ppr_.append(sp_)
    sp_.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}before", "80")
    # 7-1 상자는 글만 담고(쪽 경계에서 나뉠 수 있게), 그림 3과 표 1은 상자 바로 뒤에 둔다.
    # 안쪽 표가 든 한 칸짜리 표는 LibreOffice가 쪽 사이에서 나누지 못해 통째로 다음 쪽으로 밀렸다.
    h7 = d.find_p("7. 사업화")   # 7장 제목이 앞 쪽 끝에 홀로 남지 않게 새 쪽에서 시작
    ppr7 = h7.find("{*}pPr")   # 스키마 순서: pStyle, keepNext, keepLines, pageBreakBefore, ...
    after = [x for x in ppr7 if x.tag.split("}")[1] in ("pStyle", "keepNext", "keepLines")]
    if C.get("ch7_new_page"):
        ppr7.insert(ppr7.index(after[-1]) + 1 if after else 0, el("w:pageBreakBefore", {"w:val": "1"}))
    h71 = d.find_p("7-1.")
    ppr = h71.find("{*}pPr")   # 제목이 상자 전체와 같은 쪽에 있으려다 7장 전체가 다음 쪽으로 밀리는 것을 막는다
    for kn in ppr.findall("{*}keepNext"):
        ppr.remove(kn)
    ppr.insert(1, el("w:keepNext", {"w:val": "0"}))
    b71 = d.next_tbl(h71)
    # 한 칸짜리 상자는 쪽 사이에서 나뉘지 않으므로, 겉모양은 하나의 상자로 두고 가·나·다를 행으로 나눈다(행 사이에서 쪽이 넘어간다).
    box(b71, [sub(C["sub_71"][0]), prose(C["biz_intro"], after=0)], split=True)
    r0 = rows(b71)[0]
    W_ = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    for k_, (h_, body_) in enumerate(((C["sub_71"][1], C["unit_econ"]), (C["sub_71"][2], C["funding"]))):
        nr = copy.deepcopy(r0)
        b71.append(nr)
        set_cell(cells(nr)[0], [sub(h_), prose(body_, after=0)])
    trs = rows(b71)
    ih = b71.find(f"{W_}tblPr/{W_}tblBorders/{W_}insideH")
    if ih is not None:
        ih.set(W_ + "val", "nil")
    for p_ in b71.iter(W_ + "p"):   # 상자 안 소제목의 '다음 문단과 붙이기'를 끈다(표 전체가 다음 쪽으로 밀리는 원인)
        kn = p_.find(f"{W_}pPr/{W_}keepNext")
        if kn is not None:
            kn.set(W_ + "val", "0")
    for i_, tr in enumerate(trs):   # 행 사이 가로줄 없애기(바깥 테두리만 남김)
        for tc in tr.iter(W_ + "tc"):
            bd = tc.find(f"{W_}tcPr/{W_}tcBorders")
            if bd is None:
                continue
            for side, cond in (("top", i_ > 0), ("bottom", i_ < len(trs) - 1)):
                e_ = bd.find(W_ + side)
                if cond and e_ is not None:
                    e_.set(W_ + "val", "nil")
            for side in ("top", "bottom"):   # 행 사이 칸 여백 줄이기
                m_ = tc.find(f"{W_}tcPr/{W_}tcMar/{W_}{side}")
                if m_ is not None and ((side == "top" and i_ > 0) or (side == "bottom" and i_ < len(trs) - 1)):
                    m_.set(W_ + "w", "20")
    # 그림 3과 표 1을 상자 앞(7-1 제목 바로 뒤)에 두어, 나뉠 수 있는 상자가 쪽 끝을 채우게 한다
    head7 = [figb, caption(C["biz_fig_caption"], before=10, after=60)] if C.get("biz_fig", True) else []
    tail7 = []
    if C.get("unit_table"):   # 운영 밤 1회 손익 표(그림 3 대신)
        ut = clone_table(d.next_tbl(d.find_p("4-3.")), 3, C.get("unit_table_widths", [4400, 2280, 2280]), C["unit_table_head"],
                         [[tcell(x, 8.2) for x in r_] for r_ in C["unit_table"]], hsz=8.3, bsz=8.2)
        for p_ in rows(ut)[0].iter("{*}p"):
            keep(p_)
        tail7 = [caption(C["table3_caption"], before=60, after=30, keep_next=True), ut]
    insert_after(h71, head7 + [caption(C["table2_caption"], before=20 if head7 else 60, after=30, keep_next=True), nested]
                 + notes(C["biz_after"]) + tail7 + [para([], before=0, after=40)])
    pt = d.next_tbl(d.find_p("7-2."))
    fill_table(pt, None, [[tcell(a), tcell(b), tcell(c)] for a, b, c in C["poc"]], widths=C.get("poc_widths", [2050, 5110, 2200]))
    for p_ in rows(pt)[0].iter("{*}p"):   # 머리글 행이 앞 쪽 끝에 홀로 남지 않게
        keep(p_)
    insert_after(pt, notes(C["poc_after"]))
    box(d.next_tbl(d.find_p("7-3.")), [prose(C["scale"], after=0)])

    # 8. 시범 운영
    pt = d.next_tbl(d.find_p("8. 시범 운영"))
    fill_table(pt, None, [[tcell(a), tcell(b)] for a, b in C["pilot"]], widths=[1700, 7660])
    insert_after(pt, [sub(C["sub_8"][0]), prose(C["pilot_design"], after=60)])
    kt = d.next_tbl(pt)
    fill_table(kt, None, [[tcell(a), tcell(b), tcell(c)] for a, b, c in C["kpi"]], widths=[2700, 4160, 2500])
    for p_ in rows(kt)[0].iter("{*}p"):   # 머리글 행이 앞 쪽 끝에 홀로 남지 않게
        keep(p_)
    insert_after(kt, [sub(C["sub_8"][2]), prose(C["risk_text"], after=20), sub(C["sub_8"][3]), prose(C["law_text"], after=0)])

    # 9. 정책 제안 + 참고문헌
    pf = d.next_tbl(d.find_p("9. 정책"))
    fill_table(pf, None, [[tcell(a, 8.3), tcell(b, 8.3), tcell(c, 8.3), tcell(e, 8.3)] for a, b, c, e in C["policy_fix"]],
               widths=C.get("policy_fix_widths", [2100, 2800, 2600, 1860]), bsz=8.3)
    refs = [para("참고문헌", sz=8.8, b=True, color=NAVY, before=100, after=20, keep_next=True)]
    refs += [para(x, sz=7.3, exact=int(7.3 * 20 * 1.4), align="both", color="333333", after=20) for x in C["refs"]]
    insert_after(pf, refs)

    # 10. 서약
    h10 = d.find_p("10. 확인")
    node = h10.getnext()   # 확인 사항 체크박스를 모두 체크
    while node is not None and not node.tag.endswith("}tbl"):
        for t_ in node.iter("{*}t"):
            if t_.text and "☐" in t_.text:
                t_.text = t_.text.replace("☐", C.get("check_mark", "☑"))
        node = node.getnext()
    st = d.next_tbl(h10)
    r = rows(st)
    set_cell(cells(r[0])[1], [para(C["sign_date"], sz=10)])
    set_cell(cells(r[1])[1], [para(C["team_name"], sz=10)])
    sig = HERE / "fig" / "_private" / "signature.png"   # 대표자 서명(저장소에 올리지 않음)
    if sig.exists():
        from PIL import Image as _I
        sw, sh = _I.open(sig).size
        hcm = 1.1
        p_sig = add_image(d, sig, width_cm=hcm * sw / sh, name="signature.png", rid="rIdSig")
        anchor = float_over(p_sig.findall("{*}r")[-1], x_emu=int(5200 * 635 + 0.47 * 360000 - hcm * sw / sh * 360000 / 2),
                            y_emu=int(0.21 * 360000 - hcm * 360000 / 2))
        set_cell(cells(r[2])[1], [para([run(C["sign_rep"], sz=10), tab_run(), run("(서명)", sz=10), anchor], tabs=[("left", 5200)])])
    else:
        set_cell(cells(r[2])[1], [para(C["sign_rep"] + "                                         (서명)", sz=10)])

    if C.get("nobreak_units"):   # 숫자와 바로 뒤 한글 단위(원·명·년차 등)가 줄 사이에서 갈리지 않게 단어 결합 문자(U+2060)를 넣는다
        import re as _re
        for t_ in d.body.iter("{*}t"):
            if t_.text:
                t_.text = _re.sub(r"(?<=\d)(?=[가-힣])", "⁠", t_.text)
    d.save()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pack(WORK, OUT)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
