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
