# SPDX-License-Identifier: AGPL-3.0-or-later
"""한글(.hwpx) 마스킹.

hwpx 는 XML 파일들을 묶은 zip 이다. 본문 XML 을 다시 만들지 않고, 개인정보에 해당하는
글자만 같은 자리에서 '*' 로 바꾼다. 그래서 서식·표·그림 등 나머지는 원본 그대로 남는다.
검사 대상: 본문, 표, 머리말·꼬리말, 각주·미주, 메모, 글상자, 누름틀·하이퍼링크 내용, 미리보기 글.
"""

from __future__ import annotations

import html
from dataclasses import replace
import re
import struct
import zipfile
import zlib
from pathlib import Path

from .masker import Finding, MaskOptions, MaskResult, _preview, detect, note_unsure
from .patterns import HY, _KEEP, Match, column_kind, column_pieces, find_pii, is_filled, mask_text, split_number

SUFFIX = ".hwpx"

_TOKEN = re.compile(r"<[^>]*>|[^<]+")
_TAG = re.compile(r"<(/?)(?:[\w.\-]+:)?([\w.\-]+)[^>]*?(/?)>$", re.S)
_CHAR = re.compile(r"&[^;\s]{1,10};|.", re.S)
_SECTION = re.compile(r"Contents/section\d+\.xml$", re.I)
_MASTER = re.compile(r"Contents/masterpage\d+\.xml$", re.I)
_PERSON_META = re.compile(
    r'(<opf:meta\s+name="(?:creator|lastsaveby)"[^>]*?)(?:/>|>[^<]*</opf:meta>)', re.I
)
_IMAGE = re.compile(r"BinData/.+\.(?:png|jpe?g|bmp|gif|tiff?|wmf|emf)$", re.I)


def _blank_png() -> bytes:
    """미리보기 그림을 대신할 흰색 1x1 PNG."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixel = zlib.compress(b"\x00\xff\xff\xff")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixel) + chunk(b"IEND", b"")


_SPACE_TAGS = {"tab", "br", "cr", "lineBreak", "nbSpace", "fwSpace", "ptab"}
_HYPHEN_TAGS = {"noBreakHyphen", "hyphen"}
# 변경 추적: 넣은 글과 지운 글 (워드는 감싸는 태그, 한글은 시작·끝 표시)
_LAYERS = {"ins": "new", "moveTo": "new", "del": "old", "moveFrom": "old"}
_MARKS = {"insertBegin": "new", "deleteBegin": "old", "insertEnd": None, "deleteEnd": None}
# 글자 밖에 든 내용: 콤보 상자 항목, 책갈피·누름틀 이름, 설명
_HWPX_ATTRS = re.compile(r'(\s(?:displayText|name|value|text|caption|helpText|title|prompt|command)=")([^"]*)(")')
_CHANGE_AUTHOR = re.compile(r'(<(?:[\w.\-]+:)?trackChangeAuthor\b[^>]*?\sname=")([^"]*)(")')
_OLE = re.compile(r"BinData/.+\.ole$", re.I)


def _mask_hwpx_attrs(xml: str, opts: MaskOptions, result: MaskResult, section: int) -> str:
    def fix(m: re.Match) -> str:
        value = html.unescape(m.group(2))
        matches = detect(value, opts) if len(value) > 5 else []
        for found in matches:
            result.findings.append(Finding(section, found.kind, _preview(found.text), "글자 밖의 내용"))
        return m.group(1) + html.escape(mask_text(value, matches, opts.partial), quote=True) + m.group(3) if matches else m.group(0)

    if opts.clear_metadata:
        xml = _CHANGE_AUTHOR.sub(r"\1Author\3", xml)
    return _HWPX_ATTRS.sub(fix, xml)


_GRID = re.compile(r"<(/?)(?:[\w.\-]+:)?(tbl|tr|tc|cellAddr|cellSpan|gridSpan)\b([^>]*?)(/?)>")


def _cell_places(xml: str) -> list[tuple[int, int, int, int]]:
    """칸(<tc>)마다 (표 번호, 줄, 열, 폭). 한글은 칸에 적힌 주소를, 워드는 합친 칸의 폭을 따라 센다."""
    places: list[list[int]] = []
    tables: list[list[int]] = []          # [표 번호, 줄, 다음 열]
    cells: list[list[int]] = []           # [places 의 자리, 폭]
    count = 0
    for m in _GRID.finditer(xml):
        closing, name, attrs, empty = m.group(1) == "/", m.group(2), m.group(3), m.group(4) == "/"
        if name == "tbl" and not empty:
            if closing:
                if tables:
                    tables.pop()
            else:
                count += 1
                tables.append([count, -1, 0])
        elif name == "tr" and tables and not closing and not empty:
            tables[-1][1] += 1
            tables[-1][2] = 0
        elif name == "tc" and tables and not empty:
            if not closing:
                places.append([*tables[-1], 1])
                cells.append([len(places) - 1, 1])
            elif cells:
                _, span = cells.pop()
                tables[-1][2] += span
        elif name == "cellAddr" and cells:
            col, row = re.search(r'colAddr="(\d+)"', attrs), re.search(r'rowAddr="(\d+)"', attrs)
            if col and row:
                places[cells[-1][0]][1:3] = [int(row.group(1)), int(col.group(1))]
        elif name in ("gridSpan", "cellSpan") and cells:
            span = re.search(r'(?:val|colSpan)="(\d+)"', attrs)
            if span:
                places[cells[-1][0]][3] = min(int(span.group(1)), 63)
                if name == "gridSpan":
                    cells[-1][1] = int(span.group(1))
    return [tuple(p) for p in places]


def _mask_xml(xml: str, opts: MaskOptions, result: MaskResult, section: int, where: str,
              text_tags: tuple[str, ...] = ("t",), names: set[str] | None = None) -> str:
    """XML 글에서 개인정보를 찾아 기록하고, 가린 XML 을 돌려준다.

    한 문단의 글자는 서식이 바뀔 때마다 여러 조각(<hp:t>)으로 나뉘므로,
    문단 단위로 이어 붙여 찾은 뒤 각 글자의 원래 위치에서 바꾼다.
    """
    edits: list[tuple[int, int]] = []
    prev: list[str | None] = [None]   # 바로 앞 문단 (표의 '성명' 칸 다음 칸 이름 찾기용)

    def flush(chars: list[tuple[str, int | None, int | None, str | None]]) -> None:
        side(chars)
        layers = {c[3] for c in chars}
        if "old" in layers:
            # 변경 추적: 고친 뒤의 글과 고치기 전의 글을 따로 본다. 이어 붙이면 두 번호가 한 덩어리가 되어 놓친다
            known = look([c for c in chars if c[3] != "old"], set())
            look([c for c in chars if c[3] != "new"], known)
        else:
            look(chars, set())

    places = _cell_places(xml) if "tbl" in xml else []
    seen_cells = 0
    cell: list[tuple[int, int, int, int]] = []                  # 지금 들어 있는 칸 (표 안의 표를 위한 스택)
    heads: dict[tuple[int, int], tuple[str, int]] = {}     # (표, 열) → (성명·생년월일·주소, 머리글이 있는 줄)

    doubt: set[tuple[int, int]] = set()                    # 양식의 이름표일지도 모르는 열. 바로 아래 칸을 보고 정한다
    latest: list = [None]                                  # 바로 앞에서 본 머리글

    def under(text: str) -> str | None:
        """'성명' 같은 머리글이 있는 열의 칸이면 그 머리글의 종류."""
        if not cell or not text.strip():
            return None
        table, row, col, wide = cell[-1]
        kind = column_kind(text)
        if kind:
            for c in range(col, col + wide):
                heads[table, c] = (kind, row)
                doubt.discard((table, c))
            latest[0] = (table, row, col, kind)
            return None
        if latest[0] and latest[0][:2] == (table, row) and latest[0][2] < col:
            if is_filled(latest[0][3], text):
                doubt.add((table, latest[0][2]))
            latest[0] = None
        kind, line = heads.get((table, col), (None, 0))
        if kind and row > line and (table, col) in doubt:
            doubt.discard((table, col))
            if next(column_pieces(kind, text), None) is None:
                heads.pop((table, col))
                return None
        return kind if row > line else None

    def look(chars, known: set) -> set:
        text = "".join(c[0] for c in chars)
        column = under(text)
        found = detect(text, opts, prev[0], column)
        if column:
            note_unsure(result, opts, column, text, where, found)
        for m in found:
            place = tuple(c[1] for c in chars[m.start:m.end])
            if place in known:
                continue
            known.add(place)
            if names is not None and m.kind == "name":
                names.add(m.text.strip())
            result.findings.append(Finding(section, m.kind, _preview(m.text), where))
            s, e = (m.mask_start, m.mask_end) if opts.partial else (m.start, m.end)
            for ch, start, end, _ in chars[s:e]:
                if start is not None and ch not in _KEEP and ch not in m.keep:
                    edits.append((start, end))
        if text.strip() and "\n" not in text:
            prev[0] = text
        return known

    run: list[tuple[str, list]] = []                       # 나란한 칸에 이어진 숫자들 (글, 글자들)
    spot: list = [None, None, ""]                          # 바로 앞에 본 칸, run 의 첫 칸, 그 왼쪽 칸의 글
    tops: dict[tuple[int, int], tuple[str, int]] = {}      # (표, 열) → (위쪽에 있는 짧은 글, 그 글이 있는 칸의 첫 열)

    def join() -> None:
        if len(run) > 1:
            table, _, col, _ = spot[1]
            top = tops.get((table, col), ("", -1))
            names = [spot[2]] + ([top[0]] if any(tops.get((table, c), ("", -2))[1] == top[1] for c in range(col + 1, spot[0][2] + 1)) else [])      # 머리글이 첫 두 칸을 덮을 때만
            for _, parts, sep in split_number([t for t, _ in run], [n.strip() for n in names if n.strip()], [True] * len(run)):
                text = sep.join(parts)
                m = next((m for m in find_pii(text, opts.kinds, (), (), opts.exceptions) if m.start == 0 and m.end == len(text)), None)
                if m is None:
                    continue
                result.findings.append(Finding(section, m.kind, _preview(text), where))
                hidden, at = mask_text(text, [m], opts.partial), 0
                for (own, chars), part in zip(run, parts):
                    lead = at + len(part) - len(own)
                    edits.extend((c[1], c[2]) for i, c in enumerate(chars) if hidden[lead + i] == "*")
                    at += len(part) + len(sep)
                break
        run.clear()

    def side(chars) -> None:
        """칸마다 나눠 적은 번호를 모은다. 숫자가 아닌 칸이나 다음 줄이 나오면 모은 것을 본다."""
        text = "".join(c[0] for c in chars).strip()
        if not text:
            return
        here = cell[-1] if cell else None
        near = bool(here and spot[0] and here[:2] == spot[0][:2] and 0 < here[2] - spot[0][2] <= spot[0][3] + 2)
        number = here and re.fullmatch(r"\d{1,8}", text) and all(c[3] != "old" for c in chars)
        if run and near and re.fullmatch(HY, text):
            spot[0] = here
            return
        if not (number and near):
            join()
        if number:
            if not run:
                spot[1], spot[2] = here, last[0] if near else ""
            run.append((text, [c for c in chars if c[0].isdigit()]))
        elif here and len(text) <= 20:
            for c in range(here[2], here[2] + here[3]):
                tops[here[0], c] = (text, here[2])
        spot[0], last[0] = here, text

    last: list[str] = [""]
    layer: list[str | None] = [None]

    def chars_of(raw: str, offset: int):
        for c in _CHAR.finditer(raw):
            ch = html.unescape(c.group())
            yield (ch if len(ch) == 1 else " ", offset + c.start(), offset + c.end(), layer[0])

    paragraphs: list[list] = []   # 중첩된 문단(표 안의 문단 등)을 위한 스택
    in_text = 0
    for tok in _TOKEN.finditer(xml):
        raw = tok.group()
        if raw[0] != "<":
            if in_text and paragraphs:
                paragraphs[-1].extend(chars_of(raw, tok.start()))
            elif raw.strip():
                flush(list(chars_of(raw, tok.start())))  # 문단 밖의 글 (누름틀·링크 내용 등)
            continue
        tag = _TAG.match(raw)
        if tag is None or raw.startswith(("<?", "<!")):
            continue
        closing, name, empty = tag.group(1) == "/", tag.group(2), tag.group(3) == "/"
        if name == "tc" and not empty and places:
            if closing:
                if cell:
                    cell.pop()
            else:
                cell.append(places[min(seen_cells, len(places) - 1)])
                seen_cells += 1
        if name == "p" and not empty:
            if closing:
                if paragraphs:
                    flush(paragraphs.pop())
                in_text = 0
            else:
                if paragraphs:
                    paragraphs[-1].append(("\n", None, None, None))  # 바깥 문단과 이어지지 않게
                paragraphs.append([])
        elif name in text_tags and not empty:
            in_text = max(in_text + (-1 if closing else 1), 0)
        elif name in _LAYERS and not empty:
            layer[0] = None if closing else _LAYERS[name]
        elif name in _MARKS:
            layer[0] = _MARKS[name]
        elif paragraphs and not closing and (name in _SPACE_TAGS or name in _HYPHEN_TAGS):
            # 글 사이의 탭·줄바꿈 등은 공백으로 본다 (워드는 탭이 글 조각 밖에 있음).
            # 형광펜 시작처럼 자리를 차지하지 않는 표시는 없는 것으로 본다. 번호 가운데에 있어도 이어서 찾게
            paragraphs[-1].append(("-" if name in _HYPHEN_TAGS else "\n" if name in ("lineBreak", "br", "cr") else " ", None, None, layer[0]))
    while paragraphs:
        flush(paragraphs.pop())
    join()

    pieces, at = [], 0
    for start, end in sorted(set(edits)):
        pieces += (xml[at:start], "*")
        at = end
    return "".join((*pieces, xml[at:]))


def _decode_xml(data: bytes, name: str) -> str:
    text = data.decode("utf-8", errors="strict") if data[:3] != b"\xef\xbb\xbf" else data[3:].decode("utf-8")
    if not text.lstrip().startswith("<"):
        raise ValueError("본문을 읽을 수 없습니다.")
    return text


_PREVIEW_CELL = re.compile(r"<([^<>\r\n]*)>")


def _mask_preview(text: str, opts: MaskOptions, found: list, names: set[str] = frozenset()) -> str:
    """미리보기 글(PrvText.txt)을 가린다. 표는 '<성명><홍길동>' 처럼 칸마다 <> 로 묶여 있으므로
    칸을 하나씩, 바로 앞 칸을 이름표로 삼아 검사한다 ('성명' 칸 다음 칸의 이름 찾기).
    머리글 아래로 이어지는 열도 보고, 합친 칸 때문에 열이 어긋나는 것은 본문에서 찾은 이름(names)으로 가린다."""
    out = list(text)
    prev, heads = None, {}
    for line in re.finditer(r"[^\n]+", text):
        cells = list(_PREVIEW_CELL.finditer(line.group()))
        # 칸과 칸 밖의 글을 순서대로 나눈다
        spans, pos = [], 0
        for c in cells:
            spans.append((pos, c.start()))
            spans.append(c.span(1))
            pos = c.end()
        spans.append((pos, len(line.group())))
        if not cells:
            heads = {}
        kinds = {i: column_kind(c.group(1)) for i, c in enumerate(cells)}
        for at, (s, e) in enumerate(spans):
            piece, i = line.group()[s:e], at // 2 if at % 2 else None
            if not piece.strip():
                continue
            matches = detect(piece, opts, prev, None if i is None or kinds[i] else heads.get(i))
            if not matches and piece.strip() in names:
                matches = [Match("name", 0, len(piece), 0, len(piece), piece)]
            found.extend(matches)
            if matches:
                base = line.start() + s
                out[base:base + len(piece)] = mask_text(piece, matches, opts.partial)
            prev = piece.strip()
        heads.update({i: k for i, k in kinds.items() if k})
    return "".join(out)


def _process(src: Path, dst: Path | None, opts: MaskOptions, recheck: bool = False) -> MaskResult:
    result = MaskResult(source=src, output=dst, unit="개 구역")
    try:
        zin = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise ValueError("한글 파일을 열 수 없습니다. 손상되었거나 hwpx 형식이 아닙니다.") from None

    out: list[tuple[zipfile.ZipInfo, bytes]] = []
    from .images import ImageMasker, is_image

    images = ImageMasker(opts, result, apply=dst is not None)
    objects, names, preview = 0, set(), None
    with zin:
        for info in zin.infolist():
            data = zin.read(info)
            name = info.filename
            if _SECTION.search(name) or _MASTER.search(name):
                is_master = bool(_MASTER.search(name))
                if not is_master:
                    result.pages += 1
                try:
                    xml = _decode_xml(data, name)
                except (UnicodeDecodeError, ValueError):
                    raise ValueError(
                        "암호가 걸린 한글 파일입니다. 한글에서 암호를 해제해 다시 저장한 뒤 시도하세요."
                    ) from None
                where = "바탕쪽" if is_master else Path(name).stem
                data = _mask_xml(xml, opts, result, max(result.pages, 1), where, names=names)
                data = _mask_hwpx_attrs(data, opts, result, max(result.pages, 1)).encode("utf-8")
            elif name.lower() == "preview/prvtext.txt":
                # 미리보기 글에도 본문이 들어 있다. 본문에서 이미 센 것이므로 건수에는 넣지 않고,
                # 저장 후 재검사(recheck)에서만 남은 것을 센다. 본문에서 찾은 이름을 써야 하므로 다 읽은 뒤에 가린다.
                preview = len(out)
            elif name.lower().startswith("preview/") and name.lower().endswith(".png"):
                data = _blank_png()  # 첫 쪽이 그대로 찍힌 미리보기 그림은 빈 그림으로 바꾼다
            elif name.lower() == "contents/content.hpf":
                xml = data.decode("utf-8")
                if opts.clear_metadata:
                    xml = _PERSON_META.sub(r"\1/>", xml)
                # 제목은 한글이 본문 첫 줄로 채우는 일이 많아 내용도 본다
                data = _mask_xml(xml, opts, result, 1, "문서 정보").encode("utf-8")
            elif name.lower().endswith(".xml") and not name.lower().startswith("meta-inf/"):
                try:                                   # 차트, 머리 정보, 설정 등 나머지
                    xml = data.decode("utf-8")
                except UnicodeDecodeError:
                    pass
                else:
                    new = _mask_hwpx_attrs(_mask_xml(xml, opts, result, 1, "차트" if "chart" in name.lower() else "문서 설정"), opts, result, 1)
                    if new != xml:
                        data = new.encode("utf-8")
            elif _OLE.search(name):
                objects += 1
            elif is_image(name):
                data = images(name, data)
            out.append((info, data))

    if preview is not None:
        info, data = out[preview]
        for encoding in ("utf-8", "utf-16"):
            try:
                text = data.decode(encoding)
            except UnicodeDecodeError:
                continue
            found = []
            data = _mask_preview(text, opts, found, names).encode(encoding)
            if recheck:
                result.findings.extend(Finding(1, m.kind, _preview(m.text), "미리보기 글") for m in found)
            break
        out[preview] = (info, data)

    if result.pages == 0:
        raise ValueError("한글 파일에서 본문을 찾을 수 없습니다. hwpx 형식이 맞는지 확인하세요.")
    images.notes()
    if objects:
        result.notes.append(f"문서에 붙여 넣은 개체(엑셀 표 등) {objects}개는 검사하지 않았습니다.")

    if dst is not None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(dst, "w") as zout:
            for info, data in out:
                zout.writestr(info, data)  # 원래의 순서·압축 방식 유지
    return result


def scan_hwpx(path: str | Path, opts: MaskOptions | None = None) -> MaskResult:
    """파일을 바꾸지 않고 탐지만 한다."""
    return _process(Path(path), None, opts or MaskOptions())


def mask_hwpx(src: str | Path, dst: str | Path, opts: MaskOptions | None = None) -> MaskResult:
    """src 의 개인정보를 가려 dst 로 저장한다. 원본은 바꾸지 않는다."""
    opts = opts or MaskOptions()
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        raise ValueError("원본 파일을 덮어쓸 수 없습니다. 다른 저장 위치를 지정하세요.")
    result = _process(src, dst, opts)
    # 저장된 결과를 다시 열어 남은 개인정보가 없는지 확인
    # 그림은 처리하면서 이미 다시 확인했으므로 글만 재검사한다
    result.remaining += len(_process(dst, None, replace(opts, ocr=False), recheck=True).findings)
    return result
