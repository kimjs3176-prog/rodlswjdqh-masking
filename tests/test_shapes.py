"""엑셀의 도형·글상자: 글만 가려 결과 파일에 그대로 남는지."""
import io
import re
import zipfile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image
from PIL import Image as Pil

from pdf_masker.excel import mask_xlsx, scan_xlsx
from pdf_masker.masker import MaskOptions

OPTS = MaskOptions(ocr=False)
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
ROOT = ('<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
        f' xmlns:r="{R}" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main">')


def png(color="white"):
    out = io.BytesIO()
    Pil.new("RGB", (40, 30), color).save(out, "PNG")
    return out.getvalue()


def sp(n, *runs, attrs='macro="" textlink=""', name="상자", descr="", more="", fill="<a:noFill/>"):
    paras = "".join("<a:p>" + "".join(f"<a:r><a:t>{t}</a:t></a:r>" for t in p) + "</a:p>" for p in runs)
    return (f'<xdr:sp {attrs}><xdr:nvSpPr><xdr:cNvPr id="{n}" name="{name}" descr="{descr}">{more}</xdr:cNvPr><xdr:cNvSpPr txBox="1"/></xdr:nvSpPr>'
            f'<xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1800000" cy="600000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{fill}<a:ln><a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:ln></xdr:spPr>'
            f'<xdr:txBody><a:bodyPr/><a:lstStyle/>{paras or "<a:p/>"}</xdr:txBody></xdr:sp>')


def anchor(body, row=1):
    return (f"<xdr:twoCellAnchor><xdr:from><xdr:col>3</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{row}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>"
            f"<xdr:to><xdr:col>6</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{row + 3}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>{body}<xdr:clientData/></xdr:twoCellAnchor>")


def book(path, drawing, rels="", media=None, picture=False, prepare=None):
    """둘째 시트에 도형이 있는 통합 문서."""
    wb = Workbook()
    wb.active.title = "앞"
    ws = wb.create_sheet("명단")
    for row in (["성명", "연락처"], ["김가람", "010-1234-5678"]):
        ws.append(row)
    ws.add_image(Image(io.BytesIO(png("red"))), "A9")      # 그림 하나로 그리기 층을 만들어 두고 바꿔 끼운다
    if prepare:
        prepare(ws)
    raw = io.BytesIO()
    wb.save(raw)
    with zipfile.ZipFile(raw) as zin, zipfile.ZipFile(path, "w") as z:
        for i in zin.infolist():
            data = zin.read(i)
            if i.filename == "xl/drawings/drawing1.xml":
                own = re.search(r"<oneCellAnchor.*</oneCellAnchor>", data.decode(), re.S).group()
                own = own.replace("<oneCellAnchor", '<oneCellAnchor xmlns="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"', 1)
                data = (ROOT + (own if picture else "") + drawing + "</xdr:wsDr>").encode()
            if i.filename == "xl/drawings/_rels/drawing1.xml.rels":
                data = data.replace(b"</Relationships>", rels.encode() + b"</Relationships>")
            z.writestr(i, data)
        for name, data in (media or {}).items():
            z.writestr(name, data)
    return path


def run(tmp_path, *args, **kw):
    src = book(tmp_path / "a.xlsx", *args, **kw)
    r = mask_xlsx(src, tmp_path / "o.xlsx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.xlsx") as z:
        assert z.testzip() is None and len(z.namelist()) == len(set(z.namelist()))
        parts = {n: z.read(n) for n in z.namelist()}
    import xml.dom.minidom

    for name, data in parts.items():
        if name.endswith((".xml", ".rels")):
            xml.dom.minidom.parseString(data)
    load_workbook(tmp_path / "o.xlsx").close()
    drawn = "".join(d.decode() for n, d in parts.items() if re.match(r"xl/drawings/[^/]+\.xml$", n))
    return r, parts, drawn


def test_text_boxes_stay_and_are_masked(tmp_path):
    r, parts, drawn = run(tmp_path, anchor(sp(2, ["담당자: ", "이나", "래"], ["전화 010-2222-", "3333"])) + anchor(sp(3, ["결재란"]), 6))
    assert "결재란" in drawn and "이나" not in drawn and "2222" not in drawn and "담당자: " in drawn
    assert r.counts == {"name": 2, "mobile": 2} and r.remaining == 0 and not any("도형" in n for n in r.notes)
    sheet = parts["xl/worksheets/sheet2.xml"].decode()
    assert sheet.count("<drawing ") == 1 and b"drawing+xml" in parts["[Content_Types].xml"] and "<drawing" not in parts["xl/worksheets/sheet1.xml"].decode()
    assert scan_xlsx(tmp_path / "a.xlsx", OPTS).counts == r.counts and scan_xlsx(tmp_path / "o.xlsx", OPTS).findings == []


def test_beside_a_picture_and_before_later_parts(tmp_path):
    from openpyxl.comments import Comment
    from openpyxl.worksheet.table import Table

    def more(ws):
        ws["A2"].comment = Comment("메모", "나")
        ws.add_table(Table(displayName="t", ref="A1:B2"))

    r, parts, drawn = run(tmp_path, anchor(sp(2, ["안내"])), picture=True, prepare=more)
    assert "안내" in drawn and drawn.count("<xdr:sp ") == 1 and "pic>" in drawn and r.remaining == 0
    r, parts, drawn = run(tmp_path, anchor(sp(2, ["안내"])), prepare=more)
    sheet = parts["xl/worksheets/sheet2.xml"].decode()
    assert "안내" in drawn and sheet.index("<drawing ") < sheet.index("<legacyDrawing") < sheet.index("<tableParts")


def test_shape_showing_a_cell_follows_the_masked_cell(tmp_path):
    _, _, drawn = run(tmp_path, anchor(sp(2, ["김가", "람"], attrs='macro="" textlink="$A$2"')) + anchor(sp(3, ["김가람"], attrs="macro=\"\" textlink=\"'명단'!A2\""), 6) + anchor(sp(4, ["부서"], attrs='macro="" textlink="A99"'), 9))
    assert "김가" not in drawn and "람<" not in drawn and drawn.count("***") == 2 and "부서" in drawn


def test_alt_text_links_and_groups(tmp_path):
    rels = (f'<Relationship Id="rId8" Type="{R}/hyperlink" Target="mailto:garam@example.com" TargetMode="External"/>'
            f'<Relationship Id="rId9" Type="{R}/hyperlink" Target="https://example.com/a?b=1&amp;c=2" TargetMode="External"/>'
            f'<Relationship Id="rId7" Type="{R}/image" Target="../media/logo.gif"/>')
    link = '<a:hlinkClick xmlns:r="%s" r:id="%s"/>'
    fill = f'<a:blipFill xmlns:r="{R}"><a:blip r:embed="rId7"/></a:blipFill>'
    group = f'<xdr:grpSp><xdr:nvGrpSpPr><xdr:cNvPr id="9" name="묶음"/><xdr:cNvGrpSpPr/></xdr:nvGrpSpPr><xdr:grpSpPr/>{sp(5, ["010-2222-3333"])}{sp(6, ["도장"], fill=fill)}</xdr:grpSp>'
    r, parts, drawn = run(tmp_path, anchor(sp(2, ["가"], descr="연락처 010-2222-3333", more=link % (R, "rId8"))) + anchor(sp(3, ["나"], more=link % (R, "rId9")), 6) + anchor(group, 9), rels, {"xl/media/logo.gif": b"GIF89a"})
    every = b"".join(parts.values()).decode("utf-8", "replace")
    assert "2222" not in every and "garam@" not in every and "https://example.com/a?b=1&amp;c=2" in every
    assert "도장" in drawn and parts["xl/media/shape_logo.gif"] == b"GIF89a" and b'Extension="gif"' in parts["[Content_Types].xml"]
    assert r.remaining == 0


def test_what_cannot_be_copied_is_told(tmp_path):
    control = anchor(sp(2, ["확인"], more='<a:extLst><a:ext uri="{1}"><a14:compatExt spid="_x0000_s1025"/></a:ext></a:extLst>'))
    chart = anchor(f'<xdr:grpSp>{sp(4, ["묶음"])}<c:chart xmlns:c="c" xmlns:r="{R}" r:id="rId99"/></xdr:grpSp>', 6)
    both = f'<mc:AlternateContent><mc:Choice Requires="a14">{anchor(sp(7, ["새 010-2222-3333"]), 9)}</mc:Choice><mc:Fallback>{anchor(sp(7, ["옛 010-2222-3333"]), 9)}</mc:Fallback></mc:AlternateContent>'
    r, _, drawn = run(tmp_path, control + chart + both)
    assert [n for n in r.notes if "도형 2개는 결과 파일에 저장되지" in n] and "확인" not in drawn and "묶음" not in drawn
    assert "새 " in drawn and "옛 " in drawn and "2222" not in drawn and r.counts["mobile"] == 2


@pytest.mark.parametrize("sheet", ["", "빈 시트"])
def test_book_without_shapes_is_untouched(tmp_path, sheet):
    wb = Workbook()
    wb.active["A1"] = "품명"
    wb.save(tmp_path / "a.xlsx")
    assert mask_xlsx(tmp_path / "a.xlsx", tmp_path / "o.xlsx", OPTS).notes == []


def test_partly_styled_cells_keep_their_look(tmp_path):
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont

    red, bold = InlineFont(color="FFFF0000", sz=12), InlineFont(b=True)
    wb = Workbook()
    ws = wb.active
    ws["A1"] = CellRichText("연락처 ", TextBlock(red, "010-1234"), TextBlock(bold, "-5678"), " 끝")
    ws["A2"] = CellRichText(TextBlock(bold, " 주의 "), "사항")
    ws["A3"] = "성명"
    ws["B3"] = CellRichText(TextBlock(red, "김"), "가람")
    wb.save(tmp_path / "a.xlsx")
    r = mask_xlsx(tmp_path / "a.xlsx", tmp_path / "o.xlsx", OPTS)
    out = load_workbook(tmp_path / "o.xlsx", rich_text=True).active
    a1, a2, b3 = (out[c].value for c in ("A1", "A2", "B3"))
    assert [str(p) for p in a1] == ["연락처 ", "***-****", "-****", " 끝"] and a1[1].font.color.rgb == "FFFF0000" and a1[2].font.b
    assert [str(p) for p in a2] == [" 주의 ", "사항"] and a2[0].font.b
    assert [str(p) for p in b3] == ["*", "**"] and b3[0].font.color.rgb == "FFFF0000"
    assert r.counts == {"mobile": 1, "name": 1} and r.remaining == 0


def test_broken_drawing_leaves_a_clean_result(tmp_path, monkeypatch):
    from pdf_masker import shapes

    src = book(tmp_path / "a.xlsx", anchor(sp(2, ["연락처 010-2222-3333"])))
    monkeypatch.setattr(shapes, "_masked", lambda xml, *_: xml.replace("</a:p>", "", 1))      # 짝이 맞지 않는 글이 나왔을 때
    r = mask_xlsx(src, tmp_path / "o.xlsx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.xlsx") as z:
        assert not any(b"2222" in z.read(n) for n in z.namelist())
    assert any("도형" in n for n in r.notes) and r.remaining == 0


def test_shape_linked_through_formula_range_or_name(tmp_path):
    def more(ws):
        ws["E1"] = "=A2"
        ws["E2"] = '=A2&"님"'

    for link, text in (("$E$1", "김가람"), ("$E$2", "김가람님"), ("명단!$A$2:$B$2", "김가람"), ("person", "김가람")):
        _, parts, drawn = run(tmp_path, anchor(sp(2, [text], attrs=f'macro="" textlink="{link}"')), prepare=more)
        assert "김가람" not in b"".join(parts.values()).decode("utf-8", "replace") and "***" in drawn, link
    _, _, drawn = run(tmp_path, anchor(sp(2, ["합계"], attrs='macro="" textlink="$E$1"')), prepare=more)
    assert "합계" in drawn


def test_svg_and_odd_spellings_do_not_carry_text(tmp_path):
    svg = '<a:extLst><a:ext uri="{96DAC541-7B7A-43D3-8B79-37D633B846F1}"><asvg:svgBlip xmlns:asvg="http://schemas.microsoft.com/office/drawing/2016/SVG/main" r:embed="rId6"/></a:ext></a:extLst>'
    fill = f'<a:blipFill xmlns:r="{R}"><a:blip r:embed="rId7">{svg}</a:blip></a:blipFill>'
    rels = (f'<Relationship Id="rId7" Type="{R}/image" Target="../media/i.gif"/><Relationship Id="rId6" Type="{R}/image" Target="../media/i.svg"/>'
            f'<Relationship Id="rId8" Type="{R}/hyperlink" Target="mailto:garam@example.com" TargetMode="External"/>')
    over = sp(5, ["다"]).replace("<a:r><a:t>다", f'<a:r><a:rPr><a:hlinkMouseOver xmlns:r="{R}" r:id="rId8"/></a:rPr><a:t>다')
    r, parts, drawn = run(tmp_path, anchor(sp(2, ["가"], fill=fill)) + anchor(sp(3, ["나"]).replace('descr=""', "descr='010-2222-3333'"), 6)
                          + anchor(sp(4, ["<![CDATA[010-2222-3333]]>"]), 9) + anchor(over, 12), rels, {"xl/media/i.gif": b"GIF89a", "xl/media/i.svg": b"<svg><text>010-2222-3333</text></svg>"})
    every = b"".join(parts.values()).decode("utf-8", "replace")
    assert "2222" not in every and "garam@" not in every and "svgBlip" not in drawn and "xl/media/shape_i.gif" in parts and "xl/media/shape_i.svg" not in parts
    assert any("도형 2개는" in n for n in r.notes) and "다" in drawn


def test_default_namespace_drawing(tmp_path):
    src = book(tmp_path / "a.xlsx", anchor(sp(2, ["안내 010-2222-3333"])))
    with zipfile.ZipFile(src) as z:
        parts = [(i, z.read(i)) for i in z.infolist()]
    with zipfile.ZipFile(src, "w") as z:
        for i, data in parts:
            if i.filename == "xl/drawings/drawing1.xml":
                data = data.replace(b"xmlns:xdr=", b"xmlns=").replace(b"<xdr:", b"<").replace(b"</xdr:", b"</")
            z.writestr(i, data)
    r = mask_xlsx(src, tmp_path / "o.xlsx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.xlsx") as z:
        drawn = "".join(z.read(n).decode() for n in z.namelist() if re.match(r"xl/drawings/[^/]+\.xml$", n))
    import xml.etree.ElementTree as ET

    ns = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
    assert "2222" not in drawn and (any(e.tag == ns + "sp" for e in ET.fromstring(drawn).iter()) if drawn else any("도형" in n for n in r.notes))
