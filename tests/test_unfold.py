"""접혔던 종이 펴기: 면마다 펴서 잇기, 접힌 선 찾기, 자국 지우기. 사진은 셈으로 그려 자리의 정답을 안다."""

import math

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageStat

from worknote import imageedit, photoscan, unfold

W, H = 840, 1188


def page():
    """글줄처럼 가로로 늘어선 토막과 귀퉁이의 표지."""
    img = Image.new("RGB", (W, H), (246, 245, 241))
    d = ImageDraw.Draw(img)
    for n, y in enumerate(range(90, H - 90, 30)):
        x = 90
        while x < W - 130:
            wide = 14 + (n * 7 + x) % 23
            d.rectangle((x, y, x + wide, y + 9), fill=(40, 40, 44))
            x += wide + 10
    return img


def folded(rows, cols, bend=22, crease=True):
    """page 를 면마다 bend 도씩 번갈아 꺾어 비스듬히 찍은 사진과 점들의 정답."""
    def profile(n, size):                       # 옆에서 본 꺾인 선의 점들
        a, out = math.radians(bend), [(0.0, 0.0)]
        for i in range(n):
            t = 0 if n == 1 else a if i % 2 else -a
            x, z = out[-1]
            out.append((x + size / n * math.cos(t), z + size / n * math.sin(t)))
        return out

    xs, ys = profile(cols, W), profile(rows, H)
    photo = Image.new("RGB", (1500, 1900), (92, 70, 52))
    noise = Image.effect_noise(photo.size, 22).convert("L")
    photo = ImageChops.add(photo, Image.merge("RGB", [noise] * 3), 1, -128)
    spots = []
    for y, zy in ys:
        for x, zx in xs:
            u, v, z = x - xs[-1][0] / 2, y - ys[-1][0] / 2, 3000 + zx + zy
            t = math.radians(7)
            u, v = u * math.cos(t) - v * math.sin(t), u * math.sin(t) + v * math.cos(t)
            z += v * 0.18
            spots.append((750 + u * 3400 / z, 950 + v * 3400 / z))
    src, n = page(), cols + 1
    for r in range(rows):
        for c in range(cols):
            q = [spots[r * n + c], spots[r * n + c + 1], spots[(r + 1) * n + c + 1], spots[(r + 1) * n + c]]
            box = [(W * c / cols, H * r / rows), (W * (c + 1) / cols, H * r / rows), (W * (c + 1) / cols, H * (r + 1) / rows), (W * c / cols, H * (r + 1) / rows)]
            part = src.transform(photo.size, Image.Transform.PERSPECTIVE, unfold._homography(q, box), Image.Resampling.BICUBIC)
            shade = 1.0 if (r + c) % 2 else 0.84
            part = part.point([round(v * shade) for v in range(256)] * 3)
            mask = Image.new("L", photo.size, 0)
            ImageDraw.Draw(mask).polygon(q, fill=255)
            photo.paste(part, (0, 0), mask)
    if crease:
        d = ImageDraw.Draw(photo)
        for r in range(1, rows):
            d.line(spots[r * n:r * n + n], fill=(150, 149, 146), width=5)
        for c in range(1, cols):
            d.line(spots[c::n], fill=(150, 149, 146), width=5)
    return photo, [(x / photo.width, y / photo.height) for x, y in spots]


def far(made, src):
    """글 토막이 제자리에서 벗어난 정도: 조금 흐린 두 그림의 평균 차이."""
    a = made.convert("L").resize((W // 2, H // 2), Image.Resampling.BOX)
    b = src.convert("L").resize((W // 2, H // 2), Image.Resampling.BOX)
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


@pytest.mark.parametrize("fold", [(2, 1), (3, 1), (4, 1), (1, 2), (1, 3), (2, 2), (4, 2)])
def test_folded_page_becomes_flat(fold):
    photo, spots = folded(*fold, crease=False)
    made = unfold.flatten(photo, *fold, spots)
    assert abs(made.height / made.width - H / W) < 0.01
    good = far(photoscan.whiten(made), page())
    plain = photoscan.whiten(photoscan.straighten(photo, [spots[0], spots[fold[1]], spots[-1], spots[-1 - fold[1]]]))
    assert good < 16 and good < far(plain, page()) * 0.65, (good, far(plain, page()))


@pytest.mark.parametrize("fold", [(2, 1), (3, 1), (1, 2), (2, 2), (4, 1)])
def test_finds_where_it_was_folded(fold):
    photo, spots = folded(*fold)
    found = unfold.find(photo, *fold)
    assert found and len(found) == len(spots)
    off = max(math.hypot((a[0] - b[0]) * photo.width, (a[1] - b[1]) * photo.height) for a, b in zip(found, spots))
    assert off < 22, off                        # 종이 긴 변(약 1300점)의 2% 안


def test_ironing_removes_the_mark_and_keeps_the_letters():
    photo, spots = folded(2, 1)
    before, after = (unfold.flatten(photo, 2, 1, spots, crease=v).convert("L") for v in (False, True))
    w, h = after.size
    band = (round(w * 0.02), h // 2 - 8, round(w * 0.08), h // 2 + 8)      # 글이 없는 곳
    darkest = [min(img.crop(band).resize((1, 16), Image.Resampling.BOX).tobytes()) for img in (before, after)]
    around = [after.crop((band[0], y, band[2], y + 6)).resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)) for y in (h // 2 - 60, h // 2 + 54)]
    assert darkest[0] < min(around) - 30 and darkest[1] > min(around) - 12
    # 자국에서 떨어진 곳은 그대로
    assert ImageChops.difference(before.crop((0, 0, w, h // 3)), after.crop((0, 0, w, h // 3))).getbbox() is None


def test_ironing_leaves_a_coloured_box_and_a_table_line():
    img = Image.new("RGB", (800, 1000), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 500, 400, 999), fill=(20, 40, 140))         # 접힌 선에 상자의 끝이 닿는다
    d.rectangle((400, 499, 799, 501), fill="black")
    made = unfold._iron(img, 500)
    assert made.getpixel((200, 505))[2] < 160 and made.getpixel((200, 495)) == (255, 255, 255) and max(made.getpixel((600, 500))) < 40


def test_edit_step_and_bad_points(tmp_path):
    photo, spots = folded(2, 2)
    path = str(tmp_path / "a.jpg")
    photo.save(path, quality=92)
    found = imageedit.corners(path, [], {}, [2, 2])["corners"]
    assert len(found) == 9 and len(imageedit.corners(path, [], {})["corners"]) == 4
    step = {"op": "unfold", "fold": [2, 2], "points": found}
    look = imageedit.look(path, [step], {})
    made = Image.open(imageedit.save(path, [step], {}, "png", 0, str(tmp_path))["file"])
    assert abs(look["ratio"] - made.height / made.width) < 0.01
    crossed = [*found]
    crossed[4], crossed[0] = crossed[0], crossed[4]
    for bad in ({"fold": [2, 1]}, {"fold": [9, 9]}, {"fold": None}, {"points": crossed}, {"points": [["x", 0]] * 9}, {"points": [[float("nan"), 0]] * 9}):
        with pytest.raises(ValueError):
            imageedit.look(path, [{**step, **bad}], {})
    Image.new("RGB", (900, 900), "gray").save(path)
    assert imageedit.corners(path, [], {}, [2, 2])["corners"] is None
