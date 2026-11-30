"""문서에 붙여 넣은 그림(신분증 사본 등) 속 개인정보를 글자 인식으로 찾아 가리는지."""

import io
import zipfile

import openpyxl
import pymupdf as fitz
import pytest

from pdf_masker.masker import MaskOptions, mask_file, scan_file

PII = ["성명: 홍길동", "주민등록번호: 900101-1234567", "휴대전화: 010-1234-5678"]


def picture(fmt="png") -> bytes:
    """개인정보가 적힌 그림 (스캔한 신청서를 흉내 냄)."""
    doc = fitz.open()
    page = doc.new_page(width=360, height=140)
    for i, line in enumerate(PII):
        page.insert_text((14, 36 + i * 36), line, fontname="korea", fontsize=16)
    pix = page.get_pixmap(dpi=150)
    return pix.tobytes(fmt)


def ocr_of(data: bytes) -> str:
    from pdf_masker import ocr

    pix = fitz.Pixmap(data)
    doc = fitz.open()
    page = doc.new_page(width=pix.width * 72 / ocr.DPI, height=pix.height * 72 / ocr.DPI)
    page.insert_image(page.rect, pixmap=pix)
    return page.get_text(textpage=ocr.ocr_textpage(page))


def media_of(path, prefix) -> list[bytes]:
    with zipfile.ZipFile(path) as z:
        return [z.read(n) for n in z.namelist() if n.startswith(prefix)]


def check_masked(images: list[bytes]) -> None:
    assert images, "그림이 결과 파일에 남아 있어야 한다"
    text = "".join(ocr_of(d) for d in images)
    for secret in ("1234567", "1234-5678", "홍길동"):
        assert secret not in text.replace(" ", ""), secret


def test_hwpx_picture(tmp_path):
    src = tmp_path / "doc.hwpx"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("Contents/section0.xml", '<hs:sec xmlns:hp="p"><hp:p><hp:run><hp:t>본문</hp:t></hp:run></hp:p></hs:sec>')
        z.writestr("BinData/image1.png", picture("png"))
        z.writestr("BinData/image2.jpg", picture("jpeg"))
    scan = scan_file(src)
    assert {f.kind for f in scan.findings} >= {"name", "rrn", "mobile"}
    out = tmp_path / "out.hwpx"
    result = mask_file(src, out)
    assert result.remaining == 0
    assert any("그림 2개의 글자를 인식" in n for n in result.notes)
    check_masked(media_of(out, "BinData/"))


def test_xlsx_picture_is_kept_and_masked(tmp_path):
    from openpyxl.drawing.image import Image

    src = tmp_path / "book.xlsx"
    wb = openpyxl.Workbook()
    wb.active["A1"] = "첨부"
    wb.active.add_image(Image(io.BytesIO(picture())), "B2")
    wb.save(src)
    out = tmp_path / "out.xlsx"
    result = mask_file(src, out)
    assert result.remaining == 0 and result.counts["rrn"] == 1
    check_masked(media_of(out, "xl/media/"))


def test_docx_picture(tmp_path):
    docx = pytest.importorskip("docx")
    src = tmp_path / "a.docx"
    d = docx.Document()
    d.add_paragraph("신분증 사본")
    d.add_picture(io.BytesIO(picture()))
    d.save(src)
    out = tmp_path / "out.docx"
    result = mask_file(src, out)
    assert result.remaining == 0 and {"rrn", "mobile"} <= set(result.counts)
    check_masked(media_of(out, "word/media/"))
    docx.Document(out)  # 워드 형식이 깨지지 않았는지


def test_ocr_off_skips_pictures(tmp_path):
    src = tmp_path / "doc.hwpx"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("Contents/section0.xml", '<hs:sec xmlns:hp="p"></hs:sec>')
        z.writestr("BinData/image1.png", picture())
    result = mask_file(src, tmp_path / "out.hwpx", MaskOptions(ocr=False))
    assert result.findings == []
    assert any("OCR)이 꺼져 있어" in n for n in result.notes)
