# SPDX-License-Identifier: AGPL-3.0-or-later
"""한글·엑셀·워드·파워포인트 파일 속 그림의 글자를 인식(OCR)해 개인정보 부분을 검게 칠한다.

신분증·통장 사본·스캔한 신청서를 문서에 붙여 넣은 경우를 위한 기능이다.
PNG·JPEG 그림만 처리하고, 작은 그림(아이콘·로고)은 건너뛴다.
"""

from __future__ import annotations

import io
import re

import pymupdf as fitz

from . import ocr
from .masker import Finding, MaskOptions, MaskResult, _hits, _preview

IMAGE_PATH = re.compile(r"(?:BinData|word/media|ppt/media|xl/media)/[^/]+$", re.I)
_WRITABLE = {"png": "png", "jpg": "jpeg", "jpeg": "jpeg"}
MIN_SIDE = 80   # 이보다 작은 그림은 글자가 있어도 읽을 수 없어 건너뛴다


def is_image(name: str) -> bool:
    return bool(IMAGE_PATH.search(name)) and name.rsplit(".", 1)[-1].lower() in (
        "png", "jpg", "jpeg", "gif", "bmp", "tif", "tiff", "emf", "wmf", "webp")


# EXIF 의 방향값 → 바로 세우는 방법. 되돌릴 때는 5~8 가운데 6 과 8 만 서로 바뀐다
_UPRIGHT = {2: "FLIP_LEFT_RIGHT", 3: "ROTATE_180", 4: "FLIP_TOP_BOTTOM", 5: "TRANSPOSE", 6: "ROTATE_270", 7: "TRANSVERSE", 8: "ROTATE_90"}


def _turned(data: bytes) -> int:
    """옆으로 저장하고 방향만 적어 둔 사진(휴대전화)의 방향값. 바로 선 그림이면 0."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            way = img.getexif().get(0x0112, 1)
    except Exception:
        return 0
    return way if way in _UPRIGHT else 0


def _turn(data: bytes, way: int, **save) -> bytes:
    from PIL import Image

    with Image.open(io.BytesIO(data)) as img:
        out = io.BytesIO()
        img.convert("RGB").transpose(getattr(Image.Transpose, _UPRIGHT[way])).save(out, **save)
        return out.getvalue()


def _find(pix: fitz.Pixmap, opts: MaskOptions):
    """투명한 그림은 흰 바탕과 검은 바탕에 한 번씩 놓고 찾는다. 어느 색 글자든 읽히게."""
    hits = _find_on(pix, opts, None)
    if pix.alpha:
        for m, rects in _find_on(pix, opts, (0, 0, 0)):
            if not any(r.intersects(x) for r in rects for _, old in hits for x in old):
                hits.append((m, rects))
    return hits


def _find_on(pix: fitz.Pixmap, opts: MaskOptions, ground):
    """그림에서 개인정보를 찾아 (Match, 픽셀 사각형 목록) 을 돌려준다.

    글자 인식은 쪽을 300dpi 로 그려서 하므로, 그림 한 픽셀이 그대로 한 픽셀이 되도록 쪽 크기를 맞춘다.
    (크게 확대하면 글자가 너무 커져 오히려 잘못 읽는다.)
    """
    scale = 72 / ocr.DPI
    doc = fitz.open()
    page = doc.new_page(width=pix.width * scale, height=pix.height * scale)
    if ground is not None:
        page.draw_rect(page.rect, color=ground, fill=ground)
    page.insert_image(page.rect, pixmap=pix)
    hits = [(m, [fitz.Rect(r.x0 / scale, r.y0 / scale, r.x1 / scale, r.y1 / scale) for r in rects])
            for m, rects in _hits(page, opts, ocr.ocr_textpage(page))]
    doc.close()
    return hits


class ImageMasker:
    """파일 하나에 든 그림들을 차례로 처리하며 결과를 MaskResult 에 모은다."""

    def __init__(self, opts: MaskOptions, result: MaskResult, apply: bool):
        self.opts, self.result, self.apply = opts, result, apply
        self.checked = self.skipped = self.masked = 0

    def __call__(self, name: str, data: bytes, page: int = 1) -> bytes:
        ext = name.rsplit(".", 1)[-1].lower()
        if not self.opts.ocr or self.result.ocr_error:
            self.skipped += 1
            return data
        if ext not in _WRITABLE:
            self.skipped += 1
            return data
        way = _turned(data) if _WRITABLE[ext] == "jpeg" else 0
        try:
            pix = fitz.Pixmap(_turn(data, way, format="PNG") if way else data)
        except Exception:
            self.skipped += 1
            return data
        if min(pix.width, pix.height) < MIN_SIDE:
            return data
        if pix.alpha and min(pix.samples[pix.n - 1::pix.n]) == 255:
            pix = fitz.Pixmap(pix, 0)          # 실제로 비치는 곳이 없으면 투명도 정보는 버린다
        if pix.colorspace and pix.colorspace.n not in (1, 3):
            pix = fitz.Pixmap(fitz.csRGB, pix)
        try:
            hits = _find(pix, self.opts)
        except Exception as exc:
            self.result.ocr_error = str(exc) or type(exc).__name__
            return data
        self.checked += 1
        where = f"그림 {name.rsplit('/', 1)[-1]}"
        for m, _ in hits:
            self.result.findings.append(Finding(page, m.kind, _preview(m.text), where))
        if not hits or not self.apply:
            return data

        black = (0,) * (pix.n - pix.alpha) + (255,) * pix.alpha
        for _, rects in hits:
            for r in rects:
                area = (fitz.Rect(r) & fitz.Rect(pix.irect)).irect   # 그림 밖으로 나간 부분은 잘라 낸다
                if not area.is_empty:
                    pix.set_rect(area, black)
        # 가린 뒤 다시 읽어 남은 것이 있는지 확인
        try:
            left = _find(pix, self.opts)
        except Exception:
            left = []
        covered = [fitz.Rect(r) for _, rects in hits for r in rects]
        self.result.remaining += sum(
            1 for _, rects in left
            if not all(any(abs(fitz.Rect(r) & c) >= 0.5 * abs(fitz.Rect(r)) for c in covered) for r in rects)
        )
        self.masked += 1
        if way:                                     # 저장된 방향과 방향값을 처음 그대로 둔다. 보이는 모습이 바뀌지 않게
            from PIL import Image

            exif = Image.Exif()
            exif[0x0112] = way
            return _turn(pix.tobytes("png"), {6: 8, 8: 6}.get(way, way), format="JPEG", quality=92, exif=exif)
        return pix.tobytes(_WRITABLE[ext], **({"jpg_quality": 92} if _WRITABLE[ext] == "jpeg" else {}))

    def notes(self) -> None:
        if self.checked:
            self.result.notes.append(
                f"그림 {self.checked}개의 글자를 인식(OCR)해 검사했습니다"
                + (f" ({self.masked}개에서 가림)." if self.apply and self.masked else ".")
                + " 손글씨나 흐린 사진, 옆으로 누운 그림은 빠질 수 있습니다."
            )
        if self.skipped:
            why = "글자 인식(OCR)이 꺼져 있어" if not self.opts.ocr else "형식(GIF·BMP·EMF 등) 때문에"
            self.result.notes.append(f"그림 {self.skipped}개는 {why} 검사하지 않았습니다.")
        if self.result.ocr_error:
            self.result.notes.append(f"그림 글자 인식(OCR)에 실패했습니다: {self.result.ocr_error}")
