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

from .masker import Finding, MaskOptions, MaskResult, _preview, detect
from .patterns import _KEEP, mask_text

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


_SPACE_TAGS = {"tab", "br", "cr", "lineBreak", "noBreakHyphen"}


def _mask_xml(xml: str, opts: MaskOptions, result: MaskResult, section: int, where: str,
              text_tags: tuple[str, ...] = ("t",)) -> str:
    """XML 글에서 개인정보를 찾아 기록하고, 가린 XML 을 돌려준다.

    한 문단의 글자는 서식이 바뀔 때마다 여러 조각(<hp:t>)으로 나뉘므로,
    문단 단위로 이어 붙여 찾은 뒤 각 글자의 원래 위치에서 바꾼다.
    """
    edits: list[tuple[int, int]] = []
    prev: list[str | None] = [None]   # 바로 앞 문단 (표의 '성명' 칸 다음 칸 이름 찾기용)

    def flush(chars: list[tuple[str, int | None, int | None]]) -> None:
        text = "".join(c for c, _, _ in chars)
        for m in detect(text, opts, prev[0]):
            result.findings.append(Finding(section, m.kind, _preview(m.text), where))
            s, e = (m.mask_start, m.mask_end) if opts.partial else (m.start, m.end)
            for ch, start, end in chars[s:e]:
                if start is not None and ch not in _KEEP and ch not in m.keep:
                    edits.append((start, end))
        if text.strip() and "\n" not in text:
            prev[0] = text

    def chars_of(raw: str, offset: int):
        for c in _CHAR.finditer(raw):
            ch = html.unescape(c.group())
            yield (ch if len(ch) == 1 else " ", offset + c.start(), offset + c.end())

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
        if name == "p" and not empty:
            if closing:
                if paragraphs:
                    flush(paragraphs.pop())
                in_text = 0
            else:
                if paragraphs:
                    paragraphs[-1].append(("\n", None, None))  # 바깥 문단과 이어지지 않게
                paragraphs.append([])
        elif name in text_tags and not empty:
            in_text = max(in_text + (-1 if closing else 1), 0)
        elif paragraphs and not closing and (in_text or name in _SPACE_TAGS):
            # 글 사이의 탭·줄바꿈 등은 공백으로 본다 (워드는 탭이 글 조각 밖에 있음)
            paragraphs[-1].append(("\n" if name in ("lineBreak", "br", "cr") else " ", None, None))
    while paragraphs:
        flush(paragraphs.pop())

    for start, end in sorted(set(edits), reverse=True):
        xml = xml[:start] + "*" + xml[end:]
    return xml


def _decode_xml(data: bytes, name: str) -> str:
    text = data.decode("utf-8", errors="strict") if data[:3] != b"\xef\xbb\xbf" else data[3:].decode("utf-8")
    if not text.lstrip().startswith("<"):
        raise ValueError("본문을 읽을 수 없습니다.")
    return text


_PREVIEW_CELL = re.compile(r"<([^<>\r\n]*)>")


def _mask_preview(text: str, opts: MaskOptions, found: list) -> str:
    """미리보기 글(PrvText.txt)을 가린다. 표는 '<성명><홍길동>' 처럼 칸마다 <> 로 묶여 있으므로
    칸을 하나씩, 바로 앞 칸을 이름표로 삼아 검사한다 ('성명' 칸 다음 칸의 이름 찾기)."""
    out = list(text)
    prev = None
    for line in re.finditer(r"[^\n]+", text):
        cells = list(_PREVIEW_CELL.finditer(line.group()))
        # 칸과 칸 밖의 글을 순서대로 나눈다
        spans, pos = [], 0
        for c in cells:
            spans.append((pos, c.start()))
            spans.append(c.span(1))
            pos = c.end()
        spans.append((pos, len(line.group())))
        for s, e in spans:
            piece = line.group()[s:e]
            if not piece.strip():
                continue
            matches = detect(piece, opts, prev)
            found.extend(matches)
            if matches:
                base = line.start() + s
                out[base:base + len(piece)] = mask_text(piece, matches, opts.partial)
            prev = piece.strip()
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
                data = _mask_xml(xml, opts, result, max(result.pages, 1), where).encode("utf-8")
            elif name.lower() == "preview/prvtext.txt":
                # 미리보기 글에도 본문이 들어 있다. 본문에서 이미 센 것이므로 건수에는 넣지 않고,
                # 저장 후 재검사(recheck)에서만 남은 것을 센다.
                for encoding in ("utf-8", "utf-16"):
                    try:
                        text = data.decode(encoding)
                    except UnicodeDecodeError:
                        continue
                    found = []
                    data = _mask_preview(text, opts, found).encode(encoding)
                    if recheck:
                        result.findings.extend(Finding(1, m.kind, _preview(m.text), "미리보기 글") for m in found)
                    break
            elif name.lower().startswith("preview/") and name.lower().endswith(".png"):
                data = _blank_png()  # 첫 쪽이 그대로 찍힌 미리보기 그림은 빈 그림으로 바꾼다
            elif name.lower() == "contents/content.hpf" and opts.clear_metadata:
                data = _PERSON_META.sub(r"\1/>", data.decode("utf-8")).encode("utf-8")
            elif is_image(name):
                data = images(name, data)
            out.append((info, data))

    if result.pages == 0:
        raise ValueError("한글 파일에서 본문을 찾을 수 없습니다. hwpx 형식이 맞는지 확인하세요.")
    images.notes()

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
