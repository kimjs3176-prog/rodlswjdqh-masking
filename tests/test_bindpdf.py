"""PDF 합치기·나누기."""
import io
import time

import pymupdf
import pytest
from PIL import Image

from worknote.bindpdf import parse_pages
from worknote.doctools import Jobs


def pdf(path, pages, word, **save):
    doc = pymupdf.open()
    for n in range(pages):
        doc.new_page().insert_text((72, 72), f"{word}{n + 1}")
    if pages > 2:
        doc.set_toc([[1, "first", 1], [2, "inner", 2], [1, "third", 3]])
    doc.save(path, **save)
    return str(path)


def run(paths, options=None, files=None):
    jobs = Jobs()
    job = jobs.start("bind", paths, options or {}, files)["job"]
    for _ in range(300):
        r = jobs.poll(job)
        if r["done"]:
            return r
        time.sleep(0.05)
    raise AssertionError("끝나지 않음")


def words(path):
    with pymupdf.open(path) as doc:
        return [p.get_text().strip() for p in doc]


def test_parse_pages():
    assert parse_pages("", 3) == [0, 1, 2] and parse_pages("1-3, 5쪽, 8-", 9) == [0, 1, 2, 4, 7, 8] and parse_pages("-2,끝", 4) == [0, 1, 3]
    assert parse_pages("3~1", 3) == [2, 1, 0] and parse_pages("2,2", 2) == [1, 1]
    for bad in ("0", "4", "a", "1-2-3", "-", "1.5", "2-9"):
        with pytest.raises(ValueError):
            parse_pages(bad, 3)


def test_join_in_order_with_pages_turn_and_pictures(tmp_path):
    a, b = pdf(tmp_path / "가.pdf", 3, "A"), pdf(tmp_path / "나.pdf", 4, "B")
    shot = Image.new("RGB", (400, 200), "red")
    exif = Image.Exif()
    exif[0x0112] = 6                              # 세로로 들고 찍은 사진
    shot.save(tmp_path / "사진.jpg", exif=exif)
    Image.new("RGBA", (300, 100), (0, 0, 255, 90)).save(tmp_path / "그림.png")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    r = run([b, str(tmp_path / "사진.jpg"), a, str(tmp_path / "그림.png")], files={b: {"pages": "3-4, 1", "turn": 90}})
    assert [i["status"] for i in r["items"]] == ["완료"] * 4 and r["result"]["name"] == "나_합침.pdf" and r["result"]["pages"] == 8
    assert words(r["result"]["output"]) == ["B3", "B4", "B1", "", "A1", "A2", "A3", ""]
    with pymupdf.open(r["result"]["output"]) as doc:
        assert [doc[i].rotation for i in (0, 1, 2, 4)] == [90, 90, 90, 0]
        assert doc[3].rect.height > doc[3].rect.width and doc[7].rect.width > doc[7].rect.height
        w = doc[3].get_image_info()[0]["bbox"]
        assert w[3] - w[1] > w[2] - w[0]
        assert doc.get_toc() == [[1, "나", 1], [2, "first", 3], [2, "third", 1], [1, "사진", 4], [1, "가", 5], [2, "first", 5], [3, "inner", 6], [2, "third", 7], [1, "그림", 8]]
    assert all((tmp_path / n).read_bytes() == data for n, data in before.items())
    assert run([b, a])["result"]["name"] == "나_합침 (2).pdf" and run([a, b], {"name": "붙임 1/2.pdf"})["result"]["name"] == "붙임 1_2.pdf"


def test_one_file(tmp_path):
    a = pdf(tmp_path / "가.pdf", 3, "A")
    r = run([a], files={a: {"pages": "2"}})
    assert r["result"]["name"] == "가_쪽고름.pdf" and words(r["result"]["output"]) == ["A2"]
    Image.new("L", (30, 60)).save(tmp_path / "스캔.tif", save_all=True, append_images=[Image.new("L", (30, 60))])
    r = run([str(tmp_path / "스캔.tif")])
    assert r["result"]["name"] == "스캔.pdf" and r["result"]["pages"] == 2


def test_split(tmp_path):
    a, b = pdf(tmp_path / "가.pdf", 5, "A"), pdf(tmp_path / "나.pdf", 1, "B")
    r = run([a, b], {"every": 2})
    folder = tmp_path / "가_나눔"
    assert sorted(p.name for p in folder.iterdir()) == ["가_1-2쪽.pdf", "가_3-4쪽.pdf", "가_5쪽.pdf"] and words(folder / "가_3-4쪽.pdf") == ["A3", "A4"]
    assert r["items"][0]["result"]["files"] == 3 and (tmp_path / "나_나눔" / "나_1쪽.pdf").exists()
    assert run([a], {"every": 1}, {a: {"pages": "2,4"}})["result"]["name"] == "가_나눔 (2)"
    assert sorted(p.name for p in (tmp_path / "가_나눔 (2)").iterdir()) == ["가_2쪽.pdf", "가_4쪽.pdf"]


def test_problems_leave_nothing_behind(tmp_path):
    a = pdf(tmp_path / "가.pdf", 2, "A")
    locked = pdf(tmp_path / "잠금.pdf", 2, "L", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="o")
    (tmp_path / "깨짐.pdf").write_bytes(b"%PDF-1.4 nope")
    (tmp_path / "글.txt").write_text("x")
    had = sorted(p.name for p in tmp_path.iterdir())
    for paths, files, at, word in (([a, locked], {}, 1, "암호"), ([a, locked], {locked: {"password": "x"}}, 1, "맞지 않"), ([str(tmp_path / "깨짐.pdf"), a], {}, 0, "망가"),
                                   ([a, locked], {a: {"pages": "9"}}, 0, "9쪽은 없습니다"), ([a, str(tmp_path / "없음.pdf")], {}, 1, "찾을 수 없"), ([a, str(tmp_path / "글.txt")], {}, 1, "다룰 수 없는")):
        r = run(paths, files=files)
        assert r["items"][at]["status"] == "오류" and word in r["items"][at]["error"] and r["items"][1 - at]["status"] == "취소됨" and r["result"] is None
        assert r["items"][at]["locked"] == ("암호" in word or "맞지" in word)
    assert sorted(p.name for p in tmp_path.iterdir()) == had
    r = run([a, locked], files={locked: {"password": "1234"}})
    assert words(r["result"]["output"]) == ["A1", "A2", "L1", "L2"]
    r = run([str(tmp_path / "깨짐.pdf"), a], {"every": 1})
    assert [i["status"] for i in r["items"]] == ["오류", "완료"]


def test_pages_split_by_spaces():
    assert parse_pages("1 3", 20) == [0, 2] and parse_pages("1쪽 3쪽", 20) == [0, 2] and parse_pages("2 - 4, 6 ~ 7쪽", 9) == [1, 2, 3, 5, 6]


def test_grey_picture_with_16_bits_and_cut_jpeg(tmp_path):
    from worknote.bindpdf import _pictures

    im = Image.new("I;16", (200, 20))
    im.putdata([x * 65535 // 199 for _ in range(20) for x in range(200)])
    im.save(tmp_path / "a.png")
    data = next(iter(_pictures(str(tmp_path / "a.png"))))[0]
    row = Image.open(io.BytesIO(data)).convert("L")
    assert row.getpixel((5, 5)) < 20 and 110 < row.getpixel((100, 5)) < 145 and row.getpixel((195, 5)) > 240
    Image.effect_noise((400, 400), 60).save(tmp_path / "b.jpg")
    raw = (tmp_path / "b.jpg").read_bytes()
    (tmp_path / "b.jpg").write_bytes(raw[:len(raw) // 2])
    with pytest.raises(OSError):
        list(_pictures(str(tmp_path / "b.jpg")))


def test_split_names_follow_the_chosen_order(tmp_path):
    from worknote.bindpdf import split

    with pymupdf.open() as doc:
        for _ in range(6):
            doc.new_page()
        doc.save(tmp_path / "가.pdf")
    made = split({"path": str(tmp_path / "가.pdf"), "pages": "6,1,2,4"}, 2, str(tmp_path), str(tmp_path / "log"))["files"]
    assert made == ["가_1번째_6,1쪽.pdf", "가_2번째_2,4쪽.pdf"]
