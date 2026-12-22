# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF 용량 줄이기. 진행·목표 용량·저장은 shrink.py 가 맡고, 여기서는 PDF 를 읽고 고치고 확인한다.

1. 사진은 쪽에 보이는 크기에 맞춰 줄여 JPEG 로 다시 저장한다. 화면 캡처·도표는 JPEG 가 훨씬 작을 때만 바꾸고,
   아니면 또렷한 방식(무손실)으로 둔다. 흑백 스캔(1비트)·인쇄용 색(CMYK)·색표를 쓰는 그림은 건드리지 않는다.
2. 문서에 통째로 든 글꼴에서 쓰지 않는 글자를 뺀다. 입력 칸이 있는 문서는 나중에 적을 글자가 필요하므로 그대로 둔다.
3. 쓰지 않는 자료와 겹치는 자료를 빼고 다시 압축한다.

저장하기 전에 쪽 수·글자·책갈피가 원본과 같은지, 쪽의 모습이 달라지지 않았는지 견준다.
전자서명이 있거나 암호가 걸렸거나 고치지 못하게 막아 둔 문서는 건드리지 않는다.
"""

from __future__ import annotations

import io
import math
import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .shrink import SMALL_BYTES, SMALL_EDGE, ImageReport, ShrinkResult, Step, _Use

CHECK_PAGES = 12                                # 모습을 견줄 쪽 수 (고르게 뽑는다)


@dataclass
class _Pdf:
    path: str
    uses: dict[int, _Use]
    names: dict[int, str]
    texts: list[str]
    toc: list
    looks: dict[int, bytes]
    subset: bool                                # 글꼴에서 쓰지 않는 글자를 빼도 되는지
    subset_checked: bool = False
    verified: bytes | None = None               # 이미 확인을 마친 결과
    images: list[int] = field(default_factory=list)


def _look(page) -> bytes:
    """쪽의 모습을 작게 (견주기용, 회색)."""
    import pymupdf

    scale = 160 / max(page.rect.width, page.rect.height, 1)
    return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY, alpha=False).samples


def load(src: Path) -> _Pdf:
    try:
        import pymupdf
    except ImportError:
        raise ValueError("이 실행 환경에서는 PDF 용량을 줄일 수 없습니다. WorkNote.exe 를 쓰거나 PyMuPDF 를 설치해 주세요.") from None

    with open(src, "rb") as f:                  # 다른 프로그램이 잡고 있으면 여기서 PermissionError
        f.read(1)
    try:
        doc = pymupdf.open(str(src), filetype="pdf")
    except Exception:                           # noqa: BLE001 — MuPDF 의 오류 종류가 여러 가지다
        raise ValueError("PDF 문서가 아니거나 손상된 파일입니다.") from None
    with doc:
        if doc.needs_pass:
            raise ValueError("암호가 걸린 PDF 입니다. 암호를 풀어 저장한 뒤 다시 해 보세요.")
        if not doc.is_pdf or not doc.page_count:
            raise ValueError("PDF 문서가 아니거나 손상된 파일입니다.")
        if not doc.permissions & pymupdf.PDF_PERM_MODIFY:
            raise ValueError("고치지 못하게 막아 둔 PDF 입니다. 줄이지 않았습니다.")
        if doc.get_sigflags() > 0:
            raise ValueError("전자서명이 있는 PDF 입니다. 고치면 서명이 깨지므로 줄이지 않았습니다.")
        masks, images = set(), []
        for x in range(1, doc.xref_length()):
            if doc.xref_is_image(x):
                images.append(x)
                kind, value = doc.xref_get_key(x, "SMask")
                if kind == "xref":
                    masks.add(int(value.split()[0]))
        images = [x for x in images if x not in masks]

        # 쪽에 보이는 크기. 그림을 하나하나 풀어 견주면 느리므로 픽셀 크기로 짝을 짓고, 같은 크기의 그림이 여럿이면 가장 크게 보이는 쪽에 맞춘다
        shown: dict[tuple[int, int], _Use] = {}
        names, texts = {}, []
        for page in doc:
            unit = doc.xref_get_key(page.xref, "UserUnit")
            unit = float(unit[1]) if unit[0] in ("int", "real", "float") else 1.0
            for info in page.get_image_info():
                a, b, c, d = info["transform"][:4]
                use = shown.setdefault((info["width"], info["height"]), _Use())
                use.width_in = max(use.width_in, math.hypot(a, b) * unit / 72)
                use.height_in = max(use.height_in, math.hypot(c, d) * unit / 72)
            for n, item in enumerate(doc.get_page_images(page.number), 1):
                names.setdefault(item[0], f"{page.number + 1}쪽 그림 {n}")
            texts.append(page.get_text())
        uses = {}
        for x in images:
            size = tuple(int(v) if v.isdigit() else 0 for v in (doc.xref_get_key(x, k)[1] for k in ("Width", "Height")))
            uses[x] = shown.get(size, _Use(unknown=True)) if x in names else _Use(unknown=True)
        picked = sorted({round(i * (doc.page_count - 1) / max(1, CHECK_PAGES - 1)) for i in range(CHECK_PAGES)})
        return _Pdf(str(src), uses, names, texts, doc.get_toc(), {n: _look(doc[n]) for n in picked}, subset=not doc.is_form_pdf, images=images)


# ---------------------------------------------------------------- 그림

def _components(doc, x: int) -> int:
    """그림의 색 성분 수. 1(회색)·3(RGB) 가 아니거나 색표·별색이면 0. 색 공간이 적혀 있지 않으면 -1."""
    kind, value = doc.xref_get_key(x, "ColorSpace")
    if kind == "null":
        return -1
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
    value = value.strip()
    simple = {"/DeviceGray": 1, "/G": 1, "/DeviceRGB": 3, "/RGB": 3}
    if value in simple:
        return simple[value]
    m = re.match(r"\[\s*/(\w+)\s*(?:(\d+) \d+ R)?", value)
    if m and m[1] == "ICCBased" and m[2]:
        n = doc.xref_get_key(int(m[2]), "N")[1]
        return int(n) if n in ("1", "3") else 0
    return {"CalGray": 1, "CalRGB": 3}.get(m[1], 0) if m else 0


def _picture(doc, x: int):
    """(그림, 사진 형식인지). 다룰 수 없으면 까닭(글)."""
    from PIL import Image

    get = lambda key: doc.xref_get_key(x, key)
    if get("ImageMask")[1] == "true" or get("BitsPerComponent")[1] == "1":
        return "흑백 그림이라 그대로 둠"
    if get("Decode")[0] != "null" or get("Mask")[0] == "array" or get("SMaskInData")[1] in ("1", "2"):
        return "특수한 방식의 그림이라 그대로 둠"
    filters = re.findall(r"/(\w+)", get("Filter")[1]) if get("Filter")[0] != "null" else []
    parts = _components(doc, x)
    if parts == 0:
        return "인쇄용 색이나 색표를 쓰는 그림이라 그대로 둠"
    last = filters[-1] if filters else ""
    if last in ("DCTDecode", "DCT", "JPXDecode"):
        data = doc.xref_stream_raw(x)
        if filters[:-1] == ["FlateDecode"]:
            data = zlib.decompress(data)
        elif filters[:-1]:
            return "특수한 방식의 그림이라 그대로 둠"
        img = Image.open(io.BytesIO(data))
        img.load()
        if img.mode not in ("L", "RGB") or parts not in (-1, len(img.getbands())):
            return "인쇄용 색을 쓰는 그림이라 그대로 둠"
        return img, True
    if last in ("CCITTFaxDecode", "CCF", "JBIG2Decode"):
        return "흑백 그림이라 그대로 둠"
    size = int(get("Width")[1]), int(get("Height")[1])
    if parts < 0 or get("BitsPerComponent")[1] != "8":
        return "지원하지 않는 색 형식이라 그대로 둠"
    samples = doc.xref_stream(x)
    if len(samples) < size[0] * size[1] * parts:
        return "읽을 수 없는 그림이라 그대로 둠"
    return Image.frombytes("L" if parts == 1 else "RGB", size, samples), False


def _lossless(img) -> tuple[bytes, str]:
    """PNG 와 같은 방식으로 압축한 자료와 그 설명(DecodeParms). PNG 의 IDAT 를 그대로 쓴다."""
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    png, pos, data = buf.getvalue(), 8, []
    while pos < len(png):
        size = int.from_bytes(png[pos:pos + 4], "big")
        if png[pos + 4:pos + 8] == b"IDAT":
            data.append(png[pos + 8:pos + 8 + size])
        pos += size + 12
    return b"".join(data), f"<</Predictor 15/Colors {len(img.getbands())}/BitsPerComponent 8/Columns {img.width}>>"


def _jpeg(img, quality: int) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def _scaled(img, use: _Use, step: Step):
    from PIL import Image

    w, h = img.size
    limit_w = limit_h = step.max_px
    if not use.unknown and use.width_in > 0 and use.height_in > 0:
        # 스캔한 쪽처럼 쪽을 꽉 채운 그림도 있으므로 픽셀 한도는 두지 않고 해상도로만 정한다
        limit_w, limit_h = use.width_in * step.dpi, use.height_in * step.dpi
    scale = min(1.0, max(limit_w / w, limit_h / h))
    if scale >= 0.9:                            # 조금 줄이는 것은 화질만 잃으므로 하지 않는다
        return img, False
    return img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS), True


def _write(doc, x: int, img, data: bytes, how: str, parms: str) -> None:
    doc.update_stream(x, data, compress=0)
    for key, value in (("Filter", how), ("DecodeParms", parms), ("Width", str(img.width)), ("Height", str(img.height)), ("BitsPerComponent", "8")):
        doc.xref_set_key(x, key, value)
    if doc.xref_get_key(x, "ColorSpace")[0] == "null":
        doc.xref_set_key(x, "ColorSpace", "/DeviceGray" if img.mode == "L" else "/DeviceRGB")


def _shrink_image(doc, x: int, use: _Use, step: Step, skip_small: bool, report: ImageReport) -> bool | None:
    """그림을 줄여 문서에 써 넣고 크기를 줄였는지 돌려준다. 그대로 두면 None (까닭은 report.note)."""
    size = tuple(int(v) if v.isdigit() else 0 for v in (doc.xref_get_key(x, k)[1] for k in ("Width", "Height")))
    before = len(doc.xref_stream_raw(x) or b"")
    report.size_before = report.size_after = size
    if skip_small and before < SMALL_BYTES and max(size) <= SMALL_EDGE:
        report.note = "이미 작은 그림이라 그대로 둠"
        return None
    kind, value = doc.xref_get_key(x, "SMask")
    mask = int(value.split()[0]) if kind == "xref" else 0
    if mask and doc.xref_get_key(mask, "Matte")[0] != "null":
        report.note = "특수한 방식의 그림이라 그대로 둠"
        return None
    try:
        got = _picture(doc, x)
    except Exception:                           # noqa: BLE001 — 그림 하나를 못 읽어도 나머지는 줄인다
        got = "읽을 수 없는 그림이라 그대로 둠"
    if isinstance(got, str):
        report.note = got
        return None
    img, photo = got
    img, resized = _scaled(img, use, step)
    jpg = _jpeg(img, step.quality)
    choice = (jpg, "/DCTDecode", "null")
    if not photo:
        data, parms = _lossless(img)
        if len(jpg) >= len(data) * 0.6:         # 사진이면 JPEG 가 훨씬 작다. 화면 캡처·도표는 또렷하게 둔다
            choice = (data, "/FlateDecode", parms)
    if len(choice[0]) >= before * (0.98 if resized else 0.9):
        report.note = "더 작아지지 않아 그대로 둠"
        return None
    _write(doc, x, img, *choice)
    report.size_after, report.after = img.size, report.before - before + len(choice[0])
    if mask and resized:                        # 투명한 정도를 담은 그림도 같은 만큼
        try:
            soft = _picture(doc, mask)
            old = len(doc.xref_stream_raw(mask))
            if not isinstance(soft, str) and soft[0].mode == "L":
                small, less = _scaled(soft[0], use, step)
                data, parms = _lossless(small)
                if less and len(data) < old:
                    _write(doc, mask, small, data, "/FlateDecode", parms)
                    report.after += len(data) - old
        except Exception:                       # noqa: BLE001 — 투명도 그림은 그대로 두어도 보이는 것은 같다
            pass
    return resized


# ---------------------------------------------------------------- 새 파일 만들기

def build(pdf: _Pdf, step: Step | None, skip_small: bool, drop_unused: bool, tick: Callable[[str], None]) -> tuple[bytes, ShrinkResult]:
    import pymupdf

    out = ShrinkResult(source=Path(pdf.path), images=len(pdf.images))
    with pymupdf.open(pdf.path, filetype="pdf") as doc:
        for n, x in enumerate(pdf.images, 1):
            tick(f"그림 {n}/{len(pdf.images)} 줄이는 중")
            size = len(doc.xref_stream_raw(x) or b"")
            kind, value = doc.xref_get_key(x, "SMask")
            if kind == "xref":
                size += len(doc.xref_stream_raw(int(value.split()[0])) or b"")
            report = ImageReport(name=pdf.names.get(x, f"그림 {n}"), before=size, after=size)
            out.details.append(report)
            if step is None:
                report.note = "목표 용량 이하라 그대로 둠"
                continue
            resized = _shrink_image(doc, x, pdf.uses[x], step, skip_small, report)
            if resized is not None:
                out.recoded += 1
                out.resized += resized
        tick("새 파일을 묶는 중")

        def save() -> bytes:
            return doc.tobytes(garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, use_objstms=1, encryption=pymupdf.PDF_ENCRYPT_KEEP)

        if not pdf.subset:
            return save(), out
        if not pdf.subset_checked:              # 글꼴을 고친 뒤 글자나 모습이 달라지면 글꼴은 그대로 두고 다시 만든다
            plain = save()
            try:
                doc.subset_fonts()
                blob = save()
                verify(blob, pdf)
                pdf.verified, pdf.subset_checked = blob, True
                return blob, out
            except Exception:                   # noqa: BLE001
                pdf.subset = False
                return plain, out
        doc.subset_fonts()
        return save(), out


def verify(blob: bytes, pdf: _Pdf) -> None:
    """만든 PDF 가 원본과 같은 문서인지: 쪽 수·글자·책갈피가 같고, 뽑아 본 쪽의 모습이 거의 같다."""
    import pymupdf
    from PIL import Image, ImageChops

    if pdf.verified is blob:
        return

    def broken(why: str) -> ValueError:
        return ValueError(f"새 파일을 확인하다 문제를 찾아 저장하지 않았습니다. ({why}) 원본은 그대로입니다.")

    try:
        with pymupdf.open("pdf", blob) as doc:
            if doc.page_count != len(pdf.texts):
                raise broken("쪽 수")
            if doc.get_toc() != pdf.toc:
                raise broken("책갈피")
            for page, text in zip(doc, pdf.texts):
                if page.get_text() != text:
                    raise broken(f"{page.number + 1}쪽 글자")
            for n, old in pdf.looks.items():
                new = _look(doc[n])
                if len(new) != len(old):
                    raise broken(f"{n + 1}쪽 크기")
                size = (len(old), 1)
                counts = ImageChops.difference(Image.frombytes("L", size, old), Image.frombytes("L", size, new)).histogram()
                if sum(counts[48:]) > len(old) * 0.01:
                    raise broken(f"{n + 1}쪽 모습")
    except ValueError:
        raise
    except Exception as e:                      # noqa: BLE001
        raise broken(type(e).__name__) from None


# ---------------------------------------------------------------- 따로 띄운 프로세스에서

def work(src: str, dst: str, options: dict, log: str) -> ShrinkResult:
    """망가진 PDF 가 프로그램까지 끝내지 않도록 따로 띄운 프로세스가 부른다. 진행 상황은 log 파일에 적는다."""
    from .shrink import shrink_file

    def progress(pct: int, message: str) -> None:
        try:
            Path(log).write_text(f"{pct}\n{message}", encoding="utf-8")
        except OSError:
            pass                                # 읽는 쪽이 잡고 있으면 이번 것은 건너뛴다

    return shrink_file(src, dst, progress=progress, **options)
