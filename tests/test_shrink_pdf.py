# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF 용량 줄이기."""

import io
import threading

import pytest

pymupdf = pytest.importorskip("pymupdf")
from PIL import Image  # noqa: E402

from test_shrink import photo, screenshot  # noqa: E402
from worknote import shrink_pdf  # noqa: E402
from worknote.shrink import Cancelled, shrink_file  # noqa: E402


def encoded(img, fmt="PNG", **kw) -> bytes:
    buf = io.BytesIO()
    img.save(buf, fmt, **kw)
    return buf.getvalue()


def make(path, *pictures, form=False, **save):
    """그림마다 6×4 인치 칸에 하나씩 넣은 PDF. 글·링크·책갈피도 있다."""
    doc = pymupdf.open()
    for n, data in enumerate(pictures or [photo(2400, 1600, "JPEG")]):
        page = doc.new_page()
        page.insert_text((72, 50), f"Report page {n + 1}")
        page.insert_image(pymupdf.Rect(72, 72, 72 + 432, 72 + 288), stream=data)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(72, 40, 200, 56), "uri": "https://example.com/"})
    if form:
        w = pymupdf.Widget()
        w.field_name, w.field_type, w.rect = "name", pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.Rect(72, 500, 300, 520)
        doc[0].add_widget(w)
    doc.set_toc([[1, "Start", 1]])
    doc.set_metadata({"title": "Quarterly"})
    doc.save(str(path), **save)
    return path


def pictures(path):
    with pymupdf.open(str(path)) as doc:
        return [doc.extract_image(i[0]) for page in doc for i in page.get_images()]


def test_photo_is_resized_and_document_kept(tmp_path):
    src = make(tmp_path / "보고서.pdf")
    before = src.read_bytes()
    r = shrink_file(src)
    assert r.output.name == "보고서_용량줄임.pdf" and r.after < r.before * 0.5 and (r.images, r.recoded, r.resized) == (1, 1, 1)
    assert src.read_bytes() == before
    (img,) = pictures(r.output)
    assert img["ext"] == "jpeg" and (img["width"], img["height"]) == (1200, 800)          # 6인치 × 200dpi
    with pymupdf.open(str(r.output)) as doc:
        assert "Report page 1" in doc[0].get_text() and doc.get_toc() == [[1, "Start", 1]]
        assert doc[0].get_links()[0]["uri"] == "https://example.com/" and doc.metadata["title"] == "Quarterly"


def test_screenshot_stays_sharp_and_png_photo_becomes_jpeg(tmp_path):
    r = shrink_file(make(tmp_path / "a.pdf", screenshot(2400, 1600), photo(2400, 1600, "PNG")), preset="quality")
    shot, pic = pictures(r.output)
    assert shot["ext"] == "png" and pic["ext"] == "jpeg" and shot["width"] == pic["width"] == 1800


def test_transparency_kept(tmp_path):
    r = shrink_file(make(tmp_path / "a.pdf", photo(2400, 1600, alpha=True)))
    with pymupdf.open(str(r.output)) as doc:
        (item,) = doc[0].get_images()
        assert item[1] and item[2:4] == (1200, 800)              # 투명도 그림이 남아 있고 본 그림이 줄었다
        assert doc.extract_image(item[1])["width"] == 1200


def test_bilevel_cmyk_and_small_pictures_are_left(tmp_path):
    scan = encoded(Image.open(io.BytesIO(screenshot(2400, 1600))).convert("1"))
    cmyk = encoded(Image.open(io.BytesIO(photo(1800, 1200))).convert("CMYK"), "JPEG", quality=95)
    src = make(tmp_path / "a.pdf", scan, cmyk, photo(300, 200, "JPEG"), photo(2400, 1600, "JPEG"))
    r = shrink_file(src)
    assert [bool(d.note) for d in r.details] == [True, True, True, False], r.details
    assert "흑백" in r.details[0].note and "특수한" in r.details[1].note and "작은 그림" in r.details[2].note
    assert r.details[3].name == "4쪽 그림 1"


def test_target_size(tmp_path):
    src = make(tmp_path / "a.pdf", *[photo(2400, 1600, "JPEG")] , photo(2100, 1400, "JPEG"))
    r = shrink_file(src, target_mb=0.3)
    assert r.target_reached and r.output.stat().st_size <= 0.3 * 1024 * 1024
    r = shrink_file(src, target_mb=0.001)
    assert not r.target_reached and r.output


def test_nothing_to_gain_makes_no_file(tmp_path):
    first = shrink_file(make(tmp_path / "a.pdf"))
    again = shrink_file(first.output)
    assert again.output is None and sorted(p.name for p in tmp_path.iterdir()) == ["a.pdf", "a_용량줄임.pdf"]


def test_protected_signed_and_broken_files(tmp_path):
    locked = make(tmp_path / "locked.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="5678")
    with pytest.raises(ValueError, match="암호"):
        shrink_file(locked)
    closed = make(tmp_path / "closed.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="5678", permissions=pymupdf.PDF_PERM_PRINT)
    with pytest.raises(ValueError, match="고치지 못하게"):
        shrink_file(closed)
    with pymupdf.open(str(make(tmp_path / "s.pdf", form=True))) as doc:
        doc.xref_set_key(doc.pdf_catalog(), "AcroForm/SigFlags", "3")
        doc.save(str(tmp_path / "signed.pdf"))
    with pytest.raises(ValueError, match="전자서명"):
        shrink_file(tmp_path / "signed.pdf")
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf" * 100)
    with pytest.raises(ValueError, match="손상"):
        shrink_file(tmp_path / "bad.pdf")
    assert not list(tmp_path.glob("*_용량줄임*"))


def test_form_fields_kept(tmp_path):
    r = shrink_file(make(tmp_path / "a.pdf", form=True))
    with pymupdf.open(str(r.output)) as doc:
        assert [w.field_name for w in doc[0].widgets()] == ["name"]


def test_broken_result_is_not_saved(tmp_path, monkeypatch):
    src = make(tmp_path / "a.pdf")
    real = shrink_pdf._write

    def wrong(doc, x, img, data, how, parms):
        dark = Image.new(img.mode, img.size)
        real(doc, x, dark, shrink_pdf._jpeg(dark, 80), "/DCTDecode", "null")

    monkeypatch.setattr(shrink_pdf, "_write", wrong)
    with pytest.raises(ValueError, match="모습"):
        shrink_file(src)
    assert [p.name for p in tmp_path.iterdir()] == ["a.pdf"]


def test_cancel(tmp_path):
    stop = threading.Event()
    stop.set()
    with pytest.raises(Cancelled):
        shrink_file(make(tmp_path / "a.pdf"), cancel=stop)
    assert [p.name for p in tmp_path.iterdir()] == ["a.pdf"]
