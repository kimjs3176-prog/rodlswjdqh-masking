"""PDF 편집."""
import base64
import io
import time

import pymupdf
import pytest
from PIL import Image

from worknote import editpdf
from worknote.doctools import Jobs


def make(path, pages=3, rotate=0, **save):
    with pymupdf.open() as doc:
        for n in range(pages):
            p = doc.new_page(width=400, height=600)
            p.insert_text((50, 100), f"first{n}", fontsize=14)
            p.insert_text((50, 116), f"second{n}", fontsize=14)
            w = pymupdf.Widget()
            w.field_name, w.field_type, w.field_value, w.rect = f"box{n}", pymupdf.PDF_WIDGET_TYPE_TEXT, f"field{n}", pymupdf.Rect(50, 300, 200, 320)
            p.add_widget(w)
            p.set_rotation(rotate)
        doc.set_toc([[1, f"part{n}", n + 1] for n in range(pages)])
        x = doc.get_new_xref()
        doc.update_object(x, f"<</Type/StructTreeRoot/K[<</S/P/Pg {doc[pages - 1].xref} 0 R/ActualText(first{pages - 1})>>]>>")
        doc.xref_set_key(doc.pdf_catalog(), "StructTreeRoot", f"{x} 0 R")
        doc.save(path, **save)
    return str(path)


def keep(n, turn=0, *items):
    return {"from": n, "turn": turn, "items": list(items)}


def edit(tmp_path, src, pages, images=None):
    out = tmp_path / "out.pdf"
    r = editpdf.save(src, "", pages, images or {}, str(out))
    return pymupdf.open("pdf", out.read_bytes()), r          # 윈도우에서 같은 이름으로 다시 저장할 수 있게 파일은 놓아 둔다


def everything(doc):
    """파일 안의 모든 객체와 풀어 놓은 스트림."""
    return b"\n".join(doc.xref_object(x, compressed=True).encode() + (doc.xref_stream(x) or b"" if doc.xref_is_stream(x) else b"") for x in range(1, doc.xref_length()))


def test_order_turn_drop_and_blank(tmp_path):
    src = make(tmp_path / "가.pdf")
    doc, r = edit(tmp_path, src, [keep(1, 90), {"from": None, "w": 300, "h": 200, "items": []}, keep(0)])
    assert r["pages"] == 3 and [p.rotation for p in doc] == [90, 0, 0] and doc[1].rect.width == 300
    assert "first1" in doc[0].get_text() and "first0" in doc[2].get_text() and [t[1:] for t in doc.get_toc()] in ([["part0", 3], ["part1", 1]], [["part1", 1], ["part0", 3]])
    left = everything(doc)
    for word in (b"first2", b"first2".hex().encode(), b"field2", b"box2"):       # 뺀 쪽의 글과 입력 칸은 파일에도 없다
        assert word not in left
    assert [w.field_value for p in doc for w in p.widgets()] == ["field1", "field0"]


@pytest.mark.parametrize("rotate", [0, 90, 180, 270])
def test_items_land_where_they_were_put(tmp_path, rotate):
    src = make(tmp_path / "가.pdf", 1, rotate)
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), (0, 0, 255)).save(buf, "PNG")
    items = [{"type": "text", "t": 90, "x": 0.5, "y": 0.5, "size": 20, "color": "#ff0000", "text": "한글 ABC\n둘째"},
             {"type": "image", "t": 90, "box": [0.1, 0.8, 0.2, 0.9], "image": "a"},
             {"type": "mark", "t": 90, "box": [0.7, 0.1, 0.9, 0.2], "color": "#ffe14a"},
             {"type": "pen", "t": 0, "points": [[0.3, 0.9], [0.6, 0.9]], "color": "#00ff00", "width": 6}]
    doc, _ = edit(tmp_path, src, [keep(0, 90, *items)], {"a": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()})
    page = doc[0]
    w, h = page.rect.width, page.rect.height
    assert page.rotation == (rotate + 90) % 360 and "한글 ABC" in page.get_text() and "둘째" in page.get_text()
    found = page.search_for("한글")[0] * page.rotation_matrix
    assert abs(found.x0 / w - 0.5) < 0.02 and 0.48 < found.y0 / h < 0.53 and found.width > found.height * 0.8
    pix = page.get_pixmap()
    assert pix.pixel(int(w * 0.15), int(h * 0.85)) == (0, 0, 255)
    r, g, b = pix.pixel(int(w * 0.8), int(h * 0.15))
    assert r > 240 and g > 230 and b < 220
    assert pix.pixel(int(w * 0.1), int(h * 0.45)) == (0, 255, 0)             # 돌리기 전에 그은 줄은 쪽과 함께 돌아갔다


def test_changed_and_erased_words_are_really_gone(tmp_path):
    src = make(tmp_path / "가.pdf", 1)
    line = next(x for x in editpdf.lines(src, "", 0, 0) if x["text"] == "first0")
    assert line["size"] == 14 and line["color"] == "#000000"
    doc, _ = edit(tmp_path, src, [keep(0, 0, {"type": "text", **line, "text": "바꾼 글"})])
    text = doc[0].get_text()
    assert "바꾼 글" in text and "first0" not in text and "second0" in text        # 바로 아랫줄은 그대로
    assert abs(doc[0].search_for("바꾼")[0].y1 - 100) < 8
    doc, _ = edit(tmp_path, src, [keep(0, 0, {"type": "erase", "box": [0, 0.1, 0.6, 0.6]})])
    assert doc[0].get_text().strip() == "" and not list(doc[0].widgets()) and b"field0" not in everything(doc)


def test_lines_follow_the_turned_page(tmp_path):
    src = make(tmp_path / "가.pdf", 1, 90)
    assert not editpdf.lines(src, "", 0, 0)
    line = next(x for x in editpdf.lines(src, "", 0, 270) if x["text"] == "first0")
    assert abs(line["x"] - 50 / 400) < 0.01
    assert editpdf.picture(src, "", 0, 90, 200)["image"].startswith("data:image/png")
    assert editpdf.info(src)["pages"] == [[600, 400]]


def test_bad_requests(tmp_path):
    src = make(tmp_path / "가.pdf", 2)
    for pages in ([], [keep(5)], [keep(0), keep(0)], [keep(0, 0, {"type": "mark", "box": [0, 0, float("nan"), 1]})]):
        with pytest.raises(ValueError):
            editpdf.save(src, "", pages, {}, str(tmp_path / "x.pdf"))
    (tmp_path / "깨짐.pdf").write_bytes(b"nope")
    with pytest.raises(ValueError, match="망가"):
        editpdf.info(str(tmp_path / "깨짐.pdf"))


def run(path, options, files=None):
    jobs = Jobs()
    job = jobs.start("edit", [path], options, files)["job"]
    for _ in range(600):
        r = jobs.poll(job)
        if r["done"]:
            return r["items"][0]
        time.sleep(0.05)
    raise AssertionError("끝나지 않음")


def test_job_saves_beside_the_original(tmp_path):
    from worknote.doctools import _stamp

    src = make(tmp_path / "가.pdf", 2, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="o")
    before, options = open(src, "rb").read(), {"pages": [keep(1)], "images": {}, "stamp": _stamp(src)}
    r = run(src, options)
    assert r["status"] == "오류" and r["locked"]
    r = run(src, options, {src: {"password": "1234"}})
    assert r["status"] == "완료" and r["result"]["name"] == "가_편집.pdf" and r["result"]["pages"] == 1
    with pymupdf.open(r["result"]["output"]) as doc:
        assert not doc.needs_pass and "first1" in doc[0].get_text()
    assert run(src, options, {src: {"password": "1234"}})["result"]["name"] == "가_편집 (2).pdf"
    assert "바뀌었" in run(src, {**options, "stamp": "x"})["error"] and open(src, "rb").read() == before
