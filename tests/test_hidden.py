"""본문 밖에 숨은 개인정보도 가리는지 (메모, 입력 칸, 첨부, 책갈피, 링크, 줄바꿈, 엑셀 부가 정보, 바탕쪽)."""

import zipfile

import openpyxl
import pymupdf as fitz
import pytest
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from pdf_masker.hwpx import mask_hwpx
from pdf_masker.masker import MaskOptions, mask_pdf, scan_pdf

RRN, TEL, TEL2 = "900101-1234567", "010-1234-5678", "010-9999-8888"


@pytest.fixture
def hidden_pdf(tmp_path):
    path = tmp_path / "hidden.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), "본문 문장입니다", fontname="korea")
    page.add_text_annot((300, 100), f"메모: {RRN}")
    widget = fitz.Widget()
    widget.field_name, widget.field_type = "tel", fitz.PDF_WIDGET_TYPE_TEXT
    widget.rect, widget.field_value = fitz.Rect(72, 200, 300, 220), TEL
    page.add_widget(widget)
    page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(72, 400, 200, 420), "uri": "mailto:hong@example.com"})
    page.insert_text((72, 300), "주민번호 900101-", fontname="korea")
    page.insert_text((72, 315), "1234567 입니다", fontname="korea")
    doc.embfile_add("list.txt", f"홍길동 {RRN}".encode())
    doc.set_toc([[1, f"담당 {TEL2}", 1]])
    doc.save(path)
    doc.close()
    return path


def all_text(path) -> str:
    """결과 파일의 모든 글 (본문, 메모, 입력 칸, 책갈피, 링크)."""
    with fitz.open(path) as doc:
        parts = [doc[0].get_text()]
        parts += [a.info["content"] for a in doc[0].annots()]
        parts += [str(w.field_value) for w in doc[0].widgets()]
        parts += [t[1] for t in doc.get_toc()]
        parts += [link.get("uri", "") for link in doc[0].get_links()]
        return "\n".join(parts)


def test_pdf_hidden_places(hidden_pdf, tmp_path):
    scan = scan_pdf(hidden_pdf)
    places = {f.where for f in scan.findings}
    assert {"1쪽 메모", "1쪽 입력 칸", "1쪽 링크", "책갈피"} <= places
    assert any("첨부 파일 1개" in n for n in scan.notes)
    # 줄이 바뀌며 끊긴 주민등록번호도 찾는다 (메모와 합쳐 2건)
    assert scan.counts["rrn"] == 2
    # 입력 칸 글이 본문 글로 한 번 더 세지지 않는다
    assert scan.counts["mobile"] == 2

    out = tmp_path / "out.pdf"
    result = mask_pdf(hidden_pdf, out)
    assert result.remaining == 0
    text = all_text(out)
    for secret in ("1234567", TEL, TEL2, "hong@"):
        assert secret not in text, secret
    with fitz.open(out) as doc:
        assert doc.embfile_count() == 0
        assert doc[0].get_text().count("본문 문장입니다") == 1
    assert any("첨부 파일 1개를 지웠습니다" in n for n in result.notes)


def test_pdf_line_split_masks_both_lines(hidden_pdf, tmp_path):
    out = tmp_path / "out.pdf"
    mask_pdf(hidden_pdf, out, MaskOptions(partial=True))
    text = fitz.open(out)[0].get_text()
    assert "900101-" in text and "1234567" not in text and "입니다" in text


def test_xlsx_side_parts(tmp_path):
    src = tmp_path / "book.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "선택"
    dv = DataValidation(type="list", formula1=f'"홍길동,{TEL}"', prompt=f"문의 {TEL2}")
    ws.add_data_validation(dv)
    dv.add("B1")
    wb.defined_names["담당자"] = DefinedName("담당자", attr_text=f'"{TEL2}"')
    wb.save(src)

    from pdf_masker.excel import mask_xlsx

    result = mask_xlsx(src, tmp_path / "out.xlsx", MaskOptions(keywords=["홍길동"]))
    assert result.remaining == 0
    with zipfile.ZipFile(tmp_path / "out.xlsx") as z:
        xml = "".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
    for secret in ("홍길동", TEL, TEL2):
        assert secret not in xml, secret


def test_hwpx_master_page(tmp_path):
    src = tmp_path / "doc.hwpx"
    ns = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"'
    body = f'<hs:sec {ns}><hp:p><hp:run><hp:t>본문</hp:t></hp:run></hp:p></hs:sec>'
    master = f'<hm:masterPage {ns}><hp:p><hp:run><hp:t>담당 {TEL}</hp:t></hp:run></hp:p></hm:masterPage>'
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section0.xml", body)
        z.writestr("Contents/masterpage0.xml", master)
    result = mask_hwpx(src, tmp_path / "out.hwpx")
    assert result.remaining == 0 and result.pages == 1
    assert [f.where for f in result.findings] == ["바탕쪽"]
    assert TEL not in zipfile.ZipFile(tmp_path / "out.hwpx").read("Contents/masterpage0.xml").decode()
