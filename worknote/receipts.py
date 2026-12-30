# SPDX-License-Identifier: AGPL-3.0-or-later
"""출장 증빙: 영수증 사진·PDF 의 글자를 이 PC 안에서 읽고, 이용내역 파일(엑셀·CSV)을 글로 바꾼다.

글자에서 금액·날짜를 고르는 일은 화면(web/receipts.js)이 한다. 글자 인식은 몇 초씩 걸리고 멈출 수 없으므로 따로 띄운
프로세스에서 한다. 붙인 사진은 프로그램이 켜져 있는 동안 메모리에만 두고 어디에도 저장하지 않는다.
"""

from __future__ import annotations

import csv
import io
import re
import secrets
import threading
from concurrent.futures import TimeoutError as Late
from html.parser import HTMLParser

from . import tolls

MAX_FILES = 20                                  # 붙일 수 있는 장수 (PDF 는 쪽마다 한 장)
MAX_PDF_PAGES = 10
MAX_ROWS = 2000
LONG_SIDE = 2400
OCR_LIMIT = 240                                 # 한 장에 이만큼(초) 걸리면 그만둔다
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")


class ReceiptError(ValueError):
    """화면에 그대로 보여 줄 오류."""


# ---------------------------------------------------------------- 사진과 PDF 를 그림으로

def _jpeg(img, quality: int = 88) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def _photo(data: bytes) -> bytes:
    from PIL import Image, ImageOps

    from .imageedit import eight_bit

    try:
        with Image.open(io.BytesIO(data)) as opened:
            if opened.width * opened.height > 120_000_000:
                raise ReceiptError("사진이 너무 큽니다. 크기를 줄여 다시 넣어 주세요.")
            img = eight_bit(ImageOps.exif_transpose(opened))
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img)
            if opened.format != "JPEG" and max(img.size) <= 1600:           # 화면을 찍은 그림은 작은 글자가 뭉개지지 않게 그대로
                buf = io.BytesIO()
                img.convert("RGB").save(buf, "PNG", optimize=True)
                return buf.getvalue()
            img.thumbnail((LONG_SIDE, LONG_SIDE), Image.LANCZOS)
            return _jpeg(img)
    except ReceiptError:
        raise
    except Exception:                           # noqa: BLE001 — 깨진 그림은 종류마다 다른 오류를 낸다
        raise ReceiptError("사진을 열 수 없습니다. JPG 나 PNG 로 저장해 다시 넣어 주세요. (아이폰 HEIC 사진은 읽지 못합니다)") from None


def _pages(data: bytes) -> list[tuple[bytes, str]]:
    """PDF 의 쪽마다 (그림, 글자). 스캔한 쪽의 글자는 비워 둔다."""
    import pymupdf

    from pdf_masker import ocr

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:                           # noqa: BLE001
        raise ReceiptError("PDF 를 열 수 없습니다. 손상된 파일일 수 있습니다.") from None
    with doc:
        if doc.needs_pass:
            raise ReceiptError("암호가 걸린 PDF 입니다. 암호를 풀어 저장한 뒤 넣어 주세요.")
        if doc.page_count > MAX_PDF_PAGES:
            raise ReceiptError(f"PDF 는 {MAX_PDF_PAGES}쪽까지 넣을 수 있습니다.")
        out = []
        for page in doc:
            zoom = min(200 / 72, LONG_SIDE / max(page.rect.width, page.rect.height, 1))
            picture = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("jpeg", jpg_quality=88)
            out.append((picture, "" if ocr.needs_ocr(page) else lines_of(page.get_text("words"))))
        return out


# ---------------------------------------------------------------- 글자 인식

def lines_of(words) -> str:
    """낱말 자리(x0, y0, x1, y1, 글자, …)를 눈에 보이는 줄로 엮는다. 영수증과 카드전표가 나란히 있으면 왼쪽부터 차례로."""
    words = [w for w in words if str(w[4]).strip()]
    if not words:
        return ""
    panels = _columns(words)
    return "\n".join("\n".join(" ".join(w[4] for w in line) for line in _rows(p)) for p in panels)


def _rows(words) -> list[list]:
    rows: list[list] = []
    for w in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        middle = (w[1] + w[3]) / 2
        for row in reversed(rows[-3:]):
            top, bottom = row[0][1], row[0][3]
            if top + (bottom - top) * 0.2 < middle < bottom - (bottom - top) * 0.2:
                row.append(w)
                break
        else:
            rows.append([w])
    return [sorted(row, key=lambda w: w[0]) for row in rows]


def _columns(words) -> list[list]:
    """가운데에 아무 글자도 지나지 않는 빈 띠가 있고 양쪽 모두 '이름 금액'이 제대로 적혀 있으면 두 장으로 본다.

    한 장짜리 영수증도 이름과 금액 사이가 비어 있으므로, 오른쪽에 한글 이름표가 넉넉히 있을 때만 나눈다."""
    left, right = min(w[0] for w in words), max(w[2] for w in words)
    width = right - left
    edge, best = left, None
    for x0, x1 in sorted((w[0], w[2]) for w in words):
        if x0 - edge > width * 0.03 and left + width * 0.3 < (x0 + edge) / 2 < left + width * 0.7:
            best = max(best or (0, 0), (x0 - edge, (x0 + edge) / 2))
        edge = max(edge, x1)
    if not best:
        return [words]
    parts = [[w for w in words if w[2] <= best[1]], [w for w in words if w[0] >= best[1]]]
    for part in parts:
        rows = _rows(part)
        named = sum(bool(re.search("[가-힣]{2}", " ".join(w[4] for w in row))) for row in rows)
        numbered = sum(bool(re.search(r"\d", " ".join(w[4] for w in row))) for row in rows)
        if len(rows) < 4 or named < len(rows) * 0.6 or numbered < 2:
            return [words]
    return parts


def _score(text: str) -> int:
    """제대로 읽었는지: 두 글자 넘는 한글 낱말과 금액 모양의 수."""
    return len(re.findall(r"[가-힣]{2,}", text)) + 3 * len(re.findall(r"\d{1,3}[,.]\d{3}\b|20\d\d[-./년]", text))


def read_picture(data: bytes) -> str:
    """그림 속 글자. 한 그림에 영수증이 여럿이면 쪽 나눔 글자(\f)로 가른다. (따로 띄운 프로세스에서 돈다)"""
    from PIL import Image

    img = Image.open(io.BytesIO(data)).convert("L")
    parts = tolls.cells(img)
    if len(parts) > 1:
        texts = [t for t in map(_read_one, parts) if re.search(r"\d\s*원|\d[,.]\d{3}", t)]
        if len(texts) > 1:
            return "\f".join(texts)
    return _read_one(img)


def _ocr(picture) -> str:
    import pymupdf

    from pdf_masker import ocr

    buf = io.BytesIO()
    picture.save(buf, "PNG")
    with pymupdf.open() as doc:
        k = 72 / ocr.DPI
        page = doc.new_page(width=picture.width * k, height=picture.height * k)
        page.insert_image(page.rect, stream=buf.getvalue())
        return lines_of(ocr.ocr_textpage(page).extractWORDS())


def _read_one(img) -> str:
    from PIL import Image, ImageChops, ImageFilter, ImageOps

    if tolls.crisp(img):
        text = tolls.read(img, _ocr)
        if _score(text) >= 6:
            return text
    if max(img.size) < 1600:
        k = min(3, 1600 / max(img.size))
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    # 그늘지고 누런 배경을 고르게: 크게 흐린 배경으로 나눈다
    small = img.resize((max(1, img.width // 8), max(1, img.height // 8)))
    back = small.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(6)).resize(img.size, Image.BILINEAR)
    flat = ImageOps.autocontrast(ImageChops.invert(ImageChops.subtract(back, img)), cutoff=1)

    text = _ocr(flat)
    if _score(text) < 6:                        # 눕거나 뒤집힌 사진
        text = max([text, *(_ocr(flat.rotate(a, expand=True, fillcolor=255)) for a in (90, 270, 180))], key=_score)
    return text


# ---------------------------------------------------------------- 화면이 맡기는 일

class Reader:
    """붙인 영수증과 그 글자. 읽기는 한 장씩 차례로 한다."""

    def __init__(self):
        self.files: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.running = False
        self.pool = None

    def add(self, name: str, data: bytes) -> dict:
        lower = name.lower()
        if data[:5] == b"%PDF-" or lower.endswith(".pdf"):
            pages = _pages(data)
        elif lower.endswith(IMAGE_EXTS) or not lower.rpartition(".")[1]:
            pages = [(_photo(data), "")]
        else:
            raise ReceiptError("사진(JPG·PNG)이나 PDF 만 붙일 수 있습니다.")
        with self.lock:
            if len(self.files) + len(pages) > MAX_FILES:
                raise ReceiptError(f"증빙은 {MAX_FILES}장까지 붙일 수 있습니다. 출장 한 건씩 나눠 만들어 주세요.")
            ids = []
            for n, (picture, text) in enumerate(pages, 1):
                key = secrets.token_hex(6)
                ids.append(key)
                self.files[key] = {"id": key, "name": name if len(pages) == 1 else f"{name} {n}쪽", "picture": picture, "text": text,
                                   "state": "done" if text.strip() else "wait", "error": ""}
            start = not self.running and any(f["state"] == "wait" for f in self.files.values())
            self.running = self.running or start
        if start:
            threading.Thread(target=self._work, daemon=True).start()
        return {"ids": ids}

    def _work(self) -> None:
        from .doctools import _start_pool
        from .filesearch import _pdf_lock
        from pdf_masker import workers

        while True:
            with self.lock:
                f = next((f for f in self.files.values() if f["state"] == "wait"), None)
                if f is None:
                    self.running = False
                    pool, self.pool = self.pool, None
                    break
                f["state"] = "reading"
            try:
                if self.pool is None:
                    self.pool = _start_pool(1)
                if self.pool is None:           # 하위 프로세스를 못 켜는 PC
                    with _pdf_lock:
                        f["text"] = read_picture(f["picture"])
                else:
                    f["text"] = self.pool.submit(read_picture, f["picture"]).result(timeout=OCR_LIMIT)
                f["state"] = "done"
            except Late:
                workers.terminate(self.pool)
                self.pool = None
                f.update(state="done", error="글자를 읽는 데 너무 오래 걸려 그만두었습니다.")
            except Exception as e:              # noqa: BLE001
                if self.pool is not None:
                    workers.terminate(self.pool)
                self.pool = None
                f.update(state="done", error=f"글자를 읽지 못했습니다. ({type(e).__name__})")
        if pool is not None:
            workers.terminate(pool)

    def state(self) -> list[dict]:
        with self.lock:
            return [{k: f[k] for k in ("id", "name", "state", "text", "error")} for f in self.files.values()]

    def picture(self, key: str) -> bytes | None:
        f = self.files.get(key)
        return f["picture"] if f else None

    def pictures(self, ids: list[str]) -> list[tuple[str, bytes]]:
        return [(self.files[i]["name"], self.files[i]["picture"]) for i in ids if i in self.files]

    def drop(self, key: str) -> None:
        with self.lock:
            if key:
                self.files.pop(key, None)
            else:
                self.files.clear()

    def busy(self) -> bool:
        return self.running

    def close(self) -> None:
        self.drop("")
        if self.pool is not None:
            from pdf_masker import workers

            workers.terminate(self.pool)


# ---------------------------------------------------------------- 이용내역 파일

class _Table(HTMLParser):
    """확장자만 xls 인 HTML 표 (카드사·하이패스 내려받기에 흔하다)."""

    def __init__(self):
        super().__init__()
        self.rows: list[list[str]] = []
        self.cell = False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            if not self.rows:
                self.rows.append([])
            self.rows[-1].append("")
            self.cell = True

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.cell = False

    def handle_data(self, data):
        if self.cell:
            self.rows[-1][-1] += data


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace")


def table_text(name: str, data: bytes) -> str:
    """표 파일을 탭으로 나눈 글로. 엑셀은 글자가 가장 많은 시트 하나."""
    import datetime as dt

    def cell(v) -> str:
        if v is None:
            return ""
        if isinstance(v, dt.datetime):
            return v.strftime("%Y-%m-%d %H:%M" if v.hour or v.minute else "%Y-%m-%d")
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return re.sub(r"\s+", " ", str(v)).strip()

    if data[:4] == b"PK\x03\x04":
        import openpyxl

        try:
            book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            for sheet in book.worksheets:               # 파일에 적힌 표 크기가 틀린 것이 있어(카드사 내려받기) 끝까지 읽는다
                sheet.reset_dimensions()
            sheets = [[[cell(v) for v in row] for _, row in zip(range(MAX_ROWS), sheet.iter_rows(values_only=True))] for sheet in book.worksheets]
        except Exception:                       # noqa: BLE001
            raise ReceiptError("엑셀 파일을 읽지 못했습니다. 표를 복사해 붙여 넣어 주세요.") from None
        rows = max(sheets, key=lambda s: sum(1 for row in s for v in row if v), default=[])
    elif data[:4] == b"\xd0\xcf\x11\xe0":
        raise ReceiptError("옛 엑셀(xls)이나 암호가 걸린 파일은 읽지 못합니다. 엑셀에서 열어 표를 복사해 붙여 넣어 주세요.")
    else:
        text = _decode(data)
        if "<table" in text.lower():
            table = _Table()
            table.feed(text)
            rows = [[cell(v) for v in row] for row in table.rows]
        else:
            lines = [line for line in text.splitlines() if line.strip()]
            tabbed = sum("\t" in line for line in lines) * 2 > len(lines)      # 금액의 쉼표가 많아도 탭으로 나눈 표는 탭으로
            try:
                rows = [[cell(v) for v in row] for row in csv.reader(io.StringIO(text), delimiter="\t" if tabbed else ",")]
            except csv.Error:
                raise ReceiptError("표로 읽을 수 없는 파일입니다.") from None
    return "\n".join("\t".join(row).rstrip("\t") for row in rows[:MAX_ROWS] if any(row))
