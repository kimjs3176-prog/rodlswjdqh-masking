"""사진을 스캔본으로."""
import math
import time
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageChops, ImageDraw

from worknote import photoscan
from worknote.doctools import Jobs

QUAD = [(130, 150), (760, 190), (800, 1050), (80, 1000)]


def photo(size=(900, 1200), quad=QUAD, desk=(110, 78, 50), shadow=False):
    """책상 위에 비스듬히 놓인, 누렇게 찍힌 종이."""
    img = Image.new("RGB", size, desk)
    d = ImageDraw.Draw(img)
    d.polygon(quad, fill=(214, 204, 180))
    for i in range(12):
        d.line((180, 300 + i * 45, 700, 325 + i * 45), fill=(40, 40, 40), width=7)
    d.ellipse((600, 880, 690, 970), outline=(190, 30, 30), width=8)
    if shadow:
        dark = Image.new("L", size, 255)
        ImageDraw.Draw(dark).polygon([(0, 620), (900, 520), (900, 1200), (0, 1200)], fill=150)
        img = ImageChops.multiply(img, Image.merge("RGB", [dark] * 3))
    return img


def run(paths, options=None, files=None):
    jobs = Jobs()
    job = jobs.start("photo", [str(p) for p in paths], options or {}, files)["job"]
    for _ in range(1200):
        r = jobs.poll(job)
        if r["done"]:
            return r
        time.sleep(0.05)
    raise AssertionError("끝나지 않음")


@pytest.mark.parametrize("shadow", [False, True])
def test_finds_the_whole_paper(shadow):
    found = photoscan.find_corners(photo(shadow=shadow))
    assert found and all(math.dist((x * 900, y * 1200), q) < 22 for (x, y), q in zip(found, QUAD))


def test_does_not_crop_without_a_clear_paper():
    page = Image.new("RGB", (800, 1100), "white")
    ImageDraw.Draw(page).rectangle((100, 100, 700, 400), fill=(30, 60, 160))
    assert photoscan.find_corners(page) is None and photoscan.find_corners(Image.new("RGB", (600, 600), "gray")) is None
    assert photoscan.find_corners(photo(desk=(214, 204, 180))) is None


def test_background_turns_white_and_colours_stay():
    made, quad = photoscan.enhance(photo(shadow=True))
    assert quad and 1.35 < made.height / made.width < 1.48
    w, h = made.size
    for x, y in ((0.5, 0.04), (0.04, 0.3), (0.04, 0.95), (0.5, 0.95)):       # 밝은 쪽과 그늘진 쪽
        assert min(made.getpixel((int(w * x), int(h * y)))) > 235
    colours = made.resize((w // 2, h // 2)).get_flattened_data()
    assert any(r > 120 and g < 90 and b < 90 for r, g, b in colours) and any(max(c) < 60 for c in colours)
    assert photoscan.enhance(photo(), mode="gray")[0].mode == "L"
    bw = photoscan.enhance(photo(shadow=True), mode="bw")[0]
    assert bw.mode == "1" and 0.02 < bw.convert("L").histogram()[0] / (bw.width * bw.height) < 0.25


def test_big_coloured_box_keeps_its_colour():
    page = Image.new("RGB", (900, 1200), (225, 220, 205))
    ImageDraw.Draw(page).rectangle((150, 300, 750, 800), fill=(190, 90, 60))
    r, g, b = photoscan.whiten(page).getpixel((450, 550))
    assert r > 1.6 * g and g < 150 and b < 120


def test_tilted_lines_are_levelled_and_level_ones_left_alone():
    page = Image.new("L", (900, 1200), 255)
    for i in range(20):
        ImageDraw.Draw(page).line((120, 150 + i * 45, 780, 150 + i * 45), fill=0, width=8)
    assert photoscan.tilt(page) == 0
    assert abs(photoscan.tilt(page.rotate(3, Image.Resampling.BICUBIC, fillcolor=255)) + 3) <= 0.5
    assert photoscan.tilt(Image.new("L", (400, 400), 255)) == 0


def test_corners_from_the_screen_are_checked():
    good = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
    assert photoscan.check_corners(good) == good and photoscan.check_corners(None) is None
    for bad in ([[0, 0]], [[0, 0], [1, 1], [1, 0], [0, 1]], [[0, 0], [2, 0], [1, 1], [0, 1]], "abcd", [[0, 0], [float("nan"), 0], [1, 1], [0, 1]]):
        with pytest.raises(ValueError):
            photoscan.check_corners(bad)


def test_one_pdf_in_order_and_originals_untouched(tmp_path):
    a, b = tmp_path / "가.jpg", tmp_path / "나.png"
    photo().save(a)
    Image.new("RGB", (500, 300), "white").save(b)
    before = {p: p.read_bytes() for p in (a, b)}
    r = run([b, a], files={str(b): {"turn": 90}})
    assert [i["status"] for i in r["items"]] == ["완료", "완료"] and [i["result"]["cropped"] for i in r["items"]] == [0, 1]
    assert r["result"]["name"] == "나_스캔.pdf" and r["result"]["pages"] == 2
    with pymupdf.open(r["result"]["output"]) as doc:
        assert all(p.rect.height > p.rect.width and len(p.get_images()) == 1 for p in doc)      # 가로 그림은 돌려서 세로로
    assert run([b, a], {"name": "붙임 1/2.pdf"})["result"]["name"] == "붙임 1_2.pdf" and run([b])["result"]["name"] == "나_스캔 (2).pdf"
    assert all(p.read_bytes() == data for p, data in before.items())


def test_separate_files_and_chosen_corners(tmp_path):
    a, t = tmp_path / "가.jpg", tmp_path / "두장.tif"
    photo().save(a)
    Image.new("L", (300, 400), 255).save(t, save_all=True, append_images=[Image.new("L", (300, 400), 255)])
    r = run([a, t], {"output": "image", "crop": False}, {str(a): {"corners": [[0, 0], [0.5, 0], [0.5, 0.2], [0, 0.2]]}})
    assert r["items"][0]["result"]["cropped"] == 1 and r["items"][1]["result"]["files"] == 2 and r["result"] is None
    with Image.open(tmp_path / "가_스캔.jpg") as img:
        assert img.width > img.height and not img.getexif()
    assert (tmp_path / "두장_스캔_1.jpg").exists() and (tmp_path / "두장_스캔_2.jpg").exists()
    run([a], {"output": "image", "mode": "bw"})
    assert (tmp_path / "가_스캔.png").exists()
    r = run([t], {"output": "each"})
    assert r["items"][0]["result"]["name"] == "두장_스캔.pdf" and r["items"][0]["result"]["pages"] == 2


def test_problems_leave_nothing_behind(tmp_path):
    a, bad = tmp_path / "가.jpg", tmp_path / "깨짐.jpg"
    photo().save(a)
    bad.write_bytes(b"\xff\xd8 nope")
    (tmp_path / "글.txt").write_text("x")
    r = run([a, bad])
    assert [i["status"] for i in r["items"]] == ["취소됨", "오류"] and "망가" in r["items"][1]["error"] and r["result"] is None
    assert run([a, tmp_path / "글.txt"])["result"] is None and "찾을 수 없" in run([tmp_path / "없음.jpg"])["items"][0]["error"]
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(["가.jpg", "깨짐.jpg", "글.txt"])
    r = run([bad, a], {"output": "each"})
    assert [i["status"] for i in r["items"]] == ["오류", "완료"]


def test_works_without_other_processes(tmp_path, monkeypatch):
    from worknote import doctools

    monkeypatch.setattr(doctools, "_start_pool", lambda size: None)
    photo().save(tmp_path / "가.jpg")
    assert run([tmp_path / "가.jpg"])["result"]["pages"] == 1
    assert run([tmp_path / "가.jpg"], {"output": "each"})["items"][0]["status"] == "완료"


def test_look_shows_before_and_after(tmp_path):
    photo().save(tmp_path / "가.jpg")
    r = photoscan.look(str(tmp_path / "가.jpg"))
    assert r["found"] and len(r["corners"]) == 4 and all(r[k].startswith("data:image/jpeg;base64,") for k in ("before", "after"))
    assert not photoscan.look(str(tmp_path / "가.jpg"), crop=False)["found"]
    with pytest.raises(ValueError):
        photoscan.look(str(Path(tmp_path) / "없음.jpg"))
