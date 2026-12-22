"""표의 '성명' 열 아래로 이어진 이름 가리기. 이름은 모두 지어낸 것이다."""
import re
import zipfile

import pymupdf as fitz
import pytest
from openpyxl import Workbook, load_workbook

from pdf_masker.masker import MaskOptions, mask_file

OPTS = MaskOptions(ocr=False)
NAMES = ["김가람", "이나래", "박 다 온", "남궁라온", "최마"]
ROWS = [["연번", "성명", "부서", "비고"]] + [[str(i + 1), n, "총무팀", "정상"] for i, n in enumerate(NAMES)]
KEEP = ["총무팀", "정상", "연번", "성명", "부서", "비고"]


def gone(text):
    return not any(n in text or n.replace(" ", "") in text for n in NAMES)


def test_excel(tmp_path):
    wb = Workbook()
    ws = wb.active
    for r in [*ROWS, [], ["구분", "내용"], ["이월", "정산"], ["정보화", "전산망"]]:
        ws.append(r)
    wb.save(tmp_path / "a.xlsx")
    r = mask_file(tmp_path / "a.xlsx", tmp_path / "o.xlsx", OPTS)
    out = [[c.value for c in row] for row in load_workbook(tmp_path / "o.xlsx").active.iter_rows()]
    assert gone(str(out)) and all(k in str(out) for k in [*KEEP, "이월", "정산", "정보화", "전산망"])
    assert r.counts == {"name": 5} and r.remaining == 0


def test_excel_partial_and_words_that_are_not_names(tmp_path):
    wb = Workbook()
    ws = wb.active
    for r in [["담당자", "금액"], ["김가람", 1], ["정보팀", 2], ["홍보실", 3], ["전산센터", 4], ["없음", 5], ["이나래", 6], ["사업명", 7], ["전구", 8], ["송장", 9], ["하준", 10]]:
        ws.append(r)
    wb.save(tmp_path / "a.xlsx")
    r = mask_file(tmp_path / "a.xlsx", tmp_path / "o.xlsx", MaskOptions(ocr=False, partial=True))
    out = [c.value for c in load_workbook(tmp_path / "o.xlsx").active["A"]]
    assert out == ["담당자", "김*람", "정보팀", "홍보실", "전산센터", "없음", "이*래", "사업명", "전구", "송장", "하*"] and r.remaining == 0


def test_hwpx_with_merged_cells(tmp_path):
    def cell(text, row, col):
        return (f'<hp:tc><hp:subList><hp:p id="0"><hp:run><hp:t>{text}</hp:t></hp:run></hp:p></hp:subList>'
                f'<hp:cellAddr colAddr="{col}" rowAddr="{row}"/><hp:cellSpan colSpan="1" rowSpan="1"/></hp:tc>')
    # 첫 열은 세로로 합쳐져 있어 둘째 줄부터 칸이 하나 적다
    rows = "<hp:tr>" + cell("구분", 0, 0) + cell("성명", 0, 1) + cell("부서", 0, 2) + "</hp:tr>"
    for i, n in enumerate(NAMES, 1):
        rows += "<hp:tr>" + (cell("이용자", i, 0) if i == 1 else "") + cell(n, i, 1) + cell("정보화", i, 2) + "</hp:tr>"
    with zipfile.ZipFile(tmp_path / "a.hwpx", "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section0.xml", f'<hs:sec xmlns:hs="x" xmlns:hp="y"><hp:p id="1"><hp:run><hp:tbl>{rows}</hp:tbl></hp:run></hp:p></hs:sec>')
    r = mask_file(tmp_path / "a.hwpx", tmp_path / "o.hwpx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.hwpx") as z:
        out = z.read("Contents/section0.xml").decode()
    assert gone(out) and out.count("정보화") == 5 and "이용자" in out and r.counts == {"name": 5} and r.remaining == 0


def test_word_with_wide_cells(tmp_path):
    def cell(text, span=1):
        wide = f'<w:tcPr><w:gridSpan w:val="{span}"/></w:tcPr>' if span > 1 else ""
        return f"<w:tc>{wide}<w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc>"
    rows = "<w:tr>" + cell("구분", 2) + cell("성명") + cell("부서") + "</w:tr>"
    for n in NAMES:
        rows += "<w:tr>" + cell("이월") + cell("정산") + cell(n) + cell("정보화") + "</w:tr>"
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="x"><w:body><w:tbl>{rows}</w:tbl><w:p><w:r><w:t>이월</w:t></w:r></w:p></w:body></w:document>')
    r = mask_file(tmp_path / "a.docx", tmp_path / "o.docx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.docx") as z:
        out = z.read("word/document.xml").decode()
    assert gone(out) and out.count("정보화") == 5 and out.count("이월") == 6 and r.counts == {"name": 5} and r.remaining == 0


@pytest.mark.parametrize("partial", [False, True])
def test_pdf(tmp_path, partial):
    doc = fitz.open()
    page = doc.new_page()
    for y, row in enumerate(ROWS):
        for x, text in enumerate(row):
            page.insert_text((60 + x * 110, 100 + y * 24), text, fontname="korea", fontsize=11)
    page.insert_text((170, 330), "정산", fontname="korea", fontsize=11)       # 표에서 떨어진 글
    doc.save(tmp_path / "a.pdf")
    r = mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", MaskOptions(ocr=False, partial=partial))
    with fitz.open(tmp_path / "o.pdf") as out:
        text = out[0].get_text()
    assert gone(text) and all(k in text for k in KEEP) and "정산" in text
    assert text.count("총무팀") == 5 and r.counts == {"name": 5} and r.remaining == 0


def sheet(tmp_path, rows, merge=()):
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    for m in merge:
        ws.merge_cells(m)
    wb.save(tmp_path / "a.xlsx")
    r = mask_file(tmp_path / "a.xlsx", tmp_path / "o.xlsx", OPTS)
    assert r.remaining == 0
    return [[c.value for c in row] for row in load_workbook(tmp_path / "o.xlsx").active.iter_rows()]


def test_form_labels_are_not_taken_for_names(tmp_path):
    """'성명' 아래에 다른 이름표가 이어지는 양식: 이름표는 그대로, 그 옆의 이름은 가린다."""
    rows = [["성명", "김가람"], ["신청인", "이나래"], ["양도인", "최마루"], ["현주소", "다온동"], ["연구비", "천원"], ["신청일", "1.2"]]
    assert sheet(tmp_path, rows) == [["성명", "***"], ["신청인", "***"], ["양도인", "***"], *rows[3:]]


def test_label_on_the_left_wins_over_the_column(tmp_path):
    assert sheet(tmp_path, [["신청인", "주소"], ["성명", "이나래"]])[1] == ["성명", "***"]


def test_names_ending_like_departments_and_dressed_names(tmp_path):
    names = ["김은실", "박진국", "태가람", "1. 김가람", "김가람(남)", "김가람, 이나래", "이나래 과장", None, "최마루"]
    out = [r[0] for r in sheet(tmp_path, [["성명", "부서"], *[[n, 1] if n else [None, None] for n in names]])]
    assert out == ["성명", "***", "***", "***", "1. ***", "***(남)", "***, ***", "*** 과장", None, "***"]


def test_other_heads_and_merged_head(tmp_path):
    for head in ("신청자", "참석자명", "강사명", "성명/직위", "직원명", "성명(한글)"):
        assert sheet(tmp_path, [[head], ["김가람"]])[1] == ["***"], head
    assert sheet(tmp_path, [["성명", None, "부서"], [1, "김가람", "총무팀"]], ["A1:B1"])[1] == [1, "***", "총무팀"]
    assert sheet(tmp_path, [["담당자"], ["신청일"], ["기준일"], ["공급자"], ["강서구"], ["전산"], ["김가람"]]) == [["담당자"], ["신청일"], ["기준일"], ["공급자"], ["강서구"], ["전산"], ["***"]]


def test_pdf_list_going_on_to_the_next_page_and_form(tmp_path):
    doc = fitz.open()
    for rows in ([["성명", "부서"], ["김가람", "총무팀"]], [["이나래", "총무팀"], ["최마루", "총무팀"]]):
        page = doc.new_page()
        for y, row in enumerate(rows):
            for x, text in enumerate(row):
                page.insert_text((60 + x * 110, 100 + y * 24), text, fontname="korea", fontsize=11)
    page = doc.new_page()
    for y, row in enumerate([["성명", "김가람"], ["현주소", "가온동"], ["하는 일", "나래원"]]):
        for x, text in enumerate(row):
            page.insert_text((60 + x * 110, 100 + y * 24), text, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    r = mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        text = "".join(p.get_text() for p in out)
    assert not any(n in text for n in ("김가람", "이나래", "최마루")) and all(k in text for k in ("가온동", "나래원", "총무팀"))
    assert r.counts == {"name": 4} and r.remaining == 0


@pytest.mark.parametrize("head", ["지급액", "지급일", "강의료", "주소지", "고향", "이수일", "연락처*", "서명*"])
def test_next_head_does_not_turn_the_column_off(tmp_path, head):
    assert [r[0] for r in sheet(tmp_path, [["성명", head], ["김가람", 1], ["이나래", 2]])] == ["성명", "***", "***"]
    pages = ["".join(f"<w:tr>{''.join(f'<w:tc><w:p><w:r><w:t>{t}</w:t></w:r></w:p></w:tc>' for t in row)}</w:tr>" for row in (["성명", head], ["김가람", "1"], ["이나래", "2"]))]
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:tbl>' + pages[0] + "</w:tbl></w:body></w:document>")
    mask_file(tmp_path / "a.docx", tmp_path / "o.docx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.docx") as z:
        text = z.read("word/document.xml").decode()
    assert "김가람" not in text and "이나래" not in text and (head in text or head == "이수일")      # '이수일'은 사람 이름이기도 하다
    doc = fitz.open()
    page = doc.new_page()
    for y, row in enumerate([["성명", head], ["김가람", "1"], ["이나래", "2"]]):
        for x, t in enumerate(row):
            page.insert_text((60 + x * 110, 100 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        text = out[0].get_text()
    assert "김가람" not in text and "이나래" not in text and (head in text or head == "이수일")


def test_names_that_look_like_words(tmp_path):
    names = "이해인 이해원 박성군 안성자 홍성군 이해금 조경원 안성일 김해원 이중원 조경자 신장일 장성국 안동국".split() + ["김 가람"]
    for head in ("신청인", "담당자", "대표자", "성명"):
        assert [n for n, r in zip(names, sheet(tmp_path, [[head], *[[n] for n in names]])[1:]) if re.sub(r"[* ]", "", r[0])] == [], head


def test_ordinary_words_are_left_alone(tmp_path):
    for rows in ([["교육명"], ["지게차"], ["서예반"], ["인문학"]], [["검사명"], ["심전도"]], [["제품 이름"], ["우산"], ["공책"], ["연필"]], [["파일 이름"], ["주소록"]],
                 [["담당자"], ["주 업무"]]):
        assert sheet(tmp_path, rows) == rows
    assert sheet(tmp_path, [["성명"], ["김가람"], [None], ["물품"], ["우산"], ["연필"]]) == [["성명"], ["***"], [None], ["물품"], ["우산"], ["연필"]]


def test_pdf_new_table_on_the_next_page(tmp_path):
    doc = fitz.open()
    for rows in ([["성명", "부서"], ["김가람", "총무팀"], ["이나래", "총무팀"]], [["안내 말씀", ""], ["물품", "수량"], ["우산", "1"], ["연필", "2"]]):
        page = doc.new_page()
        for y, row in enumerate(rows):
            for x, t in enumerate(row):
                page.insert_text((60 + x * 110, 100 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        text = "".join(p.get_text() for p in out)
    assert "김가람" not in text and "우산" in text and "연필" in text
