"""미리보기에서 사람이 고친 내용(빼기·직접 추가)이 마스킹에 반영되는지."""

import pymupdf as fitz

from pdf_masker.masker import mask_file, scan_pdf


def make_pdf(path):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), "대표 063-919-1234", fontname="korea")
    page.insert_text((72, 130), "담당 010-1234-5678", fontname="korea")
    page.insert_text((72, 160), "도장 찍힌 자리", fontname="korea")
    doc.save(path)
    doc.close()


def test_exclude_and_add(tmp_path):
    src = tmp_path / "a.pdf"
    make_pdf(src)
    scan = scan_pdf(src)
    phone = next(f for f in scan.findings if f.kind == "phone")
    assert phone.rects  # 미리보기에 그릴 사각형이 있다

    stamp = [70, 148, 200, 166]
    overrides = {0: {"exclude": [list(r) for r in phone.rects], "add": [stamp]}}
    out = tmp_path / "out.pdf"
    result = mask_file(src, out, overrides=overrides)

    text = fitz.open(out)[0].get_text()
    assert "063-919-1234" in text          # 뺀 것은 그대로
    assert "010-1234-5678" not in text     # 나머지는 가림
    assert "도장" not in text               # 직접 추가한 영역도 가림
    assert result.counts == {"mobile": 1, "manual": 1}
    assert result.remaining == 0           # 뺀 것을 '남은 것'으로 세지 않음
    assert "직접 지정한 영역: 1건" in result.summary()
