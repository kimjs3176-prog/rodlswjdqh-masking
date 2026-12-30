# SPDX-License-Identifier: AGPL-3.0-or-later
"""전체 점검에서 고친 것: '남은 것 0' 이라면서 파일에 남아 있던 개인정보. 모두 지어낸 값이다."""

import io
import re
import zipfile

import openpyxl
import pymupdf
import pytest
from PIL import Image

from pdf_masker import ocr
from pdf_masker.masker import MaskOptions, mask_file, scan_file
from pdf_masker.patterns import find_pii
from worknote import bindpdf, imageedit, preview

RRN, MOBILE = "900101-1234567", "010-1234-5678"


def kinds(text, prev=None):
    return [m.kind for m in find_pii(text, prev=prev)]


@pytest.mark.parametrize("text, kind", [
    ("성    명 : 홍길동", "name"), ("성명(한글) : 홍길동", "name"), ("신청인(대표자): 홍길동", "name"), ("주    소 : 강남구 테헤란로 152", "address"),
    ("생년월일 : 1990.  1.  1.", "birth"), (f"접수번호:\n{MOBILE}", "mobile"), (f"문서번호 :\n{RRN}", "rrn"),
    ("계좌번호: 11012345678901", "account"), ("카드번호 1234567890123456", "card")])
def test_labels_as_written_on_forms(text, kind):
    assert kinds(text) == [kind]


@pytest.mark.parametrize("prev", ["성    명", "성명(한글)", "① 성명", "1. 성명", "신청인(대표자)"])
def test_label_cells(prev):
    assert kinds("홍길동", prev) == ["name"]


def test_not_personal():
    for text in ("담당자(홍길동) 연락 바람", "접수번호: 2024-01-123456", "접수번호\n2024-01-123456", "출원번호 10-2023-0012345", "문서번호 1234567890123"):
        assert kinds(text) == [], text


def test_hwpx_preview_text(tmp_path):
    rows = [["연번", "성명", "부서", "생년월일"], ["1", "홍길동", "총무과", "1990.01.01"], ["2", "김가람", "기획과", "1985.03.04"]]
    ns = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section"'
    cell = lambda x, y, t: (f'<hp:tc><hp:subList><hp:p><hp:run><hp:t>{t}</hp:t></hp:run></hp:p></hp:subList><hp:cellAddr colAddr="{x}" rowAddr="{y}"/>'      # noqa: E731
                            '<hp:cellSpan colSpan="1" rowSpan="1"/></hp:tc>')
    table = "".join("<hp:tr>" + "".join(cell(x, y, t) for x, t in enumerate(r)) + "</hp:tr>" for y, r in enumerate(rows))
    src, dst = tmp_path / "명단.hwpx", tmp_path / "out.hwpx"
    lines = ["".join(f"<{t}>" for t in r) for r in rows] + ["<합친 칸><김가람>"]
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("Preview/PrvText.txt", "\r\n".join(lines))      # 본문보다 먼저 와도
        z.writestr("Contents/section0.xml", f"<hs:sec {ns}><hp:p><hp:run><hp:tbl>{table}</hp:tbl></hp:run></hp:p></hs:sec>")
    assert mask_file(src, dst).remaining == 0
    text = zipfile.ZipFile(dst).read("Preview/PrvText.txt").decode()
    assert not re.search("홍길동|김가람|1990|1985", text) and "<총무과>" in text and "<연번><성명>" in text


@pytest.mark.parametrize("media, crop", [((0, 0, 595, 842), "[0 0 595.32 842.04]"), ((20, 20, 595, 842), "[100 100 500 700]"), ((0, 0, 595, 842), "[100 100 500 700]")])
def test_pdf_page_boxes(tmp_path, media, crop):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((250, 250), f"in {MOBILE}")
    page.insert_text((25, 40), "out 010-9999-8888")
    doc.xref_set_key(page.xref, "MediaBox", "[%d %d %d %d]" % media)
    doc.xref_set_key(page.xref, "CropBox", crop)
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    doc.save(src)
    found = scan_file(src).findings
    with pymupdf.open(src) as d:                                   # 미리보기 상자가 보이는 쪽의 글자 위에 온다
        spot = d[0].search_for(MOBILE)[0]
        assert any(abs(pymupdf.Rect(r) & spot) > 0.5 * abs(spot) for f in found for r in f.rects)
    assert mask_file(src, dst, MaskOptions(ocr=False)).remaining == 0
    with pymupdf.open(dst) as d:
        assert [float(v) for v in d.xref_get_key(d[0].xref, "CropBox")[1].strip("[]").split()] == [float(v) for v in crop.strip("[]").split()]
        d.xref_set_key(d[0].xref, "CropBox", "null")
        text = pymupdf.open("pdf", d.tobytes())[0].get_text()
    assert "in" in text and "out" in text and "1234" not in text and "9999" not in text


def _card() -> bytes:
    with pymupdf.open() as doc:
        page = doc.new_page(width=900, height=300)
        page.insert_text((40, 80), RRN, fontsize=44)
        page.insert_text((40, 150), MOBILE, fontsize=44)
        return page.get_pixmap(alpha=False).tobytes("png")


@pytest.mark.parametrize("rotate", [0, 90, 180])
def test_picture_on_a_page_with_text(tmp_path, rotate):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 80), "application form")
    page.insert_image((72, 150, 172, 450) if rotate == 90 else (72, 150, 372, 250), stream=_card(), rotate=rotate)      # 보이는 모습은 늘 바로 서 있다
    page.set_rotation(rotate)
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    doc.save(src)
    assert "그림은 글자 인식" in " ".join(scan_file(src, MaskOptions(ocr=False)).notes)
    if ocr.tessdata_dir() is None:
        pytest.skip("OCR 언어 데이터가 없다")
    result = mask_file(src, dst)
    assert dict(result.counts) == {"rrn": 1, "mobile": 1} and result.remaining == 0 and result.ocr_pages == [1]
    assert not scan_file(dst).findings


@pytest.mark.skipif(ocr.tessdata_dir() is None, reason="OCR 언어 데이터가 없다")
def test_photo_stored_sideways(tmp_path):
    import docx

    exif = Image.Exif()
    exif[0x0112] = 6
    Image.open(io.BytesIO(_card())).rotate(90, expand=True).save(tmp_path / "p.jpg", exif=exif, quality=92)
    word = docx.Document()
    word.add_picture(str(tmp_path / "p.jpg"), width=docx.shared.Inches(4))
    word.save(tmp_path / "a.docx")
    assert dict(mask_file(tmp_path / "a.docx", tmp_path / "b.docx").counts) == {"rrn": 1, "mobile": 1}
    with zipfile.ZipFile(tmp_path / "b.docx") as z, Image.open(io.BytesIO(z.read("word/media/image1.jpg"))) as img:
        assert img.size == (300, 900) and img.getexif().get(0x0112) == 6      # 저장된 방향과 방향값은 그대로


def test_excel_chart_labels_and_conditional_format(tmp_path):
    from openpyxl.chart import BarChart, Reference
    from openpyxl.formatting.rule import CellIsRule

    book = openpyxl.Workbook()
    ws = book.active
    for row in (["성명", "값"], ["홍길동", 3], ["김가람", 4]):
        ws.append(row)
    ws.conditional_formatting.add("B2:B9", CellIsRule(operator="equal", formula=[f'"{MOBILE}"']))
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=2, max_row=3))
    ws.add_chart(chart, "D2")
    book.save(tmp_path / "x.xlsx")
    saved = "".join(f'<c:pt idx="{i}"><c:v>{n}</c:v></c:pt>' for i, n in enumerate(("홍길동", "김가람")))
    cat = f"<c:cat><c:strRef><c:f>'Sheet'!$A$2:$A$3</c:f><c:strCache><c:ptCount val=\"2\"/>{saved}</c:strCache></c:strRef></c:cat>"
    with zipfile.ZipFile(tmp_path / "x.xlsx") as z, zipfile.ZipFile(tmp_path / "a.xlsx", "w") as out:      # 엑셀이 저장할 때처럼 이름의 사본을 넣는다
        for name in z.namelist():
            data = z.read(name)
            if "charts/chart" in name:
                text = data.decode()
                tag = re.search(r"<(\w+:)?cat>", text)[1] or ""
                data = re.sub(rf"<{tag}cat>.*?</{tag}cat>", cat.replace("c:", tag), text, flags=re.S).encode()
            out.writestr(name, data)
    assert mask_file(tmp_path / "a.xlsx", tmp_path / "b.xlsx").remaining == 0
    with zipfile.ZipFile(tmp_path / "b.xlsx") as z:
        for name in z.namelist():
            assert not re.search(f"홍길동|김가람|{MOBILE}", z.read(name).decode("utf-8", "ignore")), name


def test_powerpoint_chart_labels_and_renamed_word_body(tmp_path):
    import docx
    import pptx
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE

    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["홍길동", "총무과"]
    data.add_series("s", (1, 2))
    slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, 0, 0, 3000000, 2000000, data)
    slide.shapes.add_textbox(0, 0, 1000000, 500000).text_frame.text = "성명: 홍길동"
    deck.save(tmp_path / "a.pptx")
    mask_file(tmp_path / "a.pptx", tmp_path / "b.pptx")
    with zipfile.ZipFile(tmp_path / "b.pptx") as z:
        chart = "".join(z.read(n).decode() for n in z.namelist() if re.search(r"charts/chart\d*\.xml$", n))
    assert "홍길동" not in chart and "총무과" in chart

    word = docx.Document()
    word.add_paragraph(MOBILE)
    word.save(tmp_path / "x.docx")
    with zipfile.ZipFile(tmp_path / "x.docx") as z, zipfile.ZipFile(tmp_path / "c.docx", "w") as out:
        for name in z.namelist():
            out.writestr(name.replace("document.xml", "document2.xml"), z.read(name).replace(b"word/document.xml", b"word/document2.xml"))
    assert dict(mask_file(tmp_path / "c.docx", tmp_path / "d.docx").counts) == {"mobile": 1}


def test_copy_text_in_the_drawing_commands(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 80), "hello")
    xref = page.get_contents()[0]
    doc.update_stream(xref, f"/Span <</ActualText({MOBILE})>> BDC\n".encode() + doc.xref_stream(xref) + b"\nEMC")
    doc.save(tmp_path / "a.pdf")
    mask_file(tmp_path / "a.pdf", tmp_path / "b.pdf", MaskOptions(ocr=False))
    with pymupdf.open(tmp_path / "b.pdf") as d:
        assert not any(MOBILE.encode() in (d.xref_stream(x) or b"") for x in range(1, d.xref_length()) if d.xref_is_stream(x))


def test_hidden_layers_stay_hidden(tmp_path):
    paths = []
    for n, on in enumerate((False, True)):                         # 이름이 같은 레이어를 한 파일은 끄고 한 파일은 켰다
        doc = pymupdf.open()
        layer = doc.add_ocg("검토의견", on=on)
        page = doc.new_page()
        page.insert_text((100, 100), "Contract")
        page.insert_text((100, 200), "INTERNAL", oc=layer)
        doc.save(tmp_path / f"{n}.pdf")
        paths.append(str(tmp_path / f"{n}.pdf"))
    bindpdf.join([{"path": p} for p in paths], str(tmp_path / "j.pdf"), str(tmp_path / "log"))
    with pymupdf.open(tmp_path / "j.pdf") as d:
        assert ["INTERNAL" in p.get_text() for p in d] == [False, True]


def test_sixteen_bit_scan_and_wrong_sheet_size(tmp_path):
    img = Image.new("I;16", (60, 40))
    img.putdata([(20 + x * 3) * 257 for _ in range(40) for x in range(60)])
    img.save(tmp_path / "s.png")
    low, high = imageedit.load(str(tmp_path / "s.png"))[0].convert("L").getextrema()
    assert low < 40 and 180 < high < 210
    book = openpyxl.Workbook()
    for i in range(20):
        book.active.append([i, "값"])
    book.save(tmp_path / "x.xlsx")
    with zipfile.ZipFile(tmp_path / "x.xlsx") as z, zipfile.ZipFile(tmp_path / "a.xlsx", "w") as out:
        for name in z.namelist():
            out.writestr(name, re.sub(rb'<dimension ref="[^"]*"', b'<dimension ref="A1"', z.read(name)))
    assert len(preview._sheets(str(tmp_path / "a.xlsx"))[0]["rows"]) == 20


def test_a_word_with_a_particle_is_not_a_name():
    assert kinds("참석자 명단을 제출") == [] and kinds("신청인 주소를 확인") == []
    assert kinds("참석자: 지정은") == ["name"]
