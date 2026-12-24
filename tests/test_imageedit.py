"""이미지 편집: 고침의 차례와 자리, 원본 보존, 저장 형식."""

import base64
import io

import pytest
from PIL import Image, ImageDraw

from worknote import doctools, imageedit
from worknote.server import Api, ApiError


def picture(path, size=(2400, 1600), mode="RGB", **more):
    """왼쪽 위 빨강, 오른쪽 위 초록, 왼쪽 아래 파랑, 오른쪽 아래 노랑."""
    img = Image.new(mode, size, "white")
    w, h = size
    for box, color in (((0, 0, w // 2, h // 2), "red"), ((w // 2, 0, w, h // 2), "lime"), ((0, h // 2, w // 2, h), "blue"), ((w // 2, h // 2, w, h), "yellow")):
        img.paste(color, box)
    img.save(path, **more)
    return str(path)


def quarters(img):
    img = img.convert("RGB")
    names = {(1, 0, 0): "r", (0, 1, 0): "g", (0, 0, 1): "b", (1, 1, 0): "y"}
    return "".join(names.get(tuple(int(v > 128) for v in img.getpixel((round(img.width * x), round(img.height * y)))), "?") for y in (0.25, 0.75) for x in (0.25, 0.75))


def url(img):
    out = io.BytesIO()
    img.save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def shown(result):
    return Image.open(io.BytesIO(base64.b64decode(result["image"].partition(",")[2])))


def run(path, steps, tmp, images=None, kind="png", side=0):
    return Image.open(imageedit.save(path, steps, images or {}, kind, side, str(tmp))["file"])


@pytest.mark.parametrize("steps, order, size", [
    ([], "rgby", (2400, 1600)),
    ([{"op": "turn", "angle": 90}], "bryg", (1600, 2400)),
    ([{"op": "turn", "angle": 270}], "gyrb", (1600, 2400)),
    ([{"op": "flip", "way": "h"}], "gryb", (2400, 1600)),
    ([{"op": "flip", "way": "v"}], "byrg", (2400, 1600)),
    ([{"op": "crop", "box": [0.5, 0, 1, 1]}, {"op": "turn", "angle": 180}], "yygg", (1200, 1600)),
    ([{"op": "turn", "angle": 90}, {"op": "crop", "box": [0, 0, 1, 0.5]}], "brbr", (1600, 1200)),
])
def test_steps_follow_their_order(tmp_path, steps, order, size):
    path = picture(tmp_path / "a.png")
    made, look = run(path, steps, tmp_path), imageedit.look(path, steps, {})
    assert quarters(made) == quarters(shown(look)) == order and made.size == size
    assert abs(look["width"] - size[0]) <= 4 and abs(look["height"] - size[1]) <= 4


def test_phone_photo_stands_upright_and_leaves_its_facts(tmp_path):
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 6, "PhoneMaker"
    path = picture(tmp_path / "a.jpg", exif=exif)
    made = run(path, [], tmp_path, kind="jpg")
    assert made.size == (1600, 2400) and quarters(made) == "bryg"
    assert not made.getexif() and b"PhoneMaker" not in (tmp_path / "out.jpg").read_bytes()
    assert shown(imageedit.look(path, [], {})).height > shown(imageedit.look(path, [], {})).width


def test_tilt_leaves_no_empty_corner(tmp_path):
    Image.new("RGB", (900, 600), "red").save(tmp_path / "a.png")
    made = run(str(tmp_path / "a.png"), [{"op": "tilt", "angle": 12}], tmp_path)
    assert made.width < 900 and abs(made.width / made.height - 1.5) < 0.02
    assert all(made.getpixel((x, y))[0] > 250 for x in (0, made.width - 1) for y in (0, made.height - 1))


def test_tone_mosaic_and_overlay(tmp_path):
    img = Image.new("RGB", (1000, 800), (120, 120, 120))
    ImageDraw.Draw(img).text((400, 380), "010-1234-5678", fill="black", font_size=40)
    img.save(tmp_path / "a.png")
    path = str(tmp_path / "a.png")
    assert run(path, [{"op": "tone", "light": 60}], tmp_path).getpixel((5, 5))[0] > 140
    assert run(path, [{"op": "tone", "light": -60}], tmp_path).getpixel((5, 5))[0] < 100
    made = run(path, [{"op": "mosaic", "box": [0.35, 0.4, 0.75, 0.6]}], tmp_path)
    assert min(p[0] for p in made.crop((350, 320, 750, 480)).get_flattened_data()) > 40         # 글자의 검은 획이 남지 않는다
    assert made.getpixel((340, 400)) == (120, 120, 120)
    top = Image.new("RGBA", (500, 400), (0, 0, 0, 0))                                           # 작게 그려 보내도 그림에 맞춘다
    top.paste((255, 0, 0, 255), (0, 0, 250, 200))
    made = run(path, [{"op": "overlay", "image": "1"}, {"op": "turn", "angle": 90}], tmp_path, {"1": url(top)})
    assert made.getpixel((700, 100)) == (255, 0, 0) and made.getpixel((100, 100)) == (120, 120, 120)


def test_clear_background_stays_in_png_and_turns_white_in_jpg(tmp_path):
    img = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
    img.paste((255, 0, 0, 255), (0, 0, 150, 200))
    img.save(tmp_path / "a.png")
    path = str(tmp_path / "a.png")
    steps = [{"op": "tone", "contrast": 20}, {"op": "auto"}]
    assert run(path, steps, tmp_path).getpixel((250, 100))[3] == 0 and imageedit.look(path, steps, {})["clear"]
    assert min(run(path, steps, tmp_path, kind="jpg").getpixel((250, 100))) > 250


def test_flatten_and_scan(tmp_path):
    from test_photoscan import photo

    made = photo()
    made = made[0] if isinstance(made, tuple) else made
    made.save(tmp_path / "a.png")
    path = str(tmp_path / "a.png")
    q = imageedit.corners(path, [], {})["corners"]
    assert q
    flat = run(path, [{"op": "flat", "corners": q}, {"op": "scan", "mode": "gray"}], tmp_path)
    assert flat.height > flat.width and min(flat.getpixel((10, 10))) > 230


def test_api_saves_beside_the_original(tmp_path, monkeypatch):
    path = tmp_path / "사진.jpg"
    picture(path)
    before = path.read_bytes()
    api = Api.__new__(Api)
    body = {"path": str(path), "stamp": api.do_image_open({"path": str(path)})["stamp"], "steps": [{"op": "turn", "angle": 90}], "format": "jpg", "side": 800}
    first, second = api.do_image_save(body), api.do_image_save({**body, "format": "pdf"})
    assert first["name"] == "사진_편집.jpg" and (first["width"], first["height"]) == (533, 800) and second["name"] == "사진_편집.pdf"
    assert api.do_image_save(body)["name"] == "사진_편집 (2).jpg" and path.read_bytes() == before
    for bad in ({"stamp": "x"}, {"steps": [{"op": "crop", "box": [0, 0, "nan", 1]}]}, {"steps": [{"op": "?"}]}, {"steps": [{"op": "overlay", "image": "no"}]}, {"path": str(tmp_path / "a.exe")}, {"path": str(tmp_path / "none.jpg")}):
        with pytest.raises(ApiError):
            api.do_image_save({**body, **bad})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["사진.jpg", "사진_편집 (2).jpg", "사진_편집.jpg", "사진_편집.pdf"]
    assert doctools._stamp(str(path)) == body["stamp"]
