"""검토에서 찾은 빠짐·오탐 사례 (PDF·엑셀·워드·한글·패턴)."""

import zipfile

import openpyxl
import pymupdf as fitz
import pytest

from pdf_masker.excel import mask_xlsx, scan_xlsx
from pdf_masker.hwpx import mask_hwpx
from pdf_masker.masker import MaskOptions, mask_pdf, scan_pdf
from pdf_masker.office import mask_office
from pdf_masker.patterns import find_pii, mask_text


def kinds(text, **kw):
    return [(m.kind, m.text) for m in find_pii(text, **kw)]


def all_text(path) -> str:
    with fitz.open(path) as doc:
        return "".join(page.get_text() for page in doc)


# ---------------------------------------------------------------- PDF


def test_pdf_page_text_under_form_field_is_masked(tmp_path):
    """입력 칸 아래에 깔린 쪽 본문의 글도 가린다 (칸 값은 칸 값대로 가린다)."""
    src = tmp_path / "form.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((60, 215), "010-1234-5678", fontsize=11)        # 칸 아래의 본문
    w = fitz.Widget()
    w.field_type, w.field_name, w.rect = fitz.PDF_WIDGET_TYPE_TEXT, "empty", fitz.Rect(50, 200, 300, 220)
    page.add_widget(w)
    w = fitz.Widget()
    w.field_type, w.field_name, w.rect = fitz.PDF_WIDGET_TYPE_TEXT, "phone", fitz.Rect(50, 300, 300, 320)
    w.field_value = "010-9999-0000"
    page.add_widget(w)
    doc.save(src)

    assert len(scan_pdf(src).findings) == 2
    out = tmp_path / "out.pdf"
    result = mask_pdf(src, out)
    assert result.remaining == 0 and len(result.findings) == 2
    text = all_text(out)
    assert "1234-5678" not in text and "9999-0000" not in text
    with fitz.open(out) as doc:
        assert sorted(w.field_name for w in doc[0].widgets()) == ["empty", "phone"]


def test_pdf_hidden_layer_text_is_removed(tmp_path):
    src = tmp_path / "layer.pdf"
    doc = fitz.open()
    page = doc.new_page()
    hidden = doc.add_ocg("숨김", on=False)
    page.insert_text((50, 80), "hidden 010-1111-2222", oc=hidden)
    page.insert_text((50, 120), "visible text")
    doc.save(src)

    assert [f.kind for f in scan_pdf(src).findings] == ["mobile"]
    out = tmp_path / "out.pdf"
    result = mask_pdf(src, out)
    assert result.remaining == 0
    with fitz.open(out) as doc:
        assert doc.get_layer()["off"]  # 레이어의 켜고 끈 상태는 원본 그대로
        for config in doc.layer_ui_configs():
            doc.set_layer_ui_config(config["number"], fitz.PDF_OC_ON)
        text = doc[0].get_text()
    assert "hidden" in text and "1111-2222" not in text
    assert b"1111-2222" not in out.read_bytes()


def test_pdf_text_outside_cropbox_is_removed(tmp_path):
    src = tmp_path / "crop.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 100), "inside 010-1111-2222")
    page.insert_text((50, 780), "outside 010-3333-4444")
    page.set_cropbox(fitz.Rect(0, 50, 595, 700))
    doc.save(src)

    scan = scan_pdf(src)
    assert len(scan.findings) == 2
    # 미리보기 좌표는 원래 쪽 영역 기준: 'inside' 줄은 쪽 위쪽(y ≈ 100-50)에 있다
    inside = min(scan.findings, key=lambda f: f.rects[0][1])
    assert 30 < inside.rects[0][1] < 60

    out = tmp_path / "out.pdf"
    # 미리보기에서 사람이 지정한 영역도 원래 좌표로 들어온다
    result = mask_pdf(src, out, overrides={0: {"exclude": [inside.rects[0]]}})
    assert result.remaining == 0
    with fitz.open(out) as doc:
        page = doc[0]
        assert page.cropbox == fitz.Rect(0, 50, 595, 700)  # 쪽 영역은 되돌린다
        page.set_cropbox(page.mediabox)
        text = page.get_text()
    assert "3333-4444" not in text and "outside" in text
    assert "010-1111-2222" in text   # 사람이 뺀 곳은 남긴다


def test_pdf_combo_choices_tooltip_and_thumbnail(tmp_path):
    src = tmp_path / "combo.pdf"
    doc = fitz.open()
    page = doc.new_page()
    w = fitz.Widget()
    w.field_type, w.field_name, w.rect = fitz.PDF_WIDGET_TYPE_COMBOBOX, "c", fitz.Rect(50, 230, 300, 250)
    w.choice_values = ["010-4545-6767", "없음"]
    w.field_value = "없음"
    page.add_widget(w)
    w = fitz.Widget()
    w.field_type, w.field_name, w.rect = fitz.PDF_WIDGET_TYPE_TEXT, "t", fitz.Rect(50, 300, 300, 320)
    w.field_label = "문의 010-1212-3434"
    page.add_widget(w)
    thumb = doc.get_new_xref()
    doc.update_object(thumb, "<<>>")
    doc.update_stream(thumb, b"thumb 010-5656-7878")
    doc.xref_set_key(page.xref, "Thumb", f"{thumb} 0 R")
    doc.save(src)

    assert len(scan_pdf(src).findings) == 2
    out = tmp_path / "out.pdf"
    result = mask_pdf(src, out)
    assert result.remaining == 0
    with fitz.open(out) as doc:
        widgets = {w.field_name: w for w in doc[0].widgets()}
        assert widgets["c"].choice_values == ["***-****-****", "없음"]
        assert widgets["t"].field_label == "문의 ***-****-****"
        assert doc.xref_get_key(doc[0].xref, "Thumb")[0] == "null"
    data = out.read_bytes()
    assert b"4545" not in data and b"1212-3434" not in data and b"5656-7878" not in data


# ---------------------------------------------------------------- 엑셀


def test_xlsx_rrn_of_2000s_stored_as_number(tmp_path):
    src = tmp_path / "num.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = 501013234567              # 050101-3234567 (앞의 0 이 사라짐)
    ws["A1"].number_format = "000000-0000000"
    ws["A2"] = 501014234567              # 표시 형식 없이 숫자만
    ws["A3"] = 123456789012              # 주민등록번호가 아닌 12자리 숫자
    wb.save(src)

    assert [f.kind for f in scan_xlsx(src).findings] == ["rrn", "rrn"]
    out = tmp_path / "out.xlsx"
    result = mask_xlsx(src, out)
    assert result.remaining == 0
    ws = openpyxl.load_workbook(out).active
    assert ws["A1"].value == "******-*******"
    assert ws["A2"].value == "*************"
    assert ws["A3"].value == 123456789012


def _inject_xlsx(path):
    """openpyxl 로 만들기 어려운 부분(외부 연결의 저장된 값)을 직접 넣는다."""
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["xl/externalLinks/externalLink1.xml"] = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        b'<externalLink xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        b'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        b'<externalBook r:id="rId1"><sheetNames><sheetName val="S"/></sheetNames><sheetDataSet>'
        b'<sheetData sheetId="0"><row r="1"><cell r="A1" t="str"><v>900303-1234567</v></cell></row>'
        b"</sheetData></sheetDataSet></externalBook></externalLink>"
    )
    parts["xl/externalLinks/_rels/externalLink1.xml.rels"] = (
        b'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/externalLinkPath" '
        b'Target="file:///C:/data/010-4141-5252.xlsx" TargetMode="External"/></Relationships>'
    )
    rels = parts["xl/_rels/workbook.xml.rels"].decode()
    parts["xl/_rels/workbook.xml.rels"] = rels.replace(
        "</Relationships>",
        '<Relationship Id="rIdX1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/externalLink" '
        'Target="externalLinks/externalLink1.xml"/></Relationships>').encode()
    book = parts["xl/workbook.xml"].decode()
    parts["xl/workbook.xml"] = book.replace(
        "</sheets>",
        '</sheets><externalReferences><externalReference xmlns:r="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships" r:id="rIdX1"/></externalReferences>').encode()
    types = parts["[Content_Types].xml"].decode()
    parts["[Content_Types].xml"] = types.replace(
        "</Types>",
        '<Override PartName="/xl/externalLinks/externalLink1.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.externalLink+xml"/></Types>').encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)


def test_xlsx_parts_outside_cells(tmp_path):
    from openpyxl.chart import BarChart, Reference
    from openpyxl.comments import Comment
    from openpyxl.packaging.custom import StringProperty
    from openpyxl.worksheet.table import Table

    src = tmp_path / "parts.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["010-4321-8765", "010-1111-2222", "금액"])   # 표 머리글 (가리면 둘 다 같은 모양)
    ws.append([1, 2, 3])
    ws.add_table(Table(displayName="T1", ref="A1:C2"))
    ws["E1"] = "메모"
    ws["E1"].comment = Comment("확인", "작성자 홍길동")
    chart = BarChart()
    chart.title = "담당 010-1010-2020"
    chart.add_data(Reference(ws, min_col=3, min_row=1, max_row=2), titles_from_data=True)
    ws.add_chart(chart, "G2")
    wb.custom_doc_props.append(StringProperty(name="담당", value="010-6262-7373"))
    wb.save(src)
    _inject_xlsx(src)

    scan = scan_xlsx(src)
    assert len(scan.findings) == 7
    out = tmp_path / "out.xlsx"
    result = mask_xlsx(src, out, MaskOptions(clear_metadata=True))
    assert result.remaining == 0

    with zipfile.ZipFile(out) as z:
        xml = "".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith((".xml", ".rels")))
    for leaked in ("4321-8765", "1111-2222", "홍길동", "1010-2020", "6262-7373", "900303", "4141-5252"):
        assert leaked not in xml, leaked

    # 표의 열 이름은 가린 머리글 칸과 같고, 서로 겹치지 않는다 (엑셀이 '복구' 하지 않도록)
    ws = openpyxl.load_workbook(out).active
    table = ws.tables["T1"]
    names = [c.name for c in table.tableColumns]
    assert names == [ws.cell(1, i + 1).value for i in range(3)]
    assert len(set(names)) == 3 and names[2] == "금액"


# ---------------------------------------------------------------- 워드


W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')


def _docx(path):
    document = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W_NS}><w:body>'
        '<w:p><w:ins w:id="1" w:author="홍길동 010-1313-1414" w:date="2024-01-01T00:00:00Z"><w:r><w:t>추가</w:t></w:r></w:ins></w:p>'
        '<w:p><w:r><w:drawing><wp:inline><wp:docPr id="1" name="그림 1" descr="신분증 900101-1234567" '
        'title="010-3333-4444"/></wp:inline></w:drawing></w:r></w:p>'
        '<w:p><w:hyperlink w:anchor="a" w:tooltip="메일 hong@example.com"><w:r><w:t>링크</w:t></w:r></w:hyperlink></w:p>'
        "<w:sectPr/></w:body></w:document>"
    )
    parts = {
        "[Content_Types].xml": '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                               '<Default Extension="xml" ContentType="application/xml"/></Types>',
        "word/document.xml": document,
        "word/comments.xml": f'<?xml version="1.0"?><w:comments {W_NS}><w:comment w:id="0" w:author="김철수" w:initials="KC">'
                             "<w:p><w:r><w:t>확인</w:t></w:r></w:p></w:comment></w:comments>",
        "word/diagrams/data1.xml": '<?xml version="1.0"?><dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
                                   'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dgm:ptLst><dgm:pt modelId="1"><dgm:t>'
                                   "<a:p><a:r><a:t>팀장 010-5555-6666</a:t></a:r></a:p></dgm:t></dgm:pt></dgm:ptLst></dgm:dataModel>",
        "word/charts/chart1.xml": '<?xml version="1.0"?><c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
                                  "<c:chart><c:plotArea><c:barChart><c:ser><c:cat><c:strRef><c:f>Sheet1!$A$2</c:f><c:strCache>"
                                  '<c:pt idx="0"><c:v>이영희 010-7777-8888</c:v></c:pt></c:strCache></c:strRef></c:cat></c:ser>'
                                  "</c:barChart></c:plotArea></c:chart></c:chartSpace>",
        "docProps/custom.xml": '<?xml version="1.0"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
                               'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><property pid="2" name="담당">'
                               "<vt:lpwstr>010-9999-0000</vt:lpwstr></property></Properties>",
        "customXml/item1.xml": '<?xml version="1.0"?><root><rrn>900202-1234567</rrn></root>',
        "word/settings.xml": f'<?xml version="1.0"?><w:settings {W_NS}><w:docVars>'
                             '<w:docVar w:name="담당" w:val="010-5656-7878"/></w:docVars></w:settings>',
    }
    with zipfile.ZipFile(path, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)


def all_xml(path) -> str:
    with zipfile.ZipFile(path) as z:
        return "".join(z.read(n).decode("utf-8") for n in z.namelist())


@pytest.mark.parametrize("clear", [True, False])
def test_word_hidden_parts_and_attributes(tmp_path, clear):
    src = tmp_path / "doc.docx"
    _docx(src)
    out = tmp_path / "out.docx"
    result = mask_office(src, out, MaskOptions(clear_metadata=clear))
    assert result.remaining == 0
    xml = all_xml(out)
    for leaked in ("1313-1414", "900101", "3333-4444", "hong@", "5555-6666", "7777-8888",
                   "9999-0000", "900202", "5656-7878"):
        assert leaked not in xml, leaked
    # 작성자: 문서 정보 삭제를 켜면 이름까지 지우고, 끄면 개인정보로 보이는 부분만 가린다
    if clear:
        assert "김철수" not in xml and "홍길동" not in xml and 'w:author="Author"' in xml
    else:
        assert 'w:author="김철수"' in xml and 'w:author="홍길동 ***-****-****"' in xml


# ---------------------------------------------------------------- 한글


def test_hwpx_preview_text_table_cells(tmp_path):
    ns = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section"'

    def cell(text):
        return f"<hp:tc><hp:subList><hp:p><hp:run><hp:t>{text}</hp:t></hp:run></hp:p></hp:subList></hp:tc>"

    rows = [("성명", "홍길동"), ("담당자", "주무관 김철수")]
    body = (f"<hs:sec {ns}><hp:p><hp:run><hp:tbl>"
            + "".join(f"<hp:tr>{cell(a)}{cell(b)}</hp:tr>" for a, b in rows)
            + "</hp:tbl></hp:run></hp:p></hs:sec>")
    preview = "".join(f"<{a}><{b}>\r\n" for a, b in rows)
    src = tmp_path / "doc.hwpx"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("Contents/section0.xml", body)
        z.writestr("Preview/PrvText.txt", preview.encode("utf-8"))
    out = tmp_path / "out.hwpx"
    result = mask_hwpx(src, out)
    assert result.counts == {"name": 2} and result.remaining == 0
    text = zipfile.ZipFile(out).read("Preview/PrvText.txt").decode("utf-8")
    assert text == "<성명><***>\r\n<담당자><주무관 ***>\r\n"


def test_hwpx_recheck_counts_preview_text(tmp_path):
    """미리보기 글에 남은 것은 재검사에서 센다 (처음 검사에서는 본문과 겹치므로 세지 않음)."""
    from pdf_masker.hwpx import _process, scan_hwpx

    src = tmp_path / "doc.hwpx"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("Contents/section0.xml",
                   '<hs:sec xmlns:hs="s"><hp:p xmlns:hp="p"><hp:run><hp:t>안녕</hp:t></hp:run></hp:p></hs:sec>')
        z.writestr("Preview/PrvText.txt", "연락처 010-1234-5678".encode("utf-8"))
    assert scan_hwpx(src).findings == []
    leftover = _process(src, None, MaskOptions(ocr=False), recheck=True)
    assert [f.kind for f in leftover.findings] == ["mobile"]


# ---------------------------------------------------------------- 패턴


@pytest.mark.parametrize(
    "text,name",
    [
        ("담당자: 주무관 홍길동", "홍길동"),
        ("담당자 과장 김철수", "김철수"),
        ("대표 이사 김철수", "김철수"),
        ("대표이사 김철수", "김철수"),
        ("신청인 성명 김민수", "김민수"),
        ("보호자 성명: 김민수", "김민수"),
        ("성명 홍 길 동", "홍 길 동"),
        ("성명: 이사랑", "이사랑"),
    ],
)
def test_names_after_title_and_chained_labels(text, name):
    assert kinds(text, kinds=["name"]) == [("name", name)]


def test_title_alone_is_not_a_name():
    assert kinds("성명 과장", kinds=["name"]) == []
    assert kinds("담당자 주무관", kinds=["name"]) == []
    assert kinds("주무관 홍길동", kinds=["name"], prev="담당자") == [("name", "홍길동")]
    assert mask_text("담당자: 주무관 홍길동", find_pii("담당자: 주무관 홍길동")) == "담당자: 주무관 ***"


def test_fullwidth_hyphen_and_digits():
    assert kinds("010－1234－5678") == [("mobile", "010－1234－5678")]
    assert kinds("900101－1234567") == [("rrn", "900101－1234567")]
    assert kinds("０１０-１２３４-５６７８") == [("mobile", "０１０-１２３４-５６７８")]
    text = "주민 ９００１０１－１２３４５６７"
    assert mask_text(text, find_pii(text)) == "주민 ******－*******"


@pytest.mark.parametrize("text", ["3.1.2.1 시스템 개요", "  1.2.3.4 추진 배경", "제2024-01-123456호", "문서 제 2024-01-123456 호에 따라"])
def test_outline_and_document_numbers_are_not_pii(text):
    assert kinds(text) == []


def test_ip_and_account_still_found():
    assert kinds("서버 192.168.0.1 접속") == [("ip", "192.168.0.1")]
    assert kinds("10.0.0.1 서버") == [("ip", "10.0.0.1")]
    assert kinds("계좌 110-123-456789") == [("account", "110-123-456789")]
