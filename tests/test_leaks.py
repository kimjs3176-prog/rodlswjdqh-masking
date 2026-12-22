"""가렸다고 하면서 개인정보가 남던 경우들. 번호와 이름은 모두 지어낸 것이다."""
import datetime as dt
import io
import re
import zipfile

import pymupdf as fitz
import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.filters import FilterColumn, Filters

from pdf_masker.masker import MaskOptions, mask_file
from pdf_masker.patterns import find_pii, mask_text

PHONE = "010-1234-5678"
OPTS = MaskOptions(ocr=False)


def masked(text):
    return mask_text(text, find_pii(text))


@pytest.mark.parametrize("text", [
    "110-123-\n456789", "1234-5678-\n9012-3456", "11-23-\n123456-78", "900101-123\n4567", "010-1234-56\n78",
    "900101─1234567", "900101ㅡ1234567", "900101\u200b-1234567", "010-\u00ad1234-5678", "hong＠example.com", "hong.\ngildong@example.com",
])
def test_cut_or_odd_numbers(text):
    assert not re.search(r"[\da-z]", masked(text)), masked(text)


@pytest.mark.parametrize("text", [
    "2024-01-15\n123456", "1234\n5678\n9012", "사업번호 2024-01-123456", "바코드 8801062123456", "담당자 지정", "대표자 회의 개최",
    "2024-01-15\n2024-01-16", "12-34\n56-78", "217\n66-48\n4-47\n930", "634\n86-9\n2026-08-09", "총 100,000,000원",
])
def test_ordinary_numbers_stay(text):
    assert masked(text) == text


def test_joined_line_keeps_the_next_word():
    assert masked("문의 abc@example.com\nTel") == "문의 ***@*******.***\nTel"
    assert masked("전화 010-1234-5678\n12명") == "전화 ***-****-****\n12명"


def book(tmp_path, rows, formats=None):
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    for ref, f in (formats or {}).items():
        wb.active[ref].number_format = f
    wb.save(tmp_path / "a.xlsx")
    return tmp_path / "a.xlsx"


def values(path):
    return [[c.value for c in r] for r in load_workbook(path).active.iter_rows()]


def test_excel_amounts_are_not_phones(tmp_path):
    rows = [["구분", "금액"], ["인건비", 100000000], ["장비비", 250000000], ["용역비", 1012345678], ["연락처", 1012345678]]
    src = book(tmp_path, rows, {"B2": "#,##0", "B3": "#,##0", "B4": "#,##0"})
    r = mask_file(src, tmp_path / "o.xlsx", OPTS)
    out = values(tmp_path / "o.xlsx")
    assert [x[1] for x in out[1:4]] == [100000000, 250000000, 1012345678]
    assert set(out[4][1]) == {"*"} and r.remaining == 0          # 전화 이름표가 있으면 가린다


def test_excel_birth_dates_and_split_numbers(tmp_path):
    rows = [["생년월일", dt.datetime(1990, 1, 1)], ["생년월일", 19900101], ["생년월일", 900101], ["주민등록번호", 900101, 1234567],
            ["연락처", "010", 1234, 5678], ["성적", 80, 90, 100], ["작성일", dt.datetime(2024, 1, 15)],
            ["생년월일", "부서"], [dt.datetime(1985, 3, 2), "총무"], ["1988-05-06", "기획"], ["작성일", None], [dt.datetime(2024, 1, 15), None]]
    r = mask_file(book(tmp_path, rows), tmp_path / "o.xlsx", OPTS)
    out = values(tmp_path / "o.xlsx")
    for i in (0, 1, 2, 3, 4):
        assert all(v is None or not re.search(r"\d", str(v)) for v in out[i][1:]), out[i]
    assert out[5][1:4] == [80, 90, 100] and out[6][1] == dt.datetime(2024, 1, 15)
    assert "*" in out[8][0] and "*" in out[9][0] and out[11][0] == dt.datetime(2024, 1, 15)
    assert r.remaining == 0


def test_excel_formula_result_and_filter(tmp_path):
    src = book(tmp_path, [["연락처", '="010-"&"1234"&"-5678"', "=1+1"], [PHONE]])
    wb = load_workbook(src)
    wb.active.auto_filter.ref = "A1:A2"
    wb.active.auto_filter.filterColumn.append(FilterColumn(colId=0, filters=Filters(filter=[PHONE])))
    wb.save(src)
    r = mask_file(src, tmp_path / "o.xlsx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.xlsx") as z:
        body = "".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".xml"))
    assert PHONE not in body and "5678" not in body and "1+1" in body and r.remaining == 0
    assert load_workbook(tmp_path / "o.xlsx").active["B1"].value.startswith("=")       # 저장된 결과가 없으면 수식째 둔다

    # 엑셀이 저장한 파일처럼 결과가 함께 있는 수식
    kept = tmp_path / "b.xlsx"
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(kept, "w") as out:
        for n in z.namelist():
            data = z.read(n).decode()
            if n.endswith("sheet1.xml"):
                data, count = re.subn(r'<c r="B1"[^>]*><f>[^<]*</f><v ?/?>(</v>)?</c>', f'<c r="B1" t="str"><f>A2</f><v>{PHONE}</v></c>', data)
                assert count == 1
            out.writestr(n, data)
    r = mask_file(kept, tmp_path / "o2.xlsx", OPTS)
    assert values(tmp_path / "o2.xlsx")[0][1] == "***-****-****" and any("수식 1개" in n for n in r.notes)


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(tmp_path, body, media=None):
    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        for name, data in (media or {}).items():
            z.writestr(name, data)
    return path


def document(path):
    with zipfile.ZipFile(path) as z:
        return z.read("word/document.xml").decode()


def test_word_tracked_change_and_hyphen_and_attributes(tmp_path):
    t = lambda s, tag="t": f"<w:r><w:{tag}>{s}</w:{tag}></w:r>"
    src = docx(tmp_path, f'<w:p>{t("연락처 ")}<w:del w:id="1">{t(PHONE, "delText")}</w:del><w:ins w:id="2">{t("010-4321-8765")}</w:ins></w:p>'
               f'<w:p>{t("010-12")}<w:del w:id="3">{t("99", "delText")}</w:del>{t("34-5678")}</w:p>'
               f'<w:p><w:r><w:t>110</w:t><w:noBreakHyphen/><w:t>123</w:t><w:noBreakHyphen/><w:t>456789</w:t></w:r></w:p>'
               f'<w:p><w:sdt><w:sdtPr><w:alias w:val="{PHONE}"/><w:dropDownList><w:listItem w:displayText="{PHONE}" w:value="{PHONE}"/></w:dropDownList></w:sdtPr></w:sdt>'
               '<w:fldSimple w:instr="HYPERLINK mailto:hong@example.com"/></w:p>')
    r = mask_file(src, tmp_path / "o.docx", OPTS)
    out = document(tmp_path / "o.docx")
    assert not re.search(r"5678|8765|456789|hong|34-", out), out
    assert r.remaining == 0


def test_transparent_picture_is_read(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image

    from pdf_masker import ocr
    if not ocr.tessdata_dir():
        pytest.skip("OCR 없음")
    doc = fitz.open()
    for ink in ((0, 0, 0), (1, 1, 1)):
        page = doc.new_page(width=420, height=90)
        page.insert_text((20, 55), "TEL " + PHONE, fontsize=30, color=ink)
        data = page.get_pixmap(dpi=150, alpha=True).tobytes("png")
        assert Image.open(io.BytesIO(data)).getchannel("A").getextrema()[0] == 0
        r = mask_file(docx(tmp_path, "<w:p/>", {"word/media/image1.png": data}), tmp_path / "o.docx", MaskOptions())
        assert r.counts == {"mobile": 1} and r.remaining == 0
        with zipfile.ZipFile(tmp_path / "o.docx") as z:
            out = Image.open(io.BytesIO(z.read("word/media/image1.png")))
        assert out.mode == "RGBA" and out.getchannel("A").getextrema()[0] == 0       # 비치는 바탕은 그대로


def test_hwpx_marks_inside_numbers_and_other_parts(tmp_path):
    src = tmp_path / "a.hwpx"
    hp = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"'
    line = lambda s: f'<hp:p id="1"><hp:run><hp:t>{s}</hp:t></hp:run></hp:p>'
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section0.xml", f"<hs:sec xmlns:hs='x' {hp}>" + line('900101-1<hp:markpenBegin color="#FFFF00"/>234567<hp:markpenEnd/>')
                   + line(f'<hp:deleteBegin Id="1"/>{PHONE}<hp:deleteEnd Id="1"/><hp:insertBegin Id="2"/>010-4321-8765<hp:insertEnd Id="2"/>')
                   + f'<hp:comboBox name="고르기"><hp:listItem displayText="{PHONE}" value="1"/></hp:comboBox></hs:sec>')
        z.writestr("Contents/header.xml", '<hh:head xmlns:hh="x"><hh:trackChangeAuthor name="홍길동" id="1"/></hh:head>')
        z.writestr("Contents/content.hpf", f'<opf:package xmlns:opf="x"><opf:metadata><opf:title>연락처 {PHONE}</opf:title></opf:metadata></opf:package>')
        z.writestr("Chart/chart1.xml", f"<c:chart xmlns:c='x'><c:v>{PHONE}</c:v></c:chart>")
        z.writestr("BinData/ole1.ole", b"x")
    r = mask_file(src, tmp_path / "o.hwpx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.hwpx") as z:
        body = "".join(z.read(n).decode() for n in z.namelist())
    assert not re.search(r"5678|8765|234567|홍길동", body), body
    assert r.remaining == 0 and any("개체" in n for n in r.notes)


def test_pdf_stamp_alternate_text_and_neighbours(tmp_path):
    src, dst = tmp_path / "a.pdf", tmp_path / "o.pdf"
    doc = fitz.open()
    page = doc.new_page()
    for i, s in enumerate(["above kept 12345 67890 abc", "tel " + PHONE + " end", "below kept 12345 67890 abc"]):
        page.insert_text((72, 100 + i * 13.2), s, fontname="helv", fontsize=11)
    page.insert_text((300, 500), PHONE, fontname="helv", fontsize=12, rotate=90)
    note = page.add_freetext_annot((72, 300, 300, 330), "memo " + PHONE, fontsize=12)
    note.set_info(content="")
    root = doc.pdf_catalog()
    tree = doc.get_new_xref()
    doc.update_object(tree, f"<< /Type /StructTreeRoot /K << /Type /StructElem /S /Figure /Alt (tel {PHONE}) >> >>")
    doc.xref_set_key(root, "StructTreeRoot", f"{tree} 0 R")
    extra = doc.get_new_xref()
    doc.update_object(extra, "<< /Type /EmbeddedFile >>")
    doc.update_stream(extra, b"memo 010-1234-5678")
    spec = doc.get_new_xref()
    doc.update_object(spec, f"<< /Type /Filespec /F (a.txt) /EF << /F {extra} 0 R >> >>")
    doc.xref_set_key(root, "AF", f"[{spec} 0 R]")
    doc.save(src)
    r = mask_file(src, dst, OPTS)
    with fitz.open(dst) as out:
        text = out[0].get_text()
        assert "above kept 12345 67890 abc" in text and "below kept 12345 67890 abc" in text and "end" in text
        assert "5678" not in text.replace("67890", "")
        for x in range(1, out.xref_length()):
            assert PHONE not in out.xref_object(x) and PHONE.encode() not in (out.xref_stream(x) or b"" if out.xref_is_stream(x) else b"")
        pix = out[0].get_pixmap(clip=(100, 105, 150, 115))
        assert min(pix.samples) == 0                                # 검은 칸은 온전히 보인다
    assert r.remaining == 0 and any("첨부 파일 1개" in n for n in r.notes)


def rows_after(tmp_path, rows, formats=None):
    r = mask_file(book(tmp_path, rows, formats), tmp_path / "o.xlsx", OPTS)
    assert r.remaining == 0
    return values(tmp_path / "o.xlsx")


def test_excel_phone_formats_still_masked(tmp_path):
    for i, f in enumerate(["[<=9999999]###-####;(0##) ###-####", "0##-####-####", "###-####-####", r"0##\-####\-####", "000-0000-0000", "General"]):
        assert "*" in str(rows_after(tmp_path, [["번호"], [1012345678]], {"A2": f})[1][0]), f
    out = rows_after(tmp_path, [["부서", "HP번호"], ["총무팀", 1012345678], ["예산팀", 1098765432], ["지출담당", 1012345000]])
    assert all("*" in x[1] for x in out[1:])


@pytest.mark.parametrize("rows", [
    [["품목코드", "1월", "2월", "3월"], [10, 1234, 5678], [11, 120, 80], [16, 3000, 450]],
    [["전화 상담", "방문", "온라인"], [12, 345, 67], [2, 350, 1200]],
    [["자산 등록번호", "취득가액"], [900101, 1234567], [880505, 2500000]],
    [["관리번호", "제품번호"], ["900101", "1234567"]],
    [["카드 사용건수", "1분기", "2분기", "3분기"], [4111, 1111, 1111, 1111], [1000, 1200, 3400, 5600]],
    [["계좌 수", "신규", "해지"], [110, 234, 567890]],
    [["전화번호", "건수", "비용"], [2, 350, 1200]],
    [["생년월일", 120000, dt.datetime(2024, 1, 1)]],
])
def test_excel_tables_of_numbers_stay(tmp_path, rows):
    assert [x[:len(r)] for x, r in zip(rows_after(tmp_path, rows), rows)] == rows


def test_excel_survey_grids_stay(tmp_path):
    import random
    rnd = random.Random(3)
    rows = [[rnd.randint(1, 5) for _ in range(20)] for _ in range(100)] + [[rnd.randint(0, 1) for _ in range(31)] for _ in range(100)]
    assert [x[:len(r)] for x, r in zip(rows_after(tmp_path, rows), rows)] == rows


def test_excel_one_digit_per_cell(tmp_path):
    out = rows_after(tmp_path, [["주민등록번호", *"9001011234567"], ["연락처", *"01012345678"]])
    assert all(v in (None, "*") for row in out for v in row[1:])


def test_excel_formula_stays_a_formula(tmp_path):
    out = rows_after(tmp_path, [[7, '=IF(A1>5,"문의 010-"&"1234-5678",SUM(A1:A1))', '=HYPERLINK("mailto:"&"abc@test.co.kr","메일")']])
    assert out[0][1] == '=IF(A1>5,"문의 ***-****-****",SUM(A1:A1))' and out[0][2].startswith('=HYPERLINK("mailto:***@')


def test_excel_heading_ends_at_blank_row(tmp_path):
    day = dt.datetime(2026, 12, 1)
    out = rows_after(tmp_path, [["생년월일"], [dt.datetime(1990, 1, 1)], ["없음"], [dt.datetime(1991, 1, 1)], [None], [day], [20261201]])
    assert "*" in out[1][0] and "*" in out[3][0] and out[5][0] == day and out[6][0] == 20261201


@pytest.mark.parametrize("text", ["예산 2024 - 2025 - 2026", "면적 1200 - 3400 - 5600 ㎡", "가격 1000\n-2000\n-3000", "표 1200 ─ 1300 ─ 1400"])
def test_spaced_ranges_stay(text):
    assert masked(text) == text


@pytest.mark.parametrize("text", ["바코드\n900101-1234567", "바코드\n010-1234-5678", "바코드\n1234-5678-9012-3456", "사업번호 010-1234-5678", "계좌 110 - 123 - 456789"])
def test_labels_do_not_hide_real_numbers(text):
    assert not re.search(r"\d", masked(text))


def test_long_column_of_dates_is_quick():
    import time
    started = time.perf_counter()
    assert find_pii("2024-01-15\n" * 4000) == []
    assert time.perf_counter() - started < 3


def test_excel_date_filter_on_birthdays(tmp_path):
    from openpyxl.worksheet.filters import DateGroupItem
    src = book(tmp_path, [["성명", "생년월일", "금액"], ["가나다", dt.datetime(1990, 1, 1), 1012345000], ["라마바", dt.datetime(1991, 1, 1), 5]])
    wb = load_workbook(src)
    ws = wb.active
    ws.auto_filter.ref = "A1:C3"
    ws.auto_filter.filterColumn.append(FilterColumn(colId=1, filters=Filters(dateGroupItem=[DateGroupItem(year=1990, month=1, day=1, dateTimeGrouping="day")])))
    ws.row_dimensions[3].hidden = True
    wb.save(src)
    r = mask_file(src, tmp_path / "o.xlsx", OPTS)
    ws = load_workbook(tmp_path / "o.xlsx").active
    assert not ws.auto_filter.filterColumn and not ws.row_dimensions[3].hidden and r.remaining == 0
    assert ws["C1"].value == "금액" and ws["C2"].value == 1012345000
