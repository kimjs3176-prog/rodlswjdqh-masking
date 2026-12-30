# SPDX-License-Identifier: AGPL-3.0-or-later
"""스캔(이미지) 쪽의 글자 인식(OCR).

PyMuPDF 에 내장된 Tesseract 엔진을 쓰므로 별도 프로그램 설치가 필요 없다.
언어 데이터(kor, eng)는 pdf_masker/tessdata 에 함께 들어 있어 인터넷 없이 동작한다.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import pymupdf as fitz

LANGUAGE = "kor+eng"
DPI = 300
_BUNDLED = Path(__file__).parent / "tessdata"
_FILES = ("kor.traineddata", "eng.traineddata")


def _ascii_copy(src: Path) -> Path | None:
    """Tesseract 는 Windows 에서 한글이 들어간 경로를 읽지 못할 수 있어
    (예: 사용자 이름이 한글) 영문 경로로 언어 데이터를 복사해 둔다."""
    for base in (os.environ.get("PROGRAMDATA"), os.environ.get("PUBLIC"), "C:\\"):
        if not base or not base.isascii():
            continue
        dst = Path(base) / "PDF-Masker" / "tessdata"
        try:
            dst.mkdir(parents=True, exist_ok=True)
            for name in _FILES:
                s, d = src / name, dst / name
                if not d.exists() or d.stat().st_size != s.stat().st_size:
                    shutil.copyfile(s, d)
            return dst
        except OSError:
            continue
    return None


def tessdata_dir() -> str | None:
    """언어 데이터 폴더. 없으면 None."""
    if not all((_BUNDLED / name).exists() for name in _FILES):
        return None
    if os.name == "nt" and not str(_BUNDLED).isascii():
        return str(_ascii_copy(_BUNDLED) or _BUNDLED)
    return str(_BUNDLED)


def needs_ocr(page: fitz.Page) -> bool:
    """글자가 없거나, 이미지가 쪽의 절반 이상을 덮는 쪽은 스캔으로 본다."""
    images = page.get_image_info()
    if not images:
        return False
    if not page.get_text().strip():
        return True
    page_area = abs(page.rect)
    covered = sum(abs(fitz.Rect(img["bbox"]) & page.rect) for img in images)
    return page_area > 0 and covered / page_area >= 0.5


def ocr_textpage(page: fitz.Page) -> fitz.TextPage:
    """쪽 전체를 그림으로 바꿔 글자를 인식한다. 실패하면 예외."""
    tessdata = tessdata_dir()
    if tessdata is None:
        raise RuntimeError("OCR 언어 데이터(tessdata)를 찾을 수 없습니다.")
    return page.get_textpage_ocr(
        flags=fitz.TEXT_PRESERVE_WHITESPACE,
        language=LANGUAGE,
        dpi=DPI,
        full=True,
        tessdata=tessdata,
    )


# ---------------------------------------------------------------- 표의 선을 지우고, 누운 쪽은 세워서 읽기

def _shrunk(img, size: int, across: bool, grow: bool = False):
    """어두운 곳(255)을 한 방향으로 size 만큼 깎거나(grow 면 도로 늘린다). 옆으로 민 것과 겹쳐 보는 일을 되풀이한다."""
    from PIL import ImageChops

    done, mix, way = 1, ImageChops.lighter if grow else ImageChops.darker, -1 if grow else 1
    while done < size:
        step = min(done, size - done)
        img = mix(img, ImageChops.offset(img, way * step if across else 0, 0 if across else way * step))
        done += step
    return img


def without_rules(img):
    """표의 가로·세로 선을 지운 그림(흑백). 칸마다 선이 있으면 표를 통째로 그림으로 여겨 한 글자도 읽지 못한다.

    길고 가는 선만 지운다. 넓게 칠한 바탕(머리글 줄)은 그 위의 흰 글씨가 사라지지 않게 둔다."""
    from PIL import Image, ImageChops, ImageFilter

    dark = img.point(lambda v: 255 if v < 170 else 0)
    least = max(120, max(img.size) // 25)          # 큰 제목 글자의 획보다 길어야 선이다
    rules = ImageChops.lighter(*(_shrunk(_shrunk(dark, least, way), least, way, True) for way in (True, False)))
    if not rules.getbbox():
        return img
    wide = _shrunk(_shrunk(dark, 14, True), 14, False)
    wide = _shrunk(_shrunk(wide, 14, True, True), 14, False, True).filter(ImageFilter.MaxFilter(3))
    rules = ImageChops.subtract(rules.filter(ImageFilter.MaxFilter(3)), wide)
    return Image.composite(Image.new("L", img.size, 255), img, rules)


def _worth(text: str) -> tuple[float, float]:
    """제대로 읽었는지: (말이 되는 글자 수 x 비율. 한글은 세 곱, 비율). 눕혀 읽으면 낱글자와 부호가 많아진다."""
    size = len("".join(text.split()))
    hangul = sum(map(len, re.findall(r"[가-힣]{2,}", text)))      # 뒤집어 읽어도 로마자 낱말은 흔히 생기지만 한글 낱말은 거의 안 생긴다
    good = hangul + sum(map(len, re.findall(r"\d{3,}|[A-Za-z]?[a-z]{2,}", text)))
    return ((good + 2 * hangul) * good / size, good / size) if size else (0.0, 0.0)


def _recognize(img, angle: int = 0):
    """그림(흑백)을 angle 만큼 돌려 읽는다. (글자, 그 글자가 놓인 쪽). 쪽은 글자를 다 쓸 때까지 들고 있어야 한다."""
    import io

    if angle:
        img = img.rotate(angle, expand=True)
    buf = io.BytesIO()
    img.save(buf, "PNG", compress_level=1)
    k = 72 / DPI
    page = fitz.open().new_page(width=img.width * k, height=img.height * k)
    page.insert_image(page.rect, stream=buf.getvalue())
    return ocr_textpage(page), page


def _busiest(img):
    """글자가 가장 많은 곳을 조금 떼어 낸다. 어느 쪽이 위인지 알아보는 데는 이것으로 넉넉하다."""
    from PIL import Image

    ink = img.point(lambda v: 255 if v < 150 else 0)
    x0, y0, x1, y1 = ink.getbbox() or (0, 0, *img.size)
    area = (max(0, x0 - 40), max(0, y0 - 40), min(img.width, x1 + 40), min(img.height, y1 + 40))      # 빈 둘레는 버린다
    img, ink = img.crop(area), ink.crop(area)
    w, h = img.size
    ink = ink.resize((5, 5), Image.BOX)
    at = max(range(25), key=lambda i: ink.getpixel((i % 5, i // 5)))
    wide, tall = min(w, 1500), min(h, 1500)
    x = min(max(0, (at % 5 * 2 + 1) * w // 10 - wide // 2), w - wide)
    y = min(max(0, (at // 5 * 2 + 1) * h // 10 - tall // 2), h - tall)
    return img.crop((x, y, x + wide, y + tall))


def read(page: fitz.Page, first: int | None = None):
    """쪽을 그림으로 바꿔 읽는다: (글자, 글자가 놓인 쪽, 그 쪽 좌표 → 원래 쪽 좌표, 돌린 각도).

    first 는 앞서 이 쪽을 읽을 때 맞았던 각도. 처음이면 비워 두고, 그때 제대로 읽히지 않으면 눕거나 뒤집힌 쪽인지 알아본다.
    """
    from PIL import Image

    pix = page.get_pixmap(dpi=DPI, colorspace=fitz.csGRAY, alpha=False)
    plain = Image.frombytes("L", (pix.width, pix.height), pix.samples, "raw", "L", pix.stride)
    img, angle = without_rules(plain), first or 0
    best = _recognize(img, angle)
    worth, share = _worth(best[0].extractText())
    if first is None and share < 0.8 and best[0].extractText().strip():
        part = _busiest(img)
        tries = {a: _worth(_recognize(part, a)[0].extractText())[0] for a in (0, 90, 270, 180)}
        turn = max(tries, key=tries.get)
        if turn != angle and tries[turn] > 1.4 * tries[angle]:
            other = _recognize(img, turn)
            if (again := _worth(other[0].extractText()))[0] > worth:
                best, angle, (worth, share) = other, turn, again
    if share < 0.8 and img is not plain:       # 선이 아니라 글자를 지웠을지도 모른다
        other = _recognize(plain, angle)
        if _worth(other[0].extractText())[0] > worth * 1.2:
            best = other
    w, h = page.rect.width, page.rect.height
    back = {0: fitz.Matrix(1, 1), 90: fitz.Matrix(0, 1, -1, 0, w, 0), 180: fitz.Matrix(-1, 0, 0, -1, w, h), 270: fitz.Matrix(0, -1, 1, 0, 0, h)}[angle]
    return *best, back, angle
