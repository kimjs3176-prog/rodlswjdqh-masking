# SPDX-License-Identifier: AGPL-3.0-or-later
"""파일 찾기의 미리보기: 파일을 열지 않고 내용(글자, PDF 쪽, 그림, 문서에 들어 있는 미리보기 그림)을 보여 준다.

글자는 내용 찾기와 같은 방법으로 꺼낸다. 그림은 화면이 /preview 주소로 따로 받아 간다.
PDF 쪽은 PyMuPDF 로 그림으로 그리고, 큰 그림은 Pillow 로 줄여서 보낸다 (둘 다 없으면 그만큼만 못 보여 준다).
"""

from __future__ import annotations

import html
import io
import os
import re
import zipfile
import zlib
from xml.etree.ElementTree import ParseError

from . import filesearch
from .hwp import Cfb

MAX_TEXT = 60_000                       # 화면에 보낼 글자 수
MAX_IMAGE_BYTES = 40 * 1024 * 1024      # 이보다 큰 그림 파일은 미리 보지 않는다
RAW_IMAGE_BYTES = 1_500_000             # 이보다 작은 그림(png·jpg·gif·webp)은 줄이지 않고 그대로 보낸다
MAX_WIDTH = 1600
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
WEB_IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
OFFICE_EXTS = {".docx", ".xlsx", ".xlsm", ".pptx"}
_THUMBS = ("docprops/thumbnail.png", "docprops/thumbnail.jpeg", "docprops/thumbnail.jpg")
_MAGIC = ((b"\x89PNG", "image/png"), (b"\xff\xd8", "image/jpeg"), (b"GIF8", "image/gif"), (b"BM", "image/bmp"))


BROKEN = (zipfile.BadZipFile, zlib.error, ParseError, NotImplementedError, EOFError, RuntimeError)      # 망가진 문서를 읽다 나는 오류
MAX_ROWS, MAX_COLS, MAX_SHEETS = 200, 30, 8
_PARTS = {      # 미리보기에 보일 본문 (머리말·꾸밈새·번호 모양 정의 같은 것은 빼고 순서대로)
    ".hwpx": re.compile(r"contents/section(\d+)\.xml$"),
    ".docx": re.compile(r"word/(document)\.xml$"),
    ".pptx": re.compile(r"ppt/slides/slide(\d+)\.xml$"),
}


class PreviewError(ValueError):
    """미리 볼 수 없음. 메시지는 화면에 그대로 보여 준다."""


def _mime(data: bytes) -> str | None:
    return next((mime for magic, mime in _MAGIC if data.startswith(magic)), None)


def _pil():
    try:
        from PIL import Image

        return Image
    except ImportError:
        return None


def _fit(data: bytes, width: int) -> tuple[str, bytes]:
    """그림을 화면에 맞는 크기의 PNG·JPEG 로 바꾼다. Pillow 가 없거나 못 읽으면 PreviewError."""
    from .imageedit import eight_bit

    Image = _pil()
    if Image is None:
        raise PreviewError("이 그림 형식은 미리 볼 수 없습니다.")
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.seek(0)
            img = eight_bit(img)
            img.thumbnail((width, width * 4))
            alpha = img.mode in ("RGBA", "LA", "P")
            img = img.convert("RGBA" if alpha else "RGB")
            out = io.BytesIO()
            if alpha:
                img.save(out, "PNG", optimize=True)
                return "image/png", out.getvalue()
            img.save(out, "JPEG", quality=85)
            return "image/jpeg", out.getvalue()
    except Exception:                       # noqa: BLE001 — 망가진 그림
        raise PreviewError("그림을 읽을 수 없습니다.") from None


def _embedded(path: str, ext: str) -> bytes | None:
    """문서 안에 저장된 미리보기 그림 (한글이 저장할 때 첫 쪽을 그려 넣는다)."""
    try:
        if ext == ".hwpx" or ext in OFFICE_EXTS:
            with zipfile.ZipFile(path) as z:
                names = {i.filename.lower(): i for i in z.infolist()}
                for want in ("preview/prvimage.png", "preview/prvimage.jpg", *_THUMBS):
                    info = names.get(want)
                    if info and info.file_size <= MAX_IMAGE_BYTES:
                        return z.read(info)
        elif ext == ".hwp":
            if os.path.getsize(path) > filesearch.MAX_DOCUMENT_BYTES:
                return None
            with open(path, "rb") as f:
                cfb = Cfb(f.read())
            if "PrvImage" in cfb.streams:
                return cfb.read("PrvImage")
    except (OSError, ValueError, zipfile.BadZipFile, KeyError):
        pass
    return None


def _order(match: re.Match) -> int:
    return int(match.group(1)) if match.group(1).isdigit() else 0


def _body_text(path: str, ext: str) -> str | None:
    """문서의 본문만 순서대로 꺼낸다. 못 하면 None (그때는 내용 찾기처럼 전부 꺼낸다)."""
    pattern = _PARTS.get(ext)
    if pattern is None:
        return None
    try:
        with zipfile.ZipFile(path) as z:
            parts = sorted(((m, i) for i in z.infolist() if (m := pattern.search(i.filename.lower()))), key=lambda p: _order(p[0]))
            out, total = [], 0
            for n, (_, part) in enumerate(parts, 1):
                total += part.file_size
                if total > filesearch.MAX_CONTENT_BYTES * 2:
                    break
                xml = z.read(part).decode("utf-8", "ignore")
                text = html.unescape(re.sub(r"<[^>]+>", "", filesearch._BREAKS.sub("\n", xml))).strip()
                out.append(f"── 슬라이드 {n} ──\n{text}" if ext == ".pptx" else text)
            return "\n\n".join(out) if parts else None
    except (OSError, zipfile.BadZipFile):
        return None


def _sheets(path: str) -> list[dict] | None:
    """엑셀의 앞쪽 시트들을 표로. openpyxl 이 없거나 못 읽으면 None."""
    try:
        import openpyxl
    except ImportError:
        return None
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception:                       # noqa: BLE001 — 망가졌거나 암호가 걸린 통합 문서
        return None
    try:
        sheets = []
        for ws in wb.worksheets[:MAX_SHEETS]:
            rows, more = [], False
            ws.reset_dimensions()              # 크기를 A1 로 잘못 적어 둔 파일(카드사 내려받기)이 있다
            for row in ws.iter_rows(max_col=MAX_COLS, values_only=True):
                if len(rows) >= MAX_ROWS:
                    more = True
                    break
                cells = ["" if v is None else str(v) for v in row]
                while cells and not cells[-1]:
                    cells.pop()
                rows.append(cells)
            while rows and not rows[-1]:
                rows.pop()
            sheets.append({"name": ws.title, "rows": rows, "more": more})
        return sheets
    finally:
        wb.close()


def info(path: str) -> dict:
    """미리보기 화면에 그릴 것. 망가진 문서면 그렇게 알린다."""
    try:
        return _info(path)
    except BROKEN:
        raise PreviewError("파일이 망가져 있어 읽을 수 없습니다.") from None


def image(path: str, page: int = 0, width: int = 900) -> tuple[str, bytes]:
    """미리보기 그림 (mime, 내용). PDF 는 page 쪽(0부터), 문서는 안에 든 미리보기 그림."""
    try:
        return _image(path, page, width)
    except BROKEN:
        raise PreviewError("파일이 망가져 있어 읽을 수 없습니다.") from None


def _info(path: str) -> dict:
    """미리보기 화면에 그릴 것: kind(pdf·image·doc·text·none), 글자, 쪽 수, 미리보기 그림이 있는지."""
    if not os.path.isfile(path):
        raise PreviewError("파일이 없습니다. 옮겨졌거나 지워졌는지 확인해 주세요.")
    ext = os.path.splitext(path)[1].lower()
    st = os.stat(path)
    out = {"path": path, "name": os.path.basename(path), "size": st.st_size, "mtime": st.st_mtime,
           "kind": "none", "text": "", "pages": 0, "thumb": False, "note": "", "cut": False, "sheets": None}
    if ext == ".pdf":
        if not filesearch.PDF_OK:
            out["note"] = "PDF 미리보기는 WorkNote.exe 에서 됩니다."
            return out
        import pymupdf

        try:
            with filesearch._pdf_lock:
                pymupdf.TOOLS.mupdf_display_errors(False)
                with pymupdf.open(path) as doc:
                    if doc.needs_pass:
                        out["note"] = "암호가 걸린 PDF 라 미리 볼 수 없습니다."
                        return out
                    out.update(kind="pdf", pages=doc.page_count)
        except Exception:                   # noqa: BLE001 — 망가진 PDF
            out["note"] = "PDF 를 읽을 수 없습니다. 파일이 망가졌을 수 있습니다."
        return out
    if ext in IMAGE_EXTS:
        if st.st_size > MAX_IMAGE_BYTES:
            out["note"] = "그림 파일이 너무 커서 미리 보지 않습니다."
        elif ext in WEB_IMAGES or _pil() is not None:
            out["kind"] = "image"
        else:
            out["note"] = "이 그림 형식은 미리 볼 수 없습니다."
        return out
    if ext in filesearch.CONTENT_EXTS:
        if st.st_size > filesearch.content_limit(ext):
            out["note"] = "파일이 너무 커서 미리 보지 않습니다."
            return out
        if ext in (".xlsx", ".xlsm"):
            out["sheets"] = _sheets(path)
        text = "" if out["sheets"] else _body_text(path, ext)
        if text is None:
            text = filesearch.read_text(path)
        thumb = _embedded(path, ext)
        out["thumb"] = bool(thumb) and (_mime(thumb) in ("image/png", "image/jpeg", "image/gif") or _pil() is not None)
        out["kind"] = "text" if ext in filesearch.TEXT_EXTS else "doc"
        lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
        text = "\n".join(line for i, line in enumerate(lines) if line or (i and lines[i - 1]))   # 빈 줄은 하나만
        out["text"], out["cut"] = text[:MAX_TEXT], len(text) > MAX_TEXT
        if not text.strip() and not out["thumb"] and not any(sh["rows"] for sh in out["sheets"] or []):
            out["note"] = "꺼낼 수 있는 글자가 없습니다. (암호가 걸렸거나 그림뿐인 문서일 수 있습니다)"
        return out
    out["note"] = "이 형식은 미리 볼 수 없습니다. ‘열기’로 열어 보세요."
    return out


def _image(path: str, page: int, width: int) -> tuple[str, bytes]:
    width = max(200, min(int(width), MAX_WIDTH))
    ext = os.path.splitext(path)[1].lower()
    if not os.path.isfile(path):
        raise PreviewError("파일이 없습니다.")
    if ext == ".pdf":
        if not filesearch.PDF_OK:
            raise PreviewError("PDF 를 그릴 수 없습니다.")
        import pymupdf

        with filesearch._pdf_lock:
            pymupdf.TOOLS.mupdf_display_errors(False)
            try:
                with pymupdf.open(path) as doc:
                    if doc.needs_pass or not 0 <= page < doc.page_count:
                        raise PreviewError("이 쪽을 그릴 수 없습니다.")
                    p = doc[page]
                    zoom = width / max(p.rect.width, 1)
                    pix = p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                    return "image/png", pix.tobytes("png")
            except PreviewError:
                raise
            except Exception:               # noqa: BLE001
                raise PreviewError("PDF 를 그릴 수 없습니다.") from None
    if ext in IMAGE_EXTS:
        size = os.path.getsize(path)
        if size > MAX_IMAGE_BYTES:
            raise PreviewError("그림 파일이 너무 큽니다.")
        with open(path, "rb") as f:
            data = f.read()
        if ext in WEB_IMAGES and (size <= RAW_IMAGE_BYTES or _pil() is None):
            return WEB_IMAGES[ext], data
        return _fit(data, width)
    data = _embedded(path, ext)
    if not data:
        raise PreviewError("미리보기 그림이 없습니다.")
    mime = _mime(data)
    if mime in ("image/png", "image/jpeg", "image/gif"):
        return mime, data
    return _fit(data, width)
