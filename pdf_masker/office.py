# SPDX-License-Identifier: AGPL-3.0-or-later
"""워드(.docx)·파워포인트(.pptx) 마스킹.

두 형식 모두 XML 파일을 묶은 zip 이다. 한글(hwpx)과 같은 방식으로 XML 을 다시 만들지 않고
개인정보 글자만 제자리에서 '*' 로 바꾼다. 서식·배치·그림은 그대로 남는다.
검사 대상: 본문·표·머리글·바닥글·각주·미주·메모·변경 추적(지운 글)·필드 코드,
슬라이드·발표자 노트·마스터·레이아웃, 링크 주소, 문서 정보.
"""

from __future__ import annotations

import html
from dataclasses import replace
import re
import zipfile
from pathlib import Path

from .hwpx import _blank_png, _mask_xml
from .masker import Finding, MaskOptions, MaskResult, _preview, detect
from .patterns import mask_text

SUFFIXES = (".docx", ".docm", ".pptx", ".pptm")

_WORD_PARTS = [
    (re.compile(r"word/document\d*\.xml$"), "본문"),
    (re.compile(r"word/header\d*\.xml$"), "머리글"),
    (re.compile(r"word/footer\d*\.xml$"), "바닥글"),
    (re.compile(r"word/footnotes\.xml$"), "각주"),
    (re.compile(r"word/endnotes\.xml$"), "미주"),
    (re.compile(r"word/comments\w*\.xml$"), "메모"),
    (re.compile(r"word/glossary/document\.xml$"), "상용구"),
]
_SLIDE_PARTS = [
    (re.compile(r"ppt/slides/slide(\d+)\.xml$"), "슬라이드 {n}"),
    (re.compile(r"ppt/notesSlides/notesSlide(\d+)\.xml$"), "노트 {n}"),
    (re.compile(r"ppt/slideMasters/slideMaster\d+\.xml$"), "슬라이드 마스터"),
    (re.compile(r"ppt/slideLayouts/slideLayout\d+\.xml$"), "슬라이드 레이아웃"),
    (re.compile(r"ppt/notesMasters/notesMaster\d+\.xml$"), "노트 마스터"),
    (re.compile(r"ppt/handoutMasters/handoutMaster\d+\.xml$"), "유인물 마스터"),
    (re.compile(r"ppt/comments/[^/]+\.xml$"), "메모"),
]
# 본문 밖에 따로 저장된 글: 스마트아트, 차트(저장된 값 포함), 사용자 지정 문서 속성, 사용자 XML
_EXTRA_PARTS = [
    (re.compile(r"(?:word|ppt)/diagrams/[^/]+\.xml$"), "스마트아트"),
    (re.compile(r"(?:word|ppt)/charts/[^/]+\.xml$"), "차트"),
    (re.compile(r"docProps/custom\.xml$"), "문서 정보"),
    (re.compile(r"customXml/item\d+\.xml$"), "사용자 XML"),
]
# 글자 외의 속성에 든 내용: 그림·도형의 대체 텍스트(descr·title), 링크 설명(tooltip), 문서 변수
_ATTRS = re.compile(r'(\s(?:[\w.]+:)?(descr|title|tooltip|displayText|value|instr)=")([^"]*)(")')
_DOC_VAR = re.compile(r'(<w:(?:docVar|alias|tag)\b[^>]*?\sw:val=")([^"]*)(")')
# 변경 추적·메모 작성자 (w:author, w:initials, w15:userId, 파워포인트 메모 작성자 name·initials)
_AUTHORS = re.compile(
    r'(\s(?:[\w.]+:)?(?:author|initials|userId)=")([^"]*)(")'
    r'|(<(?:[\w.]+:)?(?:cmAuthor|author)\b[^>]*?\s(?:name|initials|userId)=")([^"]*)(")'
)
_RELS = re.compile(r"_rels/[^/]*\.rels$")
_TARGET = re.compile(r'(Target=")([^"]*)(")')
_PEOPLE = re.compile(r"(<(?:dc:creator|cp:lastModifiedBy|Manager)>)[^<]*(</)")
_MEDIA = re.compile(r"(word|ppt)/media/[^/]+$")
_EMBED = re.compile(r"(word|ppt)/embeddings/[^/]+$")
_THUMB = re.compile(r"docProps/thumbnail\.(jpe?g|png|emf|wmf)$", re.I)


def _blank_jpeg() -> bytes:
    import pymupdf as fitz

    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 1, 1), False)
    pix.set_rect(pix.irect, (255, 255, 255))
    return pix.tobytes("jpeg")


def _part(name: str) -> tuple[str, int] | None:
    for rx, label in _WORD_PARTS:
        if rx.search(name):
            return label, 1
    for rx, label in _SLIDE_PARTS:
        m = rx.search(name)
        if m:
            n = int(m.group(1)) if m.groups() else 0
            return label.format(n=n), n
    return None


def _extra_part(name: str) -> str | None:
    for rx, label in _EXTRA_PARTS:
        if rx.search(name):
            return label
    return None


def _mask_attrs(xml: str, opts: MaskOptions, result: MaskResult, number: int) -> str:
    """대체 텍스트·링크 설명·문서 변수·작성자 속성의 개인정보를 가린다.

    작성자(변경 추적·메모)는 '문서 정보 삭제' 옵션이 켜져 있으면 'Author' 로 바꾸고
    (워드의 '문서 검사'와 같은 방식), 꺼져 있으면 개인정보로 보이는 부분만 가린다.
    """

    def masked(value: str, where: str) -> str | None:
        matches = detect(value, opts)
        for found in matches:
            result.findings.append(Finding(number, found.kind, _preview(found.text), where))
        return mask_text(value, matches, opts.partial) if matches else None

    def attr(where: str, groups=(1, 2, 3)):
        def fix(m: re.Match) -> str:
            head, value, tail = (m.group(g) for g in groups)
            new = masked(html.unescape(value), where)
            return m.group(0) if new is None else head + html.escape(new, quote=True) + tail
        return fix

    xml = _ATTRS.sub(lambda m: attr("대체 텍스트·설명", (1, 3, 4))(m), xml)
    xml = _DOC_VAR.sub(attr("문서 변수"), xml)

    def author(m: re.Match) -> str:
        head, value, tail = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(4), m.group(5), m.group(6))
        if not value:
            return m.group(0)
        new = masked(html.unescape(value), "작성자")
        if opts.clear_metadata:
            key = re.search(r"(\w+)=\"$", head).group(1)
            return head + {"initials": "A", "userId": ""}.get(key, "Author") + tail
        return m.group(0) if new is None else head + html.escape(new, quote=True) + tail

    return _AUTHORS.sub(author, xml)


def _process(src: Path, dst: Path | None, opts: MaskOptions) -> MaskResult:
    is_ppt = src.suffix.lower().startswith(".ppt")
    result = MaskResult(source=src, output=dst, unit="장" if is_ppt else "개 부분")
    try:
        zin = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise ValueError(
            "파일을 열 수 없습니다. 암호가 걸려 있거나 손상되었거나, 옛 형식(.doc/.ppt)입니다. "
            "암호를 풀거나 .docx/.pptx 로 다시 저장한 뒤 시도하세요."
        ) from None

    out: list[tuple[zipfile.ZipInfo, bytes]] = []
    from .images import ImageMasker, is_image

    images = ImageMasker(opts, result, apply=dst is not None)
    embeds, people = 0, set()
    with zin:
        names = zin.namelist()
        if not any(n.startswith(("word/", "ppt/")) for n in names):
            raise ValueError("워드·파워포인트 파일에서 본문을 찾을 수 없습니다.")
        result.pages = (sum(1 for n in names if re.search(r"ppt/slides/slide\d+\.xml$", n)) if is_ppt
                        else sum(1 for n in names if _part(n)))
        for info in zin.infolist():
            data = zin.read(info)
            name = info.filename
            part = _part(name)
            extra = _extra_part(name)
            if part is not None or extra is not None:
                where, number = part if part is not None else (extra, 1)
                tags = ("t", "delText", "instrText", "text")
                xml = data.decode("utf-8")
                xml = _mask_xml(xml, opts, result, number or 1, where, tags, people)
                data = _mask_attrs(xml, opts, result, number or 1).encode("utf-8")
            elif name.endswith(".xml") and name.startswith(("word/", "ppt/")):
                # 설정(문서 변수)·메모 작성자 목록 등: 속성만 검사한다
                xml = data.decode("utf-8")
                new = _mask_attrs(xml, opts, result, 1)
                if new != xml:
                    data = new.encode("utf-8")
            elif _RELS.search(name):
                # 링크 주소 (mailto: 등)
                def fix(m: re.Match) -> str:
                    value = html.unescape(m.group(2))
                    matches = detect(value, opts)
                    for found in matches:
                        result.findings.append(Finding(1, found.kind, _preview(found.text), "링크 주소"))
                    if not matches:
                        return m.group(0)
                    return m.group(1) + html.escape(mask_text(value, matches, opts.partial), quote=True) + m.group(3)

                data = _TARGET.sub(fix, data.decode("utf-8")).encode("utf-8")
            elif name in ("docProps/core.xml", "docProps/app.xml"):
                xml = data.decode("utf-8")
                if opts.clear_metadata:
                    xml = _PEOPLE.sub(r"\1\2", xml)
                data = _mask_xml(xml, opts, result, 1, "문서 정보").encode("utf-8")
            elif _THUMB.search(name):
                ext = name.rsplit(".", 1)[-1].lower()
                if ext == "png":
                    data = _blank_png()
                elif ext in ("jpg", "jpeg"):
                    data = _blank_jpeg()
            elif is_image(name):
                slide = re.search(r"slide(\d+)", name)
                data = images(name, data, int(slide.group(1)) if slide else 1)
            elif _EMBED.search(name):
                embeds += 1
            out.append((info, data))

    for i, (info, data) in enumerate(out):          # 차트의 가로축에 따로 저장된 이름. 본문이나 표에서 찾은 것과 같으면 가린다
        if people and "/charts/chart" in info.filename and info.filename.endswith(".xml"):
            out[i] = info, re.sub(r"(<(?:\w+:)?v>)([^<]+)(?=</(?:\w+:)?v>)", lambda m: m[1] + (
                "*" * len(m[2]) if html.unescape(m[2]).strip() in people else m[2]), data.decode("utf-8")).encode("utf-8")
    images.notes()
    if embeds:
        result.notes.append(f"문서에 붙여 넣은 개체(엑셀 표 등) {embeds}개는 검사하지 않았습니다.")

    if dst is not None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(dst, "w") as zout:
            for info, data in out:
                zout.writestr(info, data)
    return result


def scan_office(path: str | Path, opts: MaskOptions | None = None) -> MaskResult:
    """파일을 바꾸지 않고 탐지만 한다."""
    return _process(Path(path), None, opts or MaskOptions())


def mask_office(src: str | Path, dst: str | Path, opts: MaskOptions | None = None) -> MaskResult:
    """src 의 개인정보를 가려 dst 로 저장한다. 원본은 바꾸지 않는다."""
    opts = opts or MaskOptions()
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        raise ValueError("원본 파일을 덮어쓸 수 없습니다. 다른 저장 위치를 지정하세요.")
    result = _process(src, dst, opts)
    # 그림은 처리하면서 이미 다시 확인했으므로 글만 재검사한다
    result.remaining += len(scan_office(dst, replace(opts, ocr=False)).findings)
    return result
