"""미리보기에서 사람이 고친 내용(빼기·직접 추가)이 마스킹에 반영되는지."""

import pymupdf as fitz
import pytest

from pdf_masker.masker import MaskOptions, mask_file, scan_pdf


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


@pytest.mark.parametrize("line, clip, secret", [
    ("900101-1234568", "68", "900101-12345"), ("010-1234-5678", "78", "1234-56"), ("hong.gildong@example.com", "com", "gildong"),
    ("성명: 홍길동", "성명", "홍길동"), ("생년월일: 1990-01-01", "생년", "1990-01-01")])
def test_added_box_over_part_of_a_value_still_masks_the_rest(tmp_path, line, clip, secret):
    """직접 더한 상자가 번호나 이름표에 일부만 걸쳐도 나머지를 남기지 않는다."""
    src, out = tmp_path / "a.pdf", tmp_path / "out.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((72, 100), line, fontname="korea")
        doc.save(src)
    with fitz.open(src) as doc:
        r = doc[0].search_for(clip)[0]
    result = mask_file(src, out, overrides={0: {"add": [[r.x0 + r.width * .2, r.y0, r.x1 + 1, r.y1]]}})
    with fitz.open(out) as doc:
        assert secret not in doc[0].get_text()
    assert result.remaining == 0 and result.counts["manual"] == 1


def test_exclusion_from_other_settings_is_ignored(tmp_path):
    """'일부만 가리기'로 검사할 때 뺀 자리가, 전부 가릴 때의 더 넓은 자리를 덮지 않는다."""
    src, out = tmp_path / "a.pdf", tmp_path / "out.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((72, 100), "900101-1234568")
        doc.save(src)
    part = scan_pdf(src, MaskOptions(partial=True)).findings[0]
    result = mask_file(src, out, MaskOptions(), overrides={0: {"exclude": [list(r) for r in part.rects]}})
    with fitz.open(out) as doc:
        assert "900101" not in doc[0].get_text()
    assert result.skipped == 0
    result = mask_file(src, tmp_path / "p.pdf", MaskOptions(partial=True), overrides={0: {"exclude": [list(r) for r in part.rects]}})
    assert result.skipped == 1 and result.remaining == 0


@pytest.mark.parametrize("rotation", [0, 90])
def test_added_box_removes_stamps_and_fields(tmp_path, rotation):
    """도장·서명 주석과 입력 칸은 쪽 위에 따로 그려진다. 상자에 걸치면 지우고, 떨어진 것은 둔다."""
    src, out = tmp_path / "a.pdf", tmp_path / "out.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        page.add_stamp_annot(fitz.Rect(100, 100, 220, 150))
        page.add_ink_annot([[(300, 110), (340, 140), (380, 105)]])
        page.add_stamp_annot(fitz.Rect(100, 600, 220, 650))
        for name, y in (("a", 200), ("b", 700)):
            w = fitz.Widget()
            w.field_name, w.field_type, w.rect, w.field_value = name, fitz.PDF_WIDGET_TYPE_TEXT, fitz.Rect(100, y, 300, y + 20), f"Value {name}"
            page.add_widget(w)
        page.set_rotation(rotation)
        doc.save(src)
    result = mask_file(src, out, overrides={0: {"add": [[110, 110, 390, 140], [100, 205, 200, 215]]}})
    with fitz.open(out) as doc:
        page = doc[0]
        assert [a.type[1] for a in page.annots()] == ["Stamp"] and [w.field_name for w in page.widgets()] == ["b"]
        assert "Value a" not in page.get_text()
    assert any("3개를 지웠습니다" in n for n in result.notes)


def test_added_box_warns_about_drawn_signature_sticking_out(tmp_path):
    src = tmp_path / "a.pdf"
    with fitz.open() as doc:
        doc.new_page().draw_bezier((100, 100), (150, 60), (200, 160), (300, 100))
        doc.save(src)
    small = mask_file(src, tmp_path / "1.pdf", overrides={0: {"add": [[90, 60, 200, 160]]}})
    whole = mask_file(src, tmp_path / "2.pdf", overrides={0: {"add": [[80, 50, 320, 180]]}})
    assert any("상자를 넓혀" in n for n in small.notes) and not whole.notes
