# SPDX-License-Identifier: AGPL-3.0-or-later
"""엑셀의 도형·글상자. openpyxl 은 그림과 차트만 다시 저장하므로, 원본의 도형을 글만 가려 결과 파일에 옮겨 붙인다.

옮길 수 없는 것(SmartArt, 묶음 속 차트, 양식 단추)은 세어서 알려 준다.
"""

from __future__ import annotations

import html
import posixpath
import re
import zipfile
from pathlib import Path
from typing import Callable
from xml.etree import ElementTree

from .images import is_image
from .masker import Finding, MaskOptions, MaskResult, _preview, detect
from .patterns import mask_text

_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
_DML = "http://schemas.openxmlformats.org/drawingml/2006/main"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_TYPE = "application/vnd.openxmlformats-officedocument.drawing+xml"
_ATTR = re.compile(r'([\w:.\-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
_TAG = re.compile(r"<(/?)[\w:.\-]+(?:[^>\"']|\"[^\"]*\"|'[^']*')*?(/?)>")
_HAS_SHAPE = re.compile(r"<(?:\w+:)?(?:sp|cxnSp|grpSp)[\s>]")
_SHAPE = re.compile(r"<(?:\w+:)?(?:sp|cxnSp)[\s>]")
_REF = re.compile(r'(\s\w+:(?:id|embed|link|dm|lo|qs|cs|pict)=")([^"]*)(")')
_FALLBACK = re.compile(r"(<(\w+:Fallback)\b[^>]*>.*?</\2>)", re.S)
_SPOKEN = re.compile(r'(\s(?:descr|title|name)=")([^"]*)(")')
_CNV = re.compile(r"<(?:\w+:)?cNvPr\b[^>]*>")
_NUMBER = re.compile(r'(<(?:\w+:)?(?:cNvPr|stCxn|endCxn)\b[^>]*?\sid=")(\d+)(")')
_LINKED = re.compile(r'<(?P<t>(?:\w+:)?sp)\b[^>]*?\stextlink="(?P<ref>[^"]+)"[^>]*>.*?</(?P=t)>', re.S)
_TEXT = re.compile(r"(<((?:\w+:)?t)(?:\s[^>]*)?>)([^<]*)(</\2>)")
_CLICK = re.compile(r"<((?:\w+:)?hlink(?:Click|Hover|MouseOver))\b[^>]*?(?:/>|>.*?</\1>)", re.S)
_SVG = re.compile(r"<((?:\w+:)?ext)\b[^>]*>\s*<\w+:svgBlip\b[^>]*?(?:/>|>.*?</\w+:svgBlip>)\s*</\1>", re.S)
_ODD = re.compile(r"<!\[CDATA\[|<[^<>]*\s[\w:]+\s*=\s*'")          # 엑셀이 쓰지 않는 적기. 글을 놓칠 수 있어 옮기지 않는다
_CELL = re.compile(r"^=?(?:(?:'((?:[^']|'')+)'|([^'!\[\]]+))!)?\$?([A-Z]{1,3})\$?(\d{1,7})$")
_LATER = re.compile(rb"<(?:legacyDrawing|legacyDrawingHF|drawingHF|picture|oleObjects|controls|webPublishItems|tableParts|extLst)[\s/>]")


def _attrs(tag: str) -> dict[str, str]:
    return {m[1]: html.unescape(m[2] if m[2] is not None else m[3]) for m in _ATTR.finditer(tag)}


def _rels(z: zipfile.ZipFile, part: str) -> dict[str, dict[str, str]]:
    name = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    try:
        xml = z.read(name).decode("utf-8", "replace")
    except KeyError:
        return {}
    return {a.get("Id", ""): a for a in map(_attrs, re.findall(r"<(?:\w+:)?Relationship\s[^>]*>", xml))}


def _part(base: str, target: str) -> str:
    return target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(base), target))


def _sheets(z: zipfile.ZipFile) -> dict[str, str]:
    """시트 이름 → 시트 파일."""
    try:
        book = z.read("xl/workbook.xml").decode("utf-8", "replace")
    except KeyError:
        return {}
    rels, out = _rels(z, "xl/workbook.xml"), {}
    for tag in re.findall(r"<(?:\w+:)?sheet\s[^>]*>", book):
        a = _attrs(tag)
        rel = rels.get(next((v for k, v in a.items() if k.endswith(":id")), ""), {})
        if rel.get("Type", "").endswith("/worksheet"):
            out[a.get("name", "")] = _part("xl/workbook.xml", rel["Target"])
    return out


def _drawing(z: zipfile.ZipFile, sheet: str) -> str | None:
    for rel in _rels(z, sheet).values():
        if rel.get("Type", "").endswith("/drawing"):
            return _part(sheet, rel["Target"])
    return None


def _spaces(xml: str) -> dict[str, str]:
    root = re.search(r"<(?![?!])[^>]*>", xml)
    return {k: v for k, v in _attrs(root.group()).items() if k.startswith("xmlns")} if root else {}


def _items(xml: str):
    """그리기 층에 바로 든 것들 (도형·그림·차트 하나씩)."""
    depth = start = 0
    for m in _TAG.finditer(xml):
        if m[1]:
            depth -= 1
            if depth == 1:
                yield xml[start:m.end()]
        else:
            if depth == 1:
                start = m.start()
            if not m[2]:
                depth += 1


def _masked(xml: str, opts: MaskOptions, result: MaskResult, no: int, where: str) -> str:
    """도형의 글과 대체 텍스트를 가린다. 옛 프로그램용으로 한 벌 더 든 글(Fallback)은 세지 않는다."""
    from .hwpx import _mask_xml

    out = []
    for i, piece in enumerate(_FALLBACK.split(xml)):
        if i % 3 == 2:                             # 묶음 이름
            continue
        note = result if i % 3 == 0 else MaskResult(source=result.source, output=None)

        def spoken(m: re.Match) -> str:
            value = html.unescape(m[2])
            found = detect(value, opts)
            note.findings.extend(Finding(no, f.kind, _preview(f.text), where) for f in found)
            return m[1] + html.escape(mask_text(value, found, opts.partial)) + m[3] if found else m[0]

        piece = _CNV.sub(lambda m: _SPOKEN.sub(spoken, m[0]), piece)
        out.append(_mask_xml(piece, opts, note, no, where))
    return "".join(out)


# 수식으로 상태를 보여 주는 도형에 흔한 말 가운데 이름처럼 생긴 것
_STATUS = set("""
지연 주의 경고 감소 하락 심각 시행 초과 임박 전월 당월 안정 종료 정지 고장 우수 양호 보통 미달 증가 상승 유지 도달 부족 성공 진행 완료 부산 경남 경북 전국
사용률 이용률 가동률 가동중 복구중 신청중 진행중 정비중 공사중 심사중 배송중 심의중
전송 이탈 고온 한파 서행 정체 우회 방전 가동 주행 연착 조기 강풍 강설 호우 경쟁률 연체 원활 공실 유입 이탈률 노출률 강세 월요일 화요일 수요일 목요일 금요일 토요일 일요일
서초 금천 성북 노원 마포 창원시 경계 구현 반송 기상 안개 정화 설날 추석 여름 가을 이번달 지난달
""".split())


def _follow_cell(xml: str, sheet: str, value: Callable[[str, str], object], opts: MaskOptions) -> str:
    """'=A1' 로 칸의 값을 보여 주는 도형: 칸을 가렸으면 도형에 저장된 글도 칸과 같게."""
    def fix(m: re.Match) -> str:
        ref = _CELL.match(html.unescape(m["ref"]).strip())
        shown = value((ref[1] or ref[2] or sheet).replace("''", "'"), ref[3] + ref[4]) if ref else None
        if not isinstance(shown, str) or shown.startswith("="):
            if isinstance(shown, (int, float)):
                return m[0]
            # 수식·범위·정의된 이름: 어느 칸에서 온 글인지 모르므로 이름·날짜·주소로 보이면 가린다
            shown = old = html.unescape("".join(t[3] for t in _TEXT.finditer(m[0])))
            for kind in ("birth", "address") if shown.strip() in _STATUS else ("name", "birth", "address"):
                shown = mask_text(shown, detect(shown, opts, None, kind), opts.partial)
            if shown == old:
                return m[0]
        rest = iter([html.escape(shown, quote=False)])
        return _TEXT.sub(lambda t: t[1] + next(rest, "") + t[4], m[0])

    return _LINKED.sub(fix, xml)


def copy_shapes(src: Path, dst: Path | None, opts: MaskOptions, result: MaskResult,
                value: Callable[[str, str], object] = lambda sheet, cell: None) -> None:
    """src 의 도형을 검사한다. dst 가 있으면 가려서 그 파일에 붙인다. value 는 가린 뒤의 칸 값."""
    try:
        _copy(src, dst, opts, result, value)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):      # 망가진 그리기 층. 결과 파일에는 아직 아무것도 붙지 않았다
        result.notes.append("도형을 읽지 못해 " + ("결과 파일에 넣지 않았습니다 (원본과 비교해 주세요)." if dst is not None else "검사하지 않았습니다. 마스킹하면 결과 파일에서 빠집니다."))


def _copy(src: Path, dst: Path | None, opts: MaskOptions, result: MaskResult,
          value: Callable[[str, str], object]) -> None:
    lost, plans = 0, []                            # plans: (시트 이름, 붙일 도형 글, {새 관계 번호: 관계})
    media: dict[str, bytes] = {}
    with zipfile.ZipFile(src) as z:
        names = set(z.namelist())
        for no, (sheet, part) in enumerate(_sheets(z).items(), start=1):
            drawing = _drawing(z, part)
            if drawing is None or drawing not in names:
                continue
            xml = z.read(drawing).decode("utf-8", "replace")
            if not _HAS_SHAPE.search(xml):
                continue
            spaces, rels = _spaces(xml), _rels(z, drawing)
            pieces, used = [], {}
            for piece in _items(xml):
                if not _HAS_SHAPE.search(piece):
                    continue
                count = len(_SHAPE.findall(_FALLBACK.sub("", piece))) or 1
                piece = _SVG.sub("", piece)            # 같은 그림의 PNG 가 함께 있다. SVG 속 글은 검사하지 못한다
                piece = _CLICK.sub(lambda m: m[0] if _clean_link(m[0], rels, opts) else "", piece)
                keep = {}
                for ref in {m[2] for m in _REF.finditer(piece) if m[2]}:
                    rel = rels.get(ref)
                    kind = (rel or {}).get("Type", "").rsplit("/", 1)[-1]
                    if rel and kind == "hyperlink":
                        keep[ref] = rel
                    elif rel and kind == "image" and rel.get("TargetMode") != "External" and _part(drawing, rel["Target"]) in names and is_image(_part(drawing, rel["Target"])):
                        path = _part(drawing, rel["Target"])
                        new = "xl/media/shape_" + posixpath.basename(path)
                        media[new] = z.read(path)
                        keep[ref] = {**rel, "Target": "/" + new}
                    else:
                        break
                else:
                    if "compatExt" not in piece and not _ODD.search(piece):
                        piece = _masked(_follow_cell(piece, sheet, value, opts), opts, result, no, f"{sheet} 도형")
                        if dst is not None:
                            piece = _REF.sub(lambda m: m[1] + (f"shp{m[2]}" if m[2] else "") + m[3], piece)
                            piece = _NUMBER.sub(lambda m: f"{m[1]}{int(m[2]) + 10000}{m[3]}", piece)
                            tag = re.match(r"<[\w:]+", piece).group()
                            here = _attrs(re.match(r"<[^>]*>", piece).group())
                            piece = tag + "".join(f' {k}="{html.escape(v)}"' for k, v in spaces.items() if k not in here) + piece[len(tag):]
                            pieces.append(piece)
                            used.update({f"shp{k}": v for k, v in keep.items()})
                        continue
                lost += count
            if pieces:
                plans.append((sheet, "".join(pieces), used))
    if lost:
        result.notes.append(f"도형 {lost}개는 " + ("결과 파일에 저장되지 않았습니다 (원본과 비교해 주세요)." if dst is not None
                                                else "검사하지 않았습니다. 마스킹하면 결과 파일에서 빠집니다."))
    if dst is not None and plans:
        _paste(dst, plans, media)


def _clean_link(tag: str, rels: dict, opts: MaskOptions) -> bool:
    """도형에 건 링크에 개인정보가 없는지. 있으면 링크를 뗀다."""
    values = [v for k, v in _attrs(tag).items() if k in ("tooltip", "action")]
    values += [rels[m[2]].get("Target", "") for m in _REF.finditer(tag) if m[2] in rels]
    return not any(detect(v, opts) for v in values if v)


def _paste(dst: Path, plans: list, media: dict[str, bytes]) -> None:
    with zipfile.ZipFile(dst) as z:
        parts = {i.filename: z.read(i) for i in z.infolist()}
        sheets = _sheets(z)
        drawings = {sheet: _drawing(z, sheets[sheet]) for sheet, _, _ in plans if sheet in sheets}
    types = parts["[Content_Types].xml"].decode("utf-8")
    extra = []
    for n, (sheet, xml, rels) in enumerate(plans, start=1):
        if sheet not in drawings:
            continue
        part, drawing = sheets[sheet], drawings[sheet]
        if drawing is None:                        # 그림도 차트도 없던 시트
            drawing = f"xl/drawings/shapes{n}.xml"
            parts[drawing] = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<xdr:wsDr xmlns:xdr="{_XDR}" xmlns:a="{_DML}"></xdr:wsDr>'.encode()
            extra.append(f'<Override PartName="/{drawing}" ContentType="{_TYPE}"/>')
            _add_rels(parts, part, {"shpDrawing": {"Type": f"{_REL}/drawing", "Target": f"/{drawing}"}})
            data = parts[part]
            body = max(data.rfind(b"</sheetData>"), data.rfind(b"<sheetData/>"), 0)
            later = _LATER.search(data, body)
            at = later.start() if later else data.rindex(b"</worksheet>")
            parts[part] = data[:at] + f'<drawing xmlns:r="{_REL}" r:id="shpDrawing"/>'.encode() + data[at:]
        text = parts[drawing].decode("utf-8")
        end = re.search(r"</[\w:]*wsDr>\s*$", text) or re.search(r"/>\s*$", text)
        close = end.group() if end.group().startswith("</") else f"></{re.search(r'<([\w:]*wsDr)', text)[1]}>"
        head = text[:end.start()] + ("" if end.group().startswith("</") else ">")
        parts[drawing] = (head + xml + close.lstrip(">")).encode("utf-8")
        try:
            ElementTree.fromstring(parts[drawing])
        except ElementTree.ParseError:
            raise ValueError("그리기 층이 망가졌습니다.") from None
        if rels:
            _add_rels(parts, drawing, rels)
    parts.update(media)
    known = {e.lower() for e in re.findall(r'<Default\b[^>]*?Extension="([^"]+)"', types)}
    for ext in sorted({posixpath.splitext(n)[1][1:].lower() for n in media} - known - {""}):
        kind = {"jpg": "jpeg", "emf": "x-emf", "wmf": "x-wmf", "svg": "svg+xml", "tif": "tiff"}.get(ext, ext)
        types = re.sub(r"(<Types\b[^>]*>)", lambda m, e=ext, k=kind: f'{m[1]}<Default Extension="{e}" ContentType="image/{k}"/>', types, count=1)
    parts["[Content_Types].xml"] = types.replace("</Types>", "".join(extra) + "</Types>").encode("utf-8")
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)


def _add_rels(parts: dict[str, bytes], part: str, rels: dict[str, dict[str, str]]) -> None:
    name = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    xml = parts.get(name, f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{_PKG}"></Relationships>'.encode()).decode("utf-8")
    new = "".join(f'<Relationship Id="{i}" Type="{html.escape(r["Type"])}" Target="{html.escape(r["Target"])}"'
                  + (' TargetMode="External"' if r.get("TargetMode") == "External" else "") + "/>" for i, r in rels.items())
    parts[name] = xml.replace("</Relationships>", new + "</Relationships>").encode("utf-8")
