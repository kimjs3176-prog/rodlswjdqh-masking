# SPDX-License-Identifier: AGPL-3.0-or-later
"""선이 그어진 표의 스캔, 눕거나 뒤집힌 스캔, 여러 칸에 나눠 적은 번호. 모두 지어낸 값이다."""

import re
import zipfile

import pymupdf
import pytest

from pdf_masker import ocr
from pdf_masker.masker import mask_file, scan_file

needs_ocr = pytest.mark.skipif(ocr.tessdata_dir() is None, reason="OCR 언어 데이터가 없다")
RRN = "900101-1234567"


def scan_of(path, turn=0, head=False, rotate=0, more=False):
    """선이 있는 명단을 그림으로 찍어 turn 만큼 돌린 PDF."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=842, height=595)
        for y, row in enumerate([("성명", "부서", "주민등록번호", "연락처"), ("홍길동", "총무과", RRN, "010-1234-5678"), ("김가람", "기획과", "850304-2234567", "010-2345-6789")]):
            for x, text in enumerate(row):
                box = pymupdf.Rect(40 + x * 190, 60 + y * 24, 230 + x * 190, 84 + y * 24)
                page.draw_rect(box, fill=(0.1, 0.2, 0.4) if head and not y else None)
                page.insert_text((box.x0 + 5, box.y1 - 7), text, fontname="korea", fontsize=12, color=(1, 1, 1) if head and not y else (0, 0, 0))
        page.insert_text((40, 200), "참석자 명단을 위와 같이 제출합니다", fontname="korea", fontsize=13)
        pix = page.get_pixmap(dpi=200)
    with pymupdf.open() as doc:
        wide = turn % 180 == 0
        page = doc.new_page(width=842 if wide else 595, height=595 if wide else 842)
        page.insert_image(page.rect, pixmap=pix, rotate=turn)
        page.set_rotation(rotate)
        doc.save(path)


@needs_ocr
@pytest.mark.parametrize("turn, head, rotate", [(0, False, 0), (0, True, 0), (90, False, 0), (180, False, 0), (270, False, 0), (90, False, 270)])
def test_ruled_and_turned_scans(tmp_path, turn, head, rotate):
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    scan_of(src, turn, head, rotate)
    result = mask_file(src, dst)
    assert result.counts["rrn"] == 2 and result.counts["mobile"] == 2 and result.counts["name"] == 2, result.counts
    assert result.remaining == 0 and not scan_file(dst).findings
    with pymupdf.open(src) as a, pymupdf.open(dst) as b:           # 찾은 자리만 검게 칠하고 나머지는 그대로다
        one, two = (d[0].get_pixmap(dpi=40, colorspace=pymupdf.csGRAY).samples for d in (a, b))
        assert 0.01 < sum(p - q > 90 for p, q in zip(one, two)) / len(one) < 0.12


def test_big_letters_and_dark_bands_are_kept():
    from PIL import Image, ImageDraw

    img = Image.new("L", (2480, 600), 255)
    draw = ImageDraw.Draw(img)
    draw.rectangle((100, 100, 2300, 104), fill=0)                  # 선
    draw.rectangle((100, 200, 2300, 280), fill=30)                 # 칠한 머리글 줄
    draw.rectangle((100, 400, 190, 412), fill=0)                   # 큰 글자의 획
    out = ocr.without_rules(img)
    assert out.getpixel((1000, 102)) == 255 and out.getpixel((1000, 240)) == 30 and out.getpixel((140, 406)) == 0


def docx_of(path, rows, spans=()):
    import docx

    word = docx.Document()
    table = word.add_table(rows=len(rows), cols=max(map(len, rows)))
    for y, row in enumerate(rows):
        for x, text in enumerate(row):
            table.cell(y, x).text = text
    for a, b in spans:
        table.cell(*a).merge(table.cell(*b))
    word.save(path)


def body(path):
    with zipfile.ZipFile(path) as z:
        return "|".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)<", z.read("word/document.xml").decode()))


@pytest.mark.parametrize("rows, spans, kind", [
    ([["주민등록번호", "900101", "-", "1234567"]], (), "rrn"),
    ([["주민등록번호", "900101", "1234567"]], (), "rrn"),
    ([["성명", "주민등록번호", ""], ["홍길동", "900101", "1234567"]], (((0, 1), (0, 2)),), "rrn"),
    ([["주민번호", *RRN]], (), "rrn"),
    ([["비고", "010", "1234", "5678"]], (), "mobile"),
    ([["계좌번호", "110", "123", "456789"]], (), "account")])
def test_numbers_split_over_cells(tmp_path, rows, spans, kind):
    docx_of(tmp_path / "a.docx", rows, spans)
    result = mask_file(tmp_path / "a.docx", tmp_path / "b.docx")
    assert result.counts[kind] == 1 and result.remaining == 0
    assert not re.search(r"\d", body(tmp_path / "b.docx")), body(tmp_path / "b.docx")


def test_plain_figures_in_cells_are_kept(tmp_path):
    docx_of(tmp_path / "a.docx", [["수량", "120", "1500", "3000"], ["연도", "2024", "2025", "2026"], ["금액", "900101", "1234567", ""], ["1", "2", "3", "4"]])
    assert not mask_file(tmp_path / "a.docx", tmp_path / "b.docx").findings
    assert "900101|1234567" in body(tmp_path / "b.docx")
