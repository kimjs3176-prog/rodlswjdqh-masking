# SPDX-License-Identifier: AGPL-3.0-or-later
"""엑셀(.xlsx, .xlsm) 마스킹.

셀 안의 개인정보 글자를 '*' 로 바꿔 새 파일로 저장한다.
검사 대상: 모든 시트(숨김 포함)의 셀 값, 메모, 머리글·바닥글, 하이퍼링크.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import replace
from pathlib import Path

from .masker import Finding, MaskOptions, MaskResult, _preview, detect
from .patterns import mask_text

SUFFIXES = (".xlsx", ".xlsm")


def _load(path: Path):
    import openpyxl

    try:
        return openpyxl.load_workbook(path, keep_vba=path.suffix.lower() == ".xlsm")
    except zipfile.BadZipFile:
        raise ValueError(
            "엑셀 파일을 열 수 없습니다. 암호가 걸려 있거나 손상된 파일입니다. "
            "암호를 해제한 뒤 다시 시도하세요."
        ) from None


def _find(text: str, opts: MaskOptions, prev: str | None = None):
    return detect(text, opts, prev)


def _formatted(digits: str, number_format: str | None) -> str | None:
    """'000000-0000000' 같은 셀 표시 형식대로 숫자를 글자로 (앞의 0 도 되살린다)."""
    fmt = re.sub(r'[\\"]', "", number_format or "")
    if not fmt or not re.fullmatch(r"[0\-\s]+", fmt) or "0" not in fmt:
        return None
    zeros = fmt.count("0")
    if len(digits) > zeros:
        return None
    it = iter(digits.zfill(zeros))
    return "".join(next(it) if ch == "0" else ch for ch in fmt)


def _number_text(value, number_format: str | None = None) -> list[str]:
    """숫자로 저장된 셀을 글자로. 맨 앞 0 이 사라지므로 0 을 붙인 것도 본다.

    전화번호(9~10자리)와 2000년대생 주민등록번호(050101-3234567 → 501013234567, 12자리).
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return []
    if isinstance(value, float) and not value.is_integer():
        return []
    digits = str(abs(int(value)))
    if len(digits) < 9:
        return []
    out = [t for t in [_formatted(digits, number_format)] if t and t != digits]
    out.append(digits)
    if len(digits) in (9, 10) or (len(digits) == 12 and digits[5] in "3478"):
        out.append("0" + digits)
    return out


def _left_text(cell) -> str | None:
    """같은 줄 왼쪽에 있는 가장 가까운 글 (표의 '성명' 칸 다음 칸 이름 찾기용)."""
    cells = getattr(cell.parent, "_cells", {})
    for col in range(cell.column - 1, max(cell.column - 4, 0), -1):
        left = cells.get((cell.row, col))
        if left is not None and isinstance(left.value, str) and left.value.strip():
            return left.value
    return None


class _Walker:
    """통합 문서를 돌며 개인정보를 찾고, apply 가 참이면 가린다."""

    def __init__(self, wb, opts: MaskOptions, result: MaskResult, apply: bool):
        self.wb, self.opts, self.result, self.apply = wb, opts, result, apply

    def text(self, value: str, sheet_no: int, where: str, prev: str | None = None) -> str:
        """글자에서 개인정보를 찾아 기록하고, 가린 글자를 돌려준다."""
        matches = _find(value, self.opts, prev)
        for m in matches:
            self.result.findings.append(Finding(sheet_no, m.kind, _preview(m.text), where))
        return mask_text(value, matches, self.opts.partial) if matches else value

    def run(self) -> None:
        self.names(self.wb.defined_names, 0, "이름 정의")
        for no, ws in enumerate(self.wb.worksheets, start=1):
            self.names(getattr(ws, "defined_names", {}), no, f"{ws.title} 이름 정의")
            for dv in list(getattr(ws.data_validations, "dataValidation", [])):
                for attr in ("formula1", "formula2", "prompt", "error"):
                    value = getattr(dv, attr, None)
                    if isinstance(value, str) and value:
                        new = self.text(value, no, f"{ws.title} 드롭다운·입력 규칙")
                        if self.apply and new != value:
                            setattr(dv, attr, new)
            pivots = getattr(ws, "_pivots", [])
            if pivots:
                if self.apply:
                    ws._pivots = []
                self.result.notes.append(
                    f"'{ws.title}' 시트의 피벗 테이블 {len(pivots)}개를 "
                    + ("지웠습니다 (원본 값이 따로 저장돼 있어서)." if self.apply else "마스킹하면 지웁니다 (원본 값이 따로 저장돼 있어서).")
                )
        for no, ws in enumerate(self.wb.worksheets, start=1):
            name = ws.title
            if _find(name, self.opts):
                self.result.notes.append(
                    f"시트 이름 '{_preview(name)}' 에 개인정보로 보이는 글자가 있습니다. 이름은 직접 바꿔 주세요."
                )

            for row in ws.iter_rows():
                for cell in row:
                    self.cell(cell, no, f"{name}!{cell.coordinate}")

            self.tables(ws, no)

            for part_name in ("oddHeader", "oddFooter", "evenHeader", "evenFooter", "firstHeader", "firstFooter"):
                part = getattr(ws, part_name, None)
                for side in ("left", "center", "right"):
                    section = getattr(part, side, None)
                    if section is not None and section.text:
                        new = self.text(section.text, no, f"{name}!머리글·바닥글")
                        if self.apply:
                            section.text = new

        # 사용자 지정 문서 속성 (파일 → 정보 → 속성 → 사용자 지정)
        for prop in list(getattr(getattr(self.wb, "custom_doc_props", None), "props", []) or []):
            value = getattr(prop, "value", None)
            if isinstance(value, str) and value:
                new = self.text(value, 0, f"문서 속성 '{_preview(prop.name or '')}'")
                if self.apply and new != value:
                    prop.value = new

    def tables(self, ws, no: int) -> None:
        """표(Ctrl+T)의 열 이름. 머리글 칸과 같아야 파일이 깨지지 않으므로 가린 머리글 칸 값으로 맞춘다."""
        from openpyxl.utils.cell import range_boundaries

        for table in list(ws.tables.values()):
            try:
                min_col, min_row, _, _ = range_boundaries(table.ref)
            except (TypeError, ValueError):
                continue
            header = table.headerRowCount is None or table.headerRowCount != 0
            used: set[str] = set()
            for i, column in enumerate(table.tableColumns):
                name = column.name or ""
                cell = ws.cell(row=min_row, column=min_col + i) if header else None
                if cell is not None and cell.value is not None:
                    # 머리글 칸은 이미 검사했다 (가린 값으로 맞추기만 한다)
                    new = str(cell.value)
                else:
                    new = self.text(name, no, f"{ws.title} 표 '{table.displayName}' 열 이름")
                if not self.apply or new == name:
                    used.add(new)
                    continue
                base, n = new, 2
                while new in used:   # 열 이름은 겹치면 안 된다
                    new, n = f"{base}{n}", n + 1
                used.add(new)
                column.name = new
                if cell is not None and cell.value is not None and str(cell.value) != new:
                    cell.value = new

    def names(self, names, no: int, where: str) -> None:
        for defined in list(getattr(names, "values", lambda: [])()):
            value = getattr(defined, "attr_text", None) or getattr(defined, "value", None)
            if isinstance(value, str) and value:
                new = self.text(value, no, f"{where} '{defined.name}'")
                if self.apply and new != value:
                    defined.attr_text = new

    def cell(self, cell, no: int, where: str) -> None:
        value = cell.value
        if isinstance(value, str):
            new = self.text(value, no, where, _left_text(cell))
            if self.apply and new != value:
                cell.value = new
        else:
            for digits in _number_text(value, cell.number_format):
                matches = _find(digits, self.opts)
                if matches:
                    new = self.text(digits, no, where)
                    if self.apply:
                        cell.value = new
                        cell.number_format = "@"
                    break

        if cell.comment is not None and cell.comment.text:
            new = self.text(cell.comment.text, no, f"{where} 메모")
            if self.apply:
                cell.comment.text = new
        if cell.comment is not None and cell.comment.author:
            # 메모 작성자: 문서 속성 삭제 옵션이면 지우고, 아니면 개인정보만 가린다
            author = cell.comment.author
            new = self.text(author, no, f"{where} 메모 작성자")
            if self.apply:
                cell.comment.author = "" if self.opts.clear_metadata else new

        link = cell.hyperlink
        if link is not None:
            for attr in ("target", "tooltip", "location"):
                target = getattr(link, attr, None)
                if target and _find(target, self.opts):
                    self.text(target, no, f"{where} 링크")
                    if self.apply:
                        cell.hyperlink = None
                    break


_CHART = re.compile(r"xl/charts/chart\d+\.xml$")
_EXTERNAL = re.compile(r"xl/externalLinks/externalLink\d+\.xml$")
_EXTERNAL_RELS = re.compile(r"xl/externalLinks/_rels/[^/]+\.rels$")
_NODE = re.compile(r"(<(?:\w+:)?(t|v)(?:\s[^>]*)?>)([^<]+)(</(?:\w+:)?\2>)")
_TARGET = re.compile(r'(Target=")([^"]*)(")')
_SHAPE = re.compile(r"<(?:\w+:)?sp[\s>]")


def _mask_part(name: str, xml: str, opts: MaskOptions, result: MaskResult) -> str:
    """openpyxl 이 손대지 않는 부분: 차트 제목·축 이름·저장된 값, 외부 연결의 저장된 값·경로."""
    import html

    where = "차트" if _CHART.search(name) else "외부 연결"

    def fix(value: str) -> str | None:
        matches = _find(value, opts)
        for m in matches:
            result.findings.append(Finding(0, m.kind, _preview(m.text), where))
        return mask_text(value, matches, opts.partial) if matches else None

    def node(m: re.Match) -> str:
        new = fix(html.unescape(m.group(3)))
        return m.group(0) if new is None else m.group(1) + html.escape(new, quote=False) + m.group(4)

    def target(m: re.Match) -> str:
        new = fix(html.unescape(m.group(2)))
        return m.group(0) if new is None else m.group(1) + html.escape(new, quote=True) + m.group(3)

    if _EXTERNAL_RELS.search(name):
        return _TARGET.sub(target, xml)
    return _NODE.sub(node, xml)


def _is_extra_part(name: str) -> bool:
    return bool(_CHART.search(name) or _EXTERNAL.search(name) or _EXTERNAL_RELS.search(name))


def _extra_parts(src: Path, dst: Path | None, opts: MaskOptions, result: MaskResult) -> None:
    """차트·외부 연결처럼 셀 밖에 따로 저장된 글을 검사한다. dst 가 있으면 그 파일에서 가린다."""
    with zipfile.ZipFile(src) as z:
        shapes = sum(len(_SHAPE.findall(z.read(n).decode("utf-8", "replace")))
                     for n in z.namelist() if re.search(r"xl/drawings/drawing\d+\.xml$", n))
        if dst is None:
            for name in z.namelist():
                if _is_extra_part(name):
                    _mask_part(name, z.read(name).decode("utf-8", "replace"), opts, result)
    if shapes:
        result.notes.append(
            f"도형·글상자 {shapes}개는 " + ("결과 파일에 저장되지 않았습니다 (원본과 비교해 주세요)." if dst is not None
                                       else "검사하지 않았습니다. 마스킹하면 결과 파일에서 빠집니다.")
        )
    if dst is None:
        return
    with zipfile.ZipFile(dst) as z:
        items = [(info, z.read(info)) for info in z.infolist()]
    changed, out = False, []
    for info, data in items:
        if _is_extra_part(info.filename):
            new = _mask_part(info.filename, data.decode("utf-8"), opts, result).encode("utf-8")
            changed |= new != data
            data = new
        out.append((info, data))
    if changed:
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
            for info, data in out:
                z.writestr(info, data)


def _images(src: Path, dst: Path | None, opts: MaskOptions, result: MaskResult) -> None:
    """시트에 붙인 그림(xl/media)의 글자를 인식해 검사한다. dst 가 있으면 그 파일의 그림을 가린다."""
    from .images import ImageMasker, is_image

    with zipfile.ZipFile(src) as z:
        source_images = [n for n in z.namelist() if is_image(n)]
    masker = ImageMasker(opts, result, apply=dst is not None)
    if dst is None:
        with zipfile.ZipFile(src) as z:
            for name in source_images:
                masker(name, z.read(name))
        masker.notes()
        return
    with zipfile.ZipFile(dst) as z:
        items = [(info, z.read(info)) for info in z.infolist()]
    kept = [info.filename for info, _ in items if is_image(info.filename)]
    if source_images and not kept:
        result.notes.append(f"그림 {len(source_images)}개가 결과 파일에 저장되지 않았습니다. 원본과 비교해 주세요.")
    changed = False
    out = []
    for info, data in items:
        if is_image(info.filename):
            new = masker(info.filename, data)
            changed |= new is not data
            data = new
        out.append((info, data))
    masker.notes()
    if changed:
        with zipfile.ZipFile(dst, "w") as z:
            for info, data in out:
                z.writestr(info, data)


def scan_xlsx(path: str | Path, opts: MaskOptions | None = None) -> MaskResult:
    """파일을 바꾸지 않고 탐지만 한다."""
    opts = opts or MaskOptions()
    path = Path(path)
    result = MaskResult(source=path, output=None, unit="개 시트")
    wb = _load(path)
    result.pages = len(wb.worksheets)
    _Walker(wb, opts, result, apply=False).run()
    wb.close()
    _extra_parts(path, None, opts, result)
    _images(path, None, opts, result)
    return result


def mask_xlsx(src: str | Path, dst: str | Path, opts: MaskOptions | None = None) -> MaskResult:
    """src 의 개인정보를 가려 dst 로 저장한다. 원본은 바꾸지 않는다."""
    opts = opts or MaskOptions()
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        raise ValueError("원본 파일을 덮어쓸 수 없습니다. 다른 저장 위치를 지정하세요.")

    result = MaskResult(source=src, output=dst, unit="개 시트")
    wb = _load(src)
    result.pages = len(wb.worksheets)
    _Walker(wb, opts, result, apply=True).run()

    if opts.clear_metadata:
        from openpyxl.packaging.core import DocumentProperties

        wb.properties = DocumentProperties(creator="", lastModifiedBy="")

    dst.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dst)
    wb.close()
    _extra_parts(src, dst, opts, result)
    _images(src, dst, opts, result)

    # 저장된 결과를 다시 열어 남은 개인정보가 없는지 확인
    # 그림은 처리하면서 이미 다시 확인했으므로 글만 재검사한다
    result.remaining += len(scan_xlsx(dst, replace(opts, ocr=False)).findings)
    return result
