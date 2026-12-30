# SPDX-License-Identifier: AGPL-3.0-or-later
"""이미지 편집: 자르기·펴기·돌리기·밝기 같은 고침을 차례대로 적용한다. 인터넷 없이 Pillow 만 쓴다.

화면은 고친 차례를 steps 로 보낸다. 자리는 모두 그 단계 직전 그림에 대한 비율(0~1)이라, 작은 그림으로 만든 미리보기와
원래 크기로 만든 결과가 같은 모양이 된다. 글·선·도장은 화면이 비치는 그림 한 장으로 그려 overlay 로 보낸다.

저장한 파일에는 촬영 위치 같은 사진 정보(EXIF)를 옮기지 않는다. 그 안의 작은 그림에 가린 곳이 남아 있을 수 있기 때문이다.
"""

from __future__ import annotations

import base64
import io
import math
import os
from pathlib import Path

from . import photoscan, unfold

EXTS = photoscan.EXTS
FORMATS = {"jpg": ".jpg", "png": ".png", "pdf": ".pdf"}
MAX_STEPS = 400


def _num(value, low: float, high: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError("잘못된 값입니다.") from None
    if not math.isfinite(v):
        raise ValueError("잘못된 값입니다.")
    return min(high, max(low, v))


def _box(step: dict, img) -> tuple[int, int, int, int]:
    """비율로 적힌 네모를 점으로. 적어도 한 점은 남긴다."""
    value = step.get("box")
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("잘못된 자리입니다.")
    a, b, c, d = (_num(v, 0, 1) for v in value)
    x0, y0 = min(img.width - 1, math.floor(min(a, c) * img.width)), min(img.height - 1, math.floor(min(b, d) * img.height))
    return x0, y0, max(x0 + 1, min(img.width, math.ceil(max(a, c) * img.width))), max(y0 + 1, min(img.height, math.ceil(max(b, d) * img.height)))


def eight_bit(img):
    """한 점에 16비트인 흑백(스캐너)을 8비트로. 그대로 바꾸면 하얗게 뭉개진다."""
    if img.mode != "I" and not img.mode.startswith("I;16"):
        return img
    img = img.convert("I")
    top = img.getextrema()[1]
    return img.point(lambda v: v * (1 if top < 256 else 1 / 16 if top < 4096 else 1 / 257)).convert("L")


def load(path: str, side: int = 0):
    """바로 세운 그림(RGB, 비치는 곳이 있으면 RGBA)과 원래 크기. side 가 있으면 긴 변을 그만큼으로 줄인다."""
    from PIL import Image, ImageOps

    if not os.path.isfile(path):
        raise ValueError("파일을 찾을 수 없습니다. 옮기거나 지운 것 같습니다.")
    try:
        with Image.open(path) as src:
            full, icc, mode = src.size, src.info.get("icc_profile"), src.mode
            if side:
                src.draft("RGB", (side, side))
            src.load()
            img = ImageOps.exif_transpose(src)
            if (img.width > img.height) != (full[0] > full[1]):
                full = full[::-1]
            img = eight_bit(img)
            clear = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
            img = img.convert("RGBA" if clear else "RGB")
    except Exception as e:                      # noqa: BLE001 — 깨진 그림은 종류마다 다른 오류를 낸다
        if type(e).__name__ == "DecompressionBombError":
            raise ValueError("사진이 너무 큽니다. 크기를 줄여 다시 넣어 주세요.") from None
        raise ValueError(f"사진을 읽을 수 없습니다. 파일이 망가졌을 수 있습니다. ({type(e).__name__})") from None
    if side:
        img.thumbnail((side, side), Image.Resampling.LANCZOS)
    img.info = {"icc_profile": icc} if icc and mode in ("RGB", "RGBA", "P") else {}
    return img, full


# ---------------------------------------------------------------- 고침 하나하나

def _tone(img, step: dict):
    """밝기·대비·색·선명도 (-100~100, 0 은 그대로)."""
    from PIL import Image, ImageEnhance, ImageFilter

    light, contrast, color, sharp = (_num(step.get(k) or 0, -100, 100) for k in ("light", "contrast", "color", "sharp"))
    alpha = img.getchannel("A") if img.mode == "RGBA" else None
    out = img.convert("RGB")
    if light or contrast:
        gamma, k = 2 ** (-light / 100), 1 + contrast / 100 * (1.5 if contrast > 0 else 0.8)
        out = out.point([min(255, max(0, round(128 + (255 * (v / 255) ** gamma - 128) * k))) for v in range(256)] * 3)
    if color:
        out = ImageEnhance.Color(out).enhance(1 + color / 100)
    if sharp:                                   # 그림 크기에 견준 세기라 미리보기와 결과가 같아 보인다
        reach = max(out.size) / 1000
        out = out.filter(ImageFilter.UnsharpMask(max(0.6, reach), round(sharp * 2), 2) if sharp > 0 else ImageFilter.GaussianBlur(reach * -sharp / 25))
    if alpha is not None:
        out = Image.merge("RGBA", (*out.split(), alpha))
    return out


def _tilt(img, angle: float):
    """조금 돌리고, 빈 귀퉁이가 없게 가운데를 같은 비율로 잘라 낸다."""
    from PIL import Image

    if not angle:
        return img
    w, h = img.size
    s, c = abs(math.sin(math.radians(angle))), math.cos(math.radians(angle))
    k = min(w / (w * c + h * s), h / (w * s + h * c))
    img = img.rotate(-angle, Image.Resampling.BICUBIC)
    x, y = (w - w * k) / 2, (h - h * k) / 2
    return img.crop((math.ceil(x), math.ceil(y), max(math.ceil(x) + 1, math.floor(w - x)), max(math.ceil(y) + 1, math.floor(h - y))))


def _mosaic(img, step: dict):
    from PIL import Image

    x0, y0, x1, y1 = _box(step, img)
    w, h = x1 - x0, y1 - y0
    cell = max(2.0, max(img.size) / 45, min(w, h) / 6)          # 글자가 읽히지 않을 만큼 크게
    part = img.crop((x0, y0, x1, y1))
    part = part.resize((max(1, round(w / cell)), max(1, round(h / cell))), Image.Resampling.BOX).resize((w, h), Image.Resampling.NEAREST)
    img = img.copy()
    img.paste(part, (x0, y0))
    return img


def _picture(images: dict, key):
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(base64.b64decode(str(images[str(key)]).partition(",")[2], validate=True)))
        return img.convert("RGBA")
    except Exception:                           # noqa: BLE001
        raise ValueError("넣은 글이나 그림을 읽을 수 없습니다. 다시 넣어 주세요.") from None


def _step(img, step: dict, images: dict):
    from PIL import Image, ImageOps

    op, turns = step.get("op"), Image.Transpose
    if op == "turn":
        angle = round(_num(step.get("angle") or 0, -3600, 3600)) // 90 * 90 % 360
        return img.transpose({90: turns.ROTATE_270, 180: turns.ROTATE_180, 270: turns.ROTATE_90}[angle]) if angle else img
    if op == "flip":
        return img.transpose(turns.FLIP_TOP_BOTTOM if step.get("way") == "v" else turns.FLIP_LEFT_RIGHT)
    if op == "tilt":
        return _tilt(img, _num(step.get("angle") or 0, -45, 45))
    if op == "crop":
        return img.crop(_box(step, img))
    if op == "flat":
        corners = photoscan.check_corners(step.get("corners"))
        return photoscan.straighten(img, corners) if corners else img
    if op == "unfold":
        return unfold.flatten(img, *unfold.check(step.get("fold"), step.get("points")), step.get("even", True) is not False, step.get("crease", True) is not False)
    if op == "scan":
        mode = step.get("mode") if step.get("mode") in photoscan.MODES else "color"
        return photoscan.finish(photoscan.whiten(photoscan._plain(img)), mode).convert("RGB")
    if op == "auto":
        rgb = ImageOps.autocontrast(img.convert("RGB"), cutoff=(0.5, 0.5), preserve_tone=True)
        return Image.merge("RGBA", (*rgb.split(), img.getchannel("A"))) if img.mode == "RGBA" else rgb
    if op == "tone":
        return _tone(img, step)
    if op == "mosaic":
        return _mosaic(img, step)
    if op == "overlay":
        top = _picture(images, step.get("image"))
        if top.size != img.size:
            top = top.resize(img.size, Image.Resampling.LANCZOS)
        return Image.alpha_composite(img.convert("RGBA"), top).convert(img.mode)
    raise ValueError("알 수 없는 고침입니다. 프로그램을 다시 켜 주세요.")


def develop(img, steps: list[dict], images: dict):
    if not isinstance(steps, list) or len(steps) > MAX_STEPS or not all(isinstance(s, dict) for s in steps):
        raise ValueError("고친 것이 너무 많습니다. 한 번 저장한 뒤 이어서 고쳐 주세요.")
    icc = img.info.get("icc_profile")
    for step in steps:
        img = _step(img, step, images)
    img.info = {"icc_profile": icc} if icc else {}
    return img


# ---------------------------------------------------------------- 화면과 파일로

def look(path: str, steps: list[dict], images: dict, side: int = 1600) -> dict:
    """고친 모습(작은 그림)과 저장하면 될 크기(어림)."""
    side = int(_num(side, 200, 3000))
    small, full = load(path, side)
    k = max(full) / max(small.size)
    img = develop(small, steps, images)
    img.thumbnail((side, side))
    out, icc = io.BytesIO(), img.info.get("icc_profile")
    kind = "png" if img.mode == "RGBA" else "jpeg"
    img.save(out, kind.upper(), icc_profile=icc, **({} if kind == "png" else {"quality": 88}))
    return {"image": f"data:image/{kind};base64," + base64.b64encode(out.getvalue()).decode("ascii"), "ratio": img.height / img.width,
            "width": round(img.width * k), "height": round(img.height * k), "clear": img.mode == "RGBA"}


def corners(path: str, steps: list[dict], images: dict, fold=None) -> dict:
    """지금 모습에서 찾은 종이의 네 모서리. fold(줄, 칸)가 있으면 접힌 선이 만나는 점까지 찾는다."""
    small, _ = load(path, 1000)
    small = photoscan._plain(develop(small, steps, images))
    if fold and list(fold) != [1, 1]:
        try:
            rows, cols = (min(unfold.MOST, max(1, int(v))) for v in fold)
        except (TypeError, ValueError):
            raise ValueError("접힌 자리가 잘못됐습니다.") from None
        return {"corners": unfold.find(small, rows, cols)}
    return {"corners": photoscan.find_corners(small)}


def save(path: str, steps: list[dict], images: dict, kind: str, side: int, folder: str) -> dict:
    """원래 크기로 고쳐 folder 에 저장한다. side 가 있으면 긴 변을 그만큼으로 줄인다 (키우지는 않는다)."""
    from PIL import Image

    img, _ = load(path)
    img = develop(img, steps, images)
    icc = img.info.get("icc_profile")
    if side:
        img.thumbnail((int(_num(side, 16, 20000)),) * 2, Image.Resampling.LANCZOS)
    size = img.size
    kind = kind if kind in FORMATS else "jpg"
    made = Path(folder) / ("out" + (".png" if kind == "png" else ".jpg"))
    if kind == "png":
        img.save(made, "PNG", optimize=max(size) < 3000, icc_profile=icc)
    else:
        photoscan._plain(img).save(made, "JPEG", quality=92, subsampling=0, optimize=True, icc_profile=icc)
    if kind == "pdf":
        photoscan.bind([str(made)], str(Path(folder) / "out.pdf"))
        made = Path(folder) / "out.pdf"
    return {"file": str(made), "width": size[0], "height": size[1]}
