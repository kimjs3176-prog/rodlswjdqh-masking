# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF 편집: 쪽의 차례를 바꾸고 돌리고 빼고 빈 쪽을 넣으며, 쪽 위에 글·표시·그림을 얹거나 있던 글을 고치고 지운다.

화면은 쪽마다 {from: 원본의 몇째 쪽(0부터, 빈 쪽이면 None), turn: 더 돌린 각도, w, h, items: [...]} 를 보낸다.
항목의 자리는 그 항목을 넣을 때 보이던 쪽에 대한 비율(0~1)이고, t 는 그때 쪽을 더 돌려 둔 각도다. 그래서 글을 넣은 뒤
쪽을 돌리면 글도 함께 돌아간다.

지우기와 글 고치기는 덮는 것이 아니라 아래의 글자를 정말로 없앤다. 뺀 쪽의 내용도 파일에 남기지 않는다.
save 는 망가진 PDF 가 프로그램까지 끝내지 않도록 doctools 가 따로 띄운 프로세스에서 부른다.
"""

from __future__ import annotations

import base64
import math
import os
import re
from pathlib import Path

MAX_ITEMS = 20000
LINE = 1.3                                  # 줄 간격 (화면의 line-height 와 같게)
WINDOWS_FONT = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "Fonts" / "malgun.ttf"


class Locked(ValueError):
    pass


def open_pdf(path: str, password: str = ""):
    import pymupdf

    if not os.path.isfile(path):
        raise ValueError("파일을 찾을 수 없습니다. 옮기거나 지운 것 같습니다.")
    pymupdf.TOOLS.mupdf_display_errors(False)
    try:
        doc = pymupdf.open(path, filetype="pdf")
    except Exception as e:                  # noqa: BLE001 — 망가진 파일
        raise ValueError(f"읽을 수 없습니다. 파일이 망가졌을 수 있습니다. ({type(e).__name__})") from None
    if doc.needs_pass and not doc.authenticate(password or ""):
        doc.close()
        raise Locked("암호가 맞지 않습니다. 다시 넣어 주세요." if password else "암호가 걸린 PDF 입니다. ‘암호 넣기’를 눌러 주세요.")
    if not doc.page_count:
        doc.close()
        raise ValueError("쪽이 없는 PDF 입니다.")
    return doc


def _font():
    """넣는 글의 글꼴. 윈도우면 맑은 고딕, 없으면 MuPDF 에 든 한글 글꼴."""
    import pymupdf

    if WINDOWS_FONT.is_file():
        try:
            return pymupdf.Font(fontfile=str(WINDOWS_FONT))
        except Exception:                   # noqa: BLE001
            pass
    return pymupdf.Font("korea")


def _drop_of(font) -> float:
    """글 상자의 위에서 첫 줄의 밑선까지 (글자 크기에 대한 비율). 화면이 줄 간격을 나누는 방식과 같다."""
    return (LINE - (font.ascender - font.descender)) / 2 + font.ascender


# ---------------------------------------------------------------- 화면에 보여 줄 것

def info(path: str, password: str = "") -> dict:
    with open_pdf(path, password) as doc:
        return {"pages": [[p.rect.width, p.rect.height] for p in doc], "signed": doc.get_sigflags() > 0}


def picture(path: str, password: str, number: int, turn: int, width: int) -> dict:
    """turn 만큼 더 돌린 쪽의 그림."""
    import pymupdf

    with open_pdf(path, password) as doc:
        page = doc[max(0, min(number, doc.page_count - 1))]
        page.set_rotation((page.rotation + turn) % 360)
        zoom = min(max(60, min(width, 2400)) / page.rect.width, 3400 / page.rect.height)
        data = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")
        return {"image": "data:image/png;base64," + base64.b64encode(data).decode("ascii")}


def lines(path: str, password: str, number: int, turn: int) -> list[dict]:
    """고칠 수 있는 글줄. 보이는 쪽에서 가로로 쓰인 것만."""
    import pymupdf

    out: list[dict] = []
    with open_pdf(path, password) as doc:
        page = doc[max(0, min(number, doc.page_count - 1))]
        page.set_rotation((page.rotation + turn) % 360)
        w, h, m, drop = page.rect.width, page.rect.height, page.rotation_matrix, _drop_of(_font())
        for block in page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]:
            for line in block.get("lines", ()):
                spans = [s for s in line["spans"] if s["text"]]
                text = "".join(s["text"] for s in spans)
                dx, dy = line["dir"]
                if not text.strip() or dx * m.a + dy * m.c < 0.99:
                    continue
                box = (pymupdf.Rect(line["bbox"]) * m) & page.rect
                if box.is_empty:
                    continue
                main = max(spans, key=lambda s: len(s["text"].strip()))
                start = pymupdf.Point(spans[0]["origin"]) * m
                size = round(main["size"], 1)
                out.append({"text": text.rstrip(), "size": size, "color": f"#{main['color'] & 0xFFFFFF:06x}",
                            "x": start.x / w, "y": (start.y - size * drop) / h, "over": [box.x0 / w, box.y0 / h, box.x1 / w, box.y1 / h]})
    return out[:3000]


# ---------------------------------------------------------------- 고친 PDF 만들기

def _num(value, low: float, high: float) -> float:
    v = float(value)
    if not math.isfinite(v):
        raise ValueError("잘못된 자리입니다.")
    return min(high, max(low, v))


def _color(value) -> tuple:
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", str(value or ""))
    code = m[1] if m else "000000"
    return tuple(int(code[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _box(value, w: float, h: float):
    import pymupdf

    x0, y0, x1, y1 = (_num(v, -1, 2) for v in value)
    return pymupdf.Rect(min(x0, x1) * w, min(y0, y1) * h, max(x0, x1) * w, max(y0, y1) * h)


def _erase(page, items: list[dict]) -> None:
    """지우기로 고른 곳과 고친 글의 원래 글자를 없앤다. (쪽은 항목을 넣을 때의 방향으로 돌려 둔 상태)"""
    import pymupdf

    w, h, back = page.rect.width, page.rect.height, page.derotation_matrix
    wiped = [(_box(i["box"], w, h) & page.rect) * back for i in items if i["type"] == "erase"]
    wiped = [r for r in wiped if not r.is_empty]
    for r in wiped:
        for widget in list(page.widgets() or ()):       # 입력 칸과 메모의 글은 쪽의 글과 따로 들어 있다
            if widget.rect.intersects(r):
                page.delete_widget(widget)
        for note in list(page.annots() or ()):
            if note.rect.intersects(r):
                page.delete_annot(note)
    if wiped:
        for r in wiped:
            page.add_redact_annot(r, fill=(1, 1, 1))
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
    old = [_box(i["over"], w, h) for i in items if i["type"] == "text" and i.get("over")]
    for r in old:                           # 위아래 줄의 글자를 건드리지 않게 가운데 띠만
        band = pymupdf.Rect(r.x0 + 0.3, r.y0 + r.height * 0.42, r.x1 - 0.3, r.y0 + r.height * 0.58)
        if not band.is_empty:
            page.add_redact_annot(band * back, fill=False)
    if old:                                 # 글자만 없애고 바탕색과 줄은 그대로 둔다
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)


def _draw(page, items: list[dict], images: dict[str, bytes], font) -> None:
    """얹을 것들을 빈 쪽(보이는 쪽과 같은 크기)에 그린다."""
    import pymupdf

    w, h, drop = page.rect.width, page.rect.height, _drop_of(font)
    for i in items:
        kind = i["type"]
        if kind == "text":
            text, size = str(i.get("text") or "").replace("\t", "    ").replace("\r", ""), _num(i.get("size") or 12, 2, 400)
            writer, some = pymupdf.TextWriter(page.rect), False
            for n, line in enumerate(text[:20000].split("\n")):
                if line.strip():
                    writer.append((_num(i["x"], -1, 2) * w, _num(i["y"], -1, 2) * h + size * (drop + n * LINE)), line, font=font, fontsize=size)
                    some = True
            if some:
                writer.write_text(page, color=_color(i.get("color")))
        elif kind == "mark":
            page.draw_rect(_box(i["box"], w, h), color=None, fill=_color(i.get("color")), fill_opacity=0.4)
        elif kind == "frame":
            page.draw_rect(_box(i["box"], w, h), color=_color(i.get("color")), width=_num(i.get("width") or 1.5, 0.2, 40))
        elif kind == "pen":
            points = [(_num(x, -1, 2) * w, _num(y, -1, 2) * h) for x, y in i.get("points") or ()][:20000]
            if len(points) == 1:
                points.append((points[0][0] + 0.1, points[0][1]))
            if points:
                shape = page.new_shape()
                shape.draw_polyline(points)
                shape.finish(color=_color(i.get("color")), width=_num(i.get("width") or 1.5, 0.2, 40), lineCap=1, lineJoin=1, closePath=False)
                shape.commit()
        elif kind == "image":
            data, box = images.get(str(i.get("image"))), _box(i["box"], w, h)
            if data and not box.is_empty:
                page.insert_image(box, stream=data, keep_proportion=False)


def _kids(doc, xref: int, key: str) -> list[int]:
    kind, value = doc.xref_get_key(xref, key)
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]))
    return [int(x) for x in re.findall(r"(\d+) 0 R", value)] if kind in ("array", "xref") else []


def _forget(doc, gone: list[int]) -> None:
    """뺄 쪽들의 내용을 비운다. 입력 칸 목록이나 문서 구조가 그 쪽을 가리키고 있으면 쪽을 빼도 파일에 남기 때문이다."""
    dead: set[int] = set()

    def drop(xref: int) -> None:
        if xref in dead:
            return
        dead.add(xref)
        kind, up = doc.xref_get_key(xref, "Parent")
        doc.update_object(xref, "<<>>")
        if kind == "xref":                  # 같은 입력 칸이 다른 쪽에도 있으면 그쪽은 남긴다
            parent = int(up.split()[0])
            left = [k for k in _kids(doc, parent, "Kids") if k not in dead]
            if left:
                doc.xref_set_key(parent, "Kids", "[" + " ".join(f"{k} 0 R" for k in left) + "]")
            else:
                drop(parent)

    for n in gone:
        page = doc[n]
        fields = [x for x, kind, _ in page.annot_xrefs() if kind == 19]
        others = [x for x, kind, _ in page.annot_xrefs() if kind != 19]
        xref = page.xref
        page = None
        for x in fields:
            drop(x)
        for x in others:
            doc.update_object(x, "<<>>")
        for key in doc.xref_get_keys(xref):
            if key not in ("Type", "Parent", "MediaBox"):
                doc.xref_set_key(xref, key, "null")
    root = doc.pdf_catalog()
    if dead:
        kind, value = doc.xref_get_key(root, "AcroForm")
        if kind == "xref":
            form = int(value.split()[0])
            left = [k for k in _kids(doc, form, "Fields") if k not in dead]
            doc.xref_set_key(form, "Fields", "[" + " ".join(f"{k} 0 R" for k in left) + "]")
        elif kind == "dict":
            left = [k for k in _kids(doc, root, "AcroForm/Fields") if k not in dead]
            doc.xref_set_key(root, "AcroForm/Fields", "[" + " ".join(f"{k} 0 R" for k in left) + "]")
    doc.xref_set_key(root, "StructTreeRoot", "null")     # 문서 구조(읽기 도우미용)에는 뺀 쪽의 글이 들어 있을 수 있다


def save(path: str, password: str, pages: list[dict], images: dict[str, str], dest: str) -> dict:
    """고친 PDF 를 dest 에 저장한다."""
    import pymupdf

    if not pages:
        raise ValueError("남은 쪽이 없습니다. 한 쪽은 남겨 주세요.")
    if sum(len(p.get("items") or ()) for p in pages) > MAX_ITEMS:
        raise ValueError("넣은 것이 너무 많습니다.")
    pictures = {}
    for key, url in images.items():
        try:
            pictures[str(key)] = base64.b64decode(str(url).partition(",")[2], validate=True)
        except ValueError:
            raise ValueError("넣은 그림을 읽을 수 없습니다. 다시 넣어 주세요.") from None
    font = _font()
    with open_pdf(path, password) as doc, pymupdf.open() as extra:
        kept = [int(p["from"]) for p in pages if p.get("from") is not None]
        if len(set(kept)) != len(kept) or any(not 0 <= n < doc.page_count for n in kept):
            raise ValueError("파일에 없는 쪽이 있습니다. 편집 창을 다시 열어 주세요.")
        notes = ["전자서명이 있던 PDF 입니다. 고치면 서명이 효력을 잃습니다."] if doc.get_sigflags() > 0 else []
        gone = [n for n in range(doc.page_count) if n not in set(kept)]
        blanks = []                         # 빈 쪽은 맨 뒤에 만들어 두고 함께 차례를 맞춘다
        for p in pages:
            if p.get("from") is None:
                blanks.append(doc.page_count)
                doc.new_page(width=_num(p.get("w") or 595, 30, 14000), height=_num(p.get("h") or 842, 30, 14000))
        waiting = iter(blanks)
        order = [int(p["from"]) if p.get("from") is not None else next(waiting) for p in pages]
        laid = []                           # (쪽, 방향, extra 의 쪽)
        for n, p in zip(order, pages):
            page, first = doc[n], doc[n].rotation
            groups: dict[int, list[dict]] = {}
            for i in p.get("items") or ():
                groups.setdefault(int(i.get("t") or 0) // 90 * 90 % 360, []).append(i)
            for t, items in groups.items():
                page.set_rotation((first + t) % 360)
                _erase(page, items)
            for t, items in groups.items():
                page.set_rotation((first + t) % 360)
                sheet = extra.new_page(width=page.rect.width, height=page.rect.height)
                _draw(sheet, items, pictures, font)
                laid.append((n, page.rotation, sheet.number))
            page.set_rotation((first + int(p.get("turn") or 0) // 90 * 90) % 360)
        if laid:
            try:
                extra.subset_fonts()        # 쓴 글자만 남긴다
            except Exception:               # noqa: BLE001 — 줄이지 못하면 글꼴째 넣는다
                pass
        for n, rotation, sheet in laid:
            page = doc[n]
            last = page.rotation
            page.wrap_contents()
            page.set_rotation(0)
            page.show_pdf_page(page.rect, extra, sheet, rotate=rotation)
            page.set_rotation(last)
        page = None
        if gone:
            _forget(doc, gone)
        if order != list(range(doc.page_count)):
            doc.select(order)
        doc.save(dest, garbage=3, deflate=True, encryption=pymupdf.PDF_ENCRYPT_NONE)
        return {"pages": len(pages), "notes": notes}
