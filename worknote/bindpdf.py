# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF 합치기·나누기. 사진은 A4 한 쪽에 앉혀 함께 묶는다. 망가진 PDF 가 프로그램까지 끝내지 않도록 doctools 가 따로 띄운 프로세스에서 부른다."""

from __future__ import annotations

import io
import os
import re
from pathlib import Path

IMAGES = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff")
EXTS = (".pdf", *IMAGES)
MAX_SPLIT = 1000            # 한 번에 만들 파일 수
A4 = (595.28, 841.89)
MARGIN = 20


class BindError(ValueError):
    """몇째 파일(0부터, 없으면 -1)에서 무엇이 잘못됐는지."""

    def __init__(self, index: int, message: str, locked: bool = False):
        super().__init__(index, message, locked)
        self.index, self.message, self.locked = index, message, locked


def parse_pages(text: str, total: int) -> list[int]:
    """'1-3, 5, 8-' → [0, 1, 2, 4, 7, …]. 비면 모든 쪽. '5-3' 은 거꾸로. 맞지 않으면 ValueError."""
    text = re.sub(r"쪽|페이지", " ", str(text or "")).replace("~", "-").replace("–", "-").replace("끝", str(total))
    text = re.sub(r"\s*-\s*", "-", text)
    out: list[int] = []
    for part in filter(None, re.split(r"[,·;\s]+", text)):
        m = re.fullmatch(r"(\d{0,6})(-?)(\d{0,6})", part)
        if not m or not (m[1] or m[3]) or (not m[2] and m[3]):
            raise ValueError(f"쪽을 ‘1-3, 5’ 처럼 적어 주세요. (‘{part[:20]}’)")
        first = int(m[1] or 1)
        last = int(m[3] or total) if m[2] else first
        for n in (first, last):
            if not 1 <= n <= total:
                raise ValueError(f"{n}쪽은 없습니다. 이 파일은 {total}쪽까지입니다.")
        out += range(first - 1, last) if first <= last else range(first - 1, last - 2, -1)
        if len(out) > 20000:
            raise ValueError("고른 쪽이 너무 많습니다.")
    return out or list(range(total))


def _pictures(path: str):
    """그림 파일의 장면마다 (바이트, 폭, 높이). 옆으로 찍은 사진은 바로 세운다."""
    from PIL import Image, ImageOps, ImageSequence

    from .imageedit import eight_bit

    with Image.open(path) as im:
        if im.format == "JPEG" and im.getexif().get(0x0112, 1) == 1 and im.mode in ("RGB", "L"):
            im.load()                              # 잘린 파일이면 여기서 오류
            yield Path(path).read_bytes(), *im.size
            return
        photo = im.format in ("JPEG", "MPO")
        for frame in ([im] if photo else ImageSequence.Iterator(im)):
            one = ImageOps.exif_transpose(frame)
            one = eight_bit(one)
            if one.mode not in ("RGB", "L", "1", "RGBA", "LA", "P"):
                one = one.convert("RGB")
            out = io.BytesIO()
            if photo:
                one.convert("RGB").save(out, "JPEG", quality=92)
            else:
                one.save(out, "PNG")
            yield out.getvalue(), *one.size


def _open(spec: dict, index: int):
    """파일 하나를 PDF 로 연다."""
    import pymupdf

    path = spec["path"]
    if not os.path.isfile(path):
        raise BindError(index, "파일을 찾을 수 없습니다. 옮기거나 지운 것 같습니다.")
    try:
        if not path.lower().endswith(IMAGES):
            doc = pymupdf.open(path, filetype="pdf")
            if doc.needs_pass and not doc.authenticate(spec.get("password") or ""):
                doc.close()
                raise BindError(index, "암호가 맞지 않습니다." if spec.get("password") else "암호가 걸린 PDF 입니다. ‘암호 넣기’를 눌러 주세요.", True)
            if not doc.page_count:
                raise BindError(index, "쪽이 없는 PDF 입니다.")
            return doc
        doc = pymupdf.open()
        for data, w, h in _pictures(path):
            size = A4 if h >= w else A4[::-1]
            page = doc.new_page(width=size[0], height=size[1])
            scale = min((size[0] - 2 * MARGIN) / w, (size[1] - 2 * MARGIN) / h, 0.75)      # 작은 그림은 화면에서 보던 크기(96dpi)까지만
            x, y = (size[0] - w * scale) / 2, (size[1] - h * scale) / 2
            page.insert_image((x, y, x + w * scale, y + h * scale), stream=data)
        return doc
    except BindError:
        raise
    except Exception as e:              # noqa: BLE001 — 망가진 파일
        raise BindError(index, f"읽을 수 없습니다. 파일이 망가졌을 수 있습니다. ({type(e).__name__})") from None


def _pages(doc, spec: dict, index: int) -> list[int]:
    try:
        return parse_pages(spec.get("pages") or "", doc.page_count)
    except ValueError as e:
        raise BindError(index, str(e)) from None


def _keep_layers(out, doc, first: int) -> None:
    """쪽을 옮겨 붙이면 레이어 설정은 따라오지 않아, 꺼 둔 레이어가 드러난다. 새로 들어온 레이어를 다시 적고 꺼 둔 것은 끈다."""
    hidden = {g["name"] for g in doc.get_ocgs().values() if not g["on"]}
    new = [x for x in range(first, out.xref_length()) if out.xref_get_key(x, "Type") == ("name", "/OCG")]
    if not new:
        return
    root, old = out.pdf_catalog(), []
    for key in ("OCGs", "D/OFF"):
        kind, value = out.xref_get_key(root, f"OCProperties/{key}")
        old.append([int(x) for x in re.findall(r"(\d+) 0 R", value)] if kind == "array" else [])
    for x in new:                              # 여러 파일의 같은 이름 레이어가 저장할 때 하나로 합쳐지지 않게 번호를 붙인다
        out.xref_set_key(x, "WorkNote", str(x))
    refs = lambda xs: "[" + " ".join(f"{x} 0 R" for x in xs) + "]"      # noqa: E731
    every, off = old[0] + new, old[1] + [x for x in new if out.xref_get_key(x, "Name")[1] in hidden]
    out.xref_set_key(root, "OCProperties", f"<</OCGs {refs(every)}/D<</Order {refs(every)}/OFF {refs(off)}>>>>")


def _copy(out, doc, pages: list[int], turn: int) -> None:
    """고른 쪽을 차례대로 out 뒤에 붙인다. 이어진 쪽은 한꺼번에."""
    start, layers = 0, out.xref_length()
    for i in range(1, len(pages) + 1):
        if i == len(pages) or pages[i] != pages[i - 1] + 1:
            first = out.page_count
            out.insert_pdf(doc, from_page=pages[start], to_page=pages[i - 1], final=i == len(pages))
            if turn:
                for n in range(first, out.page_count):
                    out[n].set_rotation((out[n].rotation + turn) % 360)
            start = i
    if doc.is_pdf and doc.get_ocgs():
        _keep_layers(out, doc, layers)


def _notes(doc) -> list[str]:
    return ["전자서명이 있는 PDF 는 합치거나 나누면 서명이 효력을 잃습니다."] if doc.is_pdf and doc.get_sigflags() > 0 else []


def _save(doc, dest: Path) -> None:
    doc.save(str(dest), garbage=3, deflate=True)


def _log(log: str, pct: int, message: str) -> None:
    try:
        Path(log).write_text(f"{pct}\n{message}", encoding="utf-8")
    except OSError:
        pass                            # 읽는 쪽이 잡고 있으면 이번 것은 건너뛴다


def join(specs: list[dict], dest: str, log: str) -> dict:
    """여러 파일을 차례대로 하나로. specs: [{path, pages, turn, password}]"""
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    toc: list[list] = []
    notes: list[str] = []
    with pymupdf.open() as out:
        for index, spec in enumerate(specs):
            _log(log, index * 95 // len(specs), f"{index + 1}/{len(specs)} {os.path.basename(spec['path'])}")
            with _open(spec, index) as doc:
                pages, base = _pages(doc, spec, index), out.page_count
                try:
                    _copy(out, doc, pages, int(spec.get("turn") or 0))
                except Exception as e:      # noqa: BLE001
                    raise BindError(index, f"이 파일의 쪽을 옮기지 못했습니다. ({type(e).__name__})") from None
                level = 0
                if len(specs) > 1:
                    toc.append([1, Path(spec["path"]).stem, base + 1])
                    level = 1
                at = {p: base + i + 1 for i, p in reversed(list(enumerate(pages)))}
                for depth, title, page in doc.get_toc():
                    if page - 1 in at:
                        toc.append([min(depth + (len(specs) > 1), (toc[-1][0] if toc else level) + 1), title, at[page - 1]])
                notes += [n for n in _notes(doc) if n not in notes]
        _log(log, 95, "저장하는 중")
        if toc:
            out.set_toc(toc)
        total = out.page_count
        _save(out, Path(dest))
    return {"pages": total, "notes": notes}


def split(spec: dict, every: int, folder: str, log: str) -> dict:
    """한 파일을 every 쪽씩 나눠 folder 에 저장한다."""
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    with _open(spec, 0) as doc:
        pages, every = _pages(doc, spec, 0), max(1, int(every))
        parts = [pages[i:i + every] for i in range(0, len(pages), every)]
        if len(parts) > MAX_SPLIT:
            raise BindError(0, f"파일이 {len(parts):,}개나 됩니다. {MAX_SPLIT:,}개까지 나눌 수 있으니 쪽을 골라 나눠 주세요.")
        rising = all(a < b for a, b in zip(pages, pages[1:]))
        stem, wide, names = Path(spec["path"]).stem, len(str(doc.page_count)), []
        for i, part in enumerate(parts):
            _log(log, i * 100 // len(parts), f"{i + 1}/{len(parts)}")
            label = f"{part[0] + 1:0{wide}}"
            if len(part) > 1:
                run = part == list(range(part[0], part[-1] + 1))
                label += f"-{part[-1] + 1:0{wide}}" if run else "".join(f",{p + 1:0{wide}}" for p in part[1:]) if len(part) < 5 else f" 외 {len(part) - 1}"
            if not rising:                       # 차례를 바꿔 골랐으면 이름순으로 늘어놓아도 그 차례가 되게
                label = f"{i + 1:0{len(str(len(parts)))}}번째_{label}"
            name, n = f"{stem}_{label}쪽.pdf", 1
            while name in names:            # 같은 쪽을 두 번 골랐다
                n += 1
                name = f"{stem}_{label}쪽 ({n}).pdf"
            with pymupdf.open() as out:
                _copy(out, doc, part, int(spec.get("turn") or 0))
                _save(out, Path(folder) / name)
            names.append(name)
        return {"files": names, "pages": len(pages), "notes": _notes(doc)}
