# SPDX-License-Identifier: AGPL-3.0-or-later
"""엑셀(.xlsx, .xlsm) 마스킹.

셀 안의 개인정보 글자를 '*' 로 바꿔 새 파일로 저장한다.
검사 대상: 모든 시트(숨김 포함)의 셀 값, 메모, 머리글·바닥글, 하이퍼링크.
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile
from dataclasses import replace
from pathlib import Path

from .masker import Finding, MaskOptions, MaskResult, _preview, detect, note_unsure
from .patterns import _BIRTH_LABEL_ONLY, HY, column_kind, column_pieces, goes_on, is_filled, mask_text, starts_table
from .shapes import copy_shapes

SUFFIXES = (".xlsx", ".xlsm")


def _load(path: Path, rich: bool = False):
    import openpyxl

    try:
        return openpyxl.load_workbook(path, keep_vba=path.suffix.lower() == ".xlsm", rich_text=rich)
    except zipfile.BadZipFile:
        raise ValueError(
            "엑셀 파일을 열 수 없습니다. 암호가 걸려 있거나 손상된 파일입니다. "
            "암호를 해제한 뒤 다시 시도하세요."
        ) from None


def _take_styled(wb) -> list:
    """일부 글자만 굵게·빨갛게 한 칸을 보통 글로 바꿔 두고, 나중에 되돌릴 [(칸, 원래 글, 서식 조각들)]을 돌려준다."""
    from openpyxl.cell.rich_text import CellRichText

    out = []
    for ws in wb.worksheets:
        for cell in ws._cells.values():
            if isinstance(cell._value, CellRichText):
                text = str(cell._value)
                out.append((cell, text, cell._value))
                cell._value = text                 # value 로 넣으면 '=' 로 시작하는 글이 수식이 된다
    return out


def _give_styled(styled: list) -> None:
    """가린 글을 원래 서식 조각에 나눠 담는다. 가려도 글자 수는 같다."""
    from openpyxl.cell.rich_text import CellRichText, TextBlock

    for cell, text, pieces in styled:
        now = cell._value
        if not isinstance(now, str) or cell.data_type != "s" or len(now) != len(text):
            continue
        out, at = CellRichText(), 0
        for p in pieces:
            size = len(str(p))
            part, at = now[at:at + size], at + size
            if part:
                out.append(TextBlock(p.font, part) if isinstance(p, TextBlock) else part)
        if out:
            cell._value = out


def _load_values(path: Path):
    """수식이 있으면 저장된 계산 결과를 읽을 수 있게 한 번 더 연다."""
    import openpyxl

    with zipfile.ZipFile(path) as z:
        if not any(re.search(rb"<(?:\w+:)?f[\s>]", z.read(n)) for n in z.namelist() if re.match(r"xl/worksheets/[^/]+\.xml$", n)):
            return None
    return openpyxl.load_workbook(path, data_only=True)


def _find(text: str, opts: MaskOptions, prev: str | None = None, column: str | None = None):
    return detect(text, opts, prev, column)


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


_AMOUNT_FORMAT = re.compile(r",[#0]|0\.0|[₩$€£¥%]|원")          # 천 단위 쉼표, 소수, 통화
_AMOUNT = re.compile(r"[가-힣\s]{0,8}(?:금액|합계|총액|총계|소계|예산액?|단가|매출액?|비용|잔액|수입액?|지출액?|집행액?|가액)\s*(?:\([^)]*\))?")
_PHONE = re.compile(r"전화|연락|휴대|핸드폰|직통|팩스|(?<![A-Za-z])(?:tel|phone|fax|mobile|h\.?p)(?![A-Za-z])", re.I)
# 여러 칸을 이어 볼 때는 이름표 전체가 그 번호를 가리켜야 한다 ('전화 상담 건수' 같은 머리글이 아니라)
_PHONE_FULL = re.compile(r"[가-힣\s]{0,5}(?:전화|연락처|휴대폰|휴대전화|핸드폰|직통|팩스|tel|phone|fax|mobile|h\.?p)\s?(?:번호)?\s*[.:：]?(?:\([^)]*\))?", re.I)
_RRN_FULL = re.compile(r".{0,6}(?:주민\s?(?:등록)?\s?번호|외국인\s?등록\s?번호).{0,10}")
_LONG_FULL = re.compile(r".{0,8}(?:계좌|카드|면허)\s?번호.{0,10}")
_BLANK_WORD = re.compile(r"\s*(?:없음|해당\s?없음|미상|미기재|비공개|미제출|N/?A|[^\w\s]+)\s*", re.I)


_HEADS = set("연락처 전화 전화번호 휴대폰 휴대전화 이메일 소속 직위 직급 부서 부서명 금액 수량 단가 품명 품목 규격 항목 내용 구분 장소 사유 기간 일자 날짜 번호 연번 순번 비고 성별 나이".split())


def _known_label(text: str) -> bool:
    """다른 표의 머리글로 보이는 글 (연락처, 금액, 비고 등)."""
    return re.sub(r"\s", "", text) in _HEADS


def _valid_rrn_sum(digits: str) -> bool:
    """주민등록번호 끝자리 검증."""
    total = sum(int(c) * w for c, w in zip(digits, (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)))
    return len(digits) == 13 and (11 - total % 11) % 10 == int(digits[12])


def _number_text(value, number_format: str | None = None, label: str = "") -> list[str]:
    """숫자로 저장된 셀을 글자로. 맨 앞 0 이 사라지므로 0 을 붙인 것도 본다.

    label: 왼쪽 칸이나 열 머리글. 금액을 전화번호로 보지 않도록, 금액 서식이면 전화 이름표가 있을 때만 0 을 붙인다.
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
    names = [t.strip() for t in label.split("\n") if t.strip()]
    amount = any(_AMOUNT.fullmatch(t) for t in names) or digits.endswith("00000")
    if _AMOUNT_FORMAT.search(re.sub(r'"[^"]*"', "", number_format or "")):
        amount = True
    if any(_PHONE_FULL.fullmatch(t) for t in names):
        amount = False
    elif amount and not _AMOUNT_FORMAT.search(number_format or "") and digits.endswith("00000"):
        amount = not any(_PHONE.search(t) for t in names)
    if (len(digits) in (9, 10) and not amount) or (len(digits) == 12 and digits[5] in "3478"):
        out.append("0" + digits)
    return out


def _beside(cell) -> str | None:
    """바로 왼쪽 칸이 글이면 그 글. 사이에 숫자나 날짜가 있으면 그 칸의 이름표로 보지 않는다."""
    cells = getattr(cell.parent, "_cells", {})
    for col in range(cell.column - 1, max(cell.column - 4, 0), -1):
        left = cells.get((cell.row, col))
        if left is not None and left.value is not None:
            return left.value if isinstance(left.value, str) else None
    return None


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

    def __init__(self, wb, opts: MaskOptions, result: MaskResult, apply: bool, values=None):
        self.wb, self.opts, self.result, self.apply = wb, opts, result, apply
        self.heads: dict[int, tuple[str, int]] = {}       # 열 번호 → 위쪽에 있는 '생년월일'·'연락처' 같은 머리글
        self.changed: dict[str, str] = {}     # 가린 칸의 원래 글 → 가린 글. 차트에 저장된 사본을 고칠 때 쓴다
        self.values = values                  # 수식의 저장된 결과를 읽기 위한 같은 문서
        self.formulas = 0

    def text(self, value: str, sheet_no: int, where: str, prev: str | None = None, column: str | None = None) -> str:
        """글자에서 개인정보를 찾아 기록하고, 가린 글자를 돌려준다."""
        matches = _find(value, self.opts, prev, column)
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
            for area in list(ws.conditional_formatting):
                for rule in area.rules:
                    formula = [self.text(f, no, f"{ws.title} 조건부 서식") if isinstance(f, str) else f for f in rule.formula]
                    if self.apply:
                        rule.formula = formula
                    if isinstance(rule.text, str):
                        new = self.text(rule.text, no, f"{ws.title} 조건부 서식")
                        if self.apply and new != rule.text:
                            rule.text = new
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

            self.heads = {}
            self.wide = {r.start_cell.coordinate: r.max_col - r.min_col + 1 for r in ws.merged_cells.ranges if r.max_col > r.min_col}      # 옆으로 합친 칸의 폭
            self.doubt: set[int] = set()           # 양식의 이름표일지도 모르는 열. 바로 아래 칸을 보고 정한다
            self.latest = None                     # 이 줄에서 바로 앞에 본 머리글 (열, 종류)
            self.columns: dict[int, str] = {}      # 열 번호 → 성명·생년월일·주소
            self.shown = self.values[name] if self.values is not None and name in self.values.sheetnames else None
            blank = 0
            for row in ws.iter_rows():
                self.latest = None
                if all(c.value is None for c in row):
                    self.heads.clear()               # 빈 줄이 나오면 표가 끝난 것이다
                    blank += 1
                else:
                    if blank > 1:                    # 여러 줄을 비웠으면 이름이 다시 이어지는 열만 남긴다
                        for col, kind in list(self.columns.items()):
                            near = [ws._cells.get((row[0].row + k, col)) for k in (0, 1, 2)]
                            if not goes_on(kind, [x.value for x in near if x is not None and isinstance(x.value, str)]):
                                del self.columns[col]
                    if blank and self.columns and starts_table(
                            [str(c.value) for c in row if c.value is not None],
                            [(self.columns[c.column], c.value) for c in row if c.column in self.columns and isinstance(c.value, str)],
                            [x.value for c in row if c.column in self.columns for k in (1, 2)
                             if (x := ws._cells.get((c.row + k, c.column))) is not None and isinstance(x.value, str)]):
                        self.columns.clear()         # 이름 목록은 사이에 한 줄을 비우는 일이 있다. 새 표의 머리글이 나올 때만 끝낸다
                    blank = 0
                self.pieces(row, no, name)
                for cell in row:
                    self.cell(cell, no, f"{name}!{cell.coordinate}")
            self.filters(ws, no)

            self.tables(ws, no)

            for part_name in ("oddHeader", "oddFooter", "evenHeader", "evenFooter", "firstHeader", "firstFooter"):
                part = getattr(ws, part_name, None)
                for side in ("left", "center", "right"):
                    section = getattr(part, side, None)
                    if section is not None and section.text:
                        new = self.text(section.text, no, f"{name}!머리글·바닥글")
                        if self.apply:
                            section.text = new

        if self.formulas:
            self.result.notes.append(f"수식 {self.formulas}개는 계산 결과에 개인정보가 있어 "
                                     + ("가린 글자로 바꿨습니다. 가린 칸을 쓰던 다른 수식은 오류로 보일 수 있습니다." if self.apply else "마스킹하면 가린 글자로 바꿉니다."))
        if not self.opts.clear_metadata:
            props = self.wb.properties
            for key in ("title", "subject", "description", "keywords", "category", "creator", "lastModifiedBy"):
                value = getattr(props, key, None)
                if isinstance(value, str) and value:
                    new = self.text(value, 0, "문서 정보")
                    if self.apply and new != value:
                        setattr(props, key, new)

        # 사용자 지정 문서 속성 (파일 → 정보 → 속성 → 사용자 지정)
        for prop in list(getattr(getattr(self.wb, "custom_doc_props", None), "props", []) or []):
            value = getattr(prop, "value", None)
            if isinstance(value, str) and value:
                new = self.text(value, 0, f"문서 속성 '{_preview(prop.name or '')}'")
                if self.apply and new != value:
                    prop.value = new

    def label(self, cell) -> str:
        """이 칸이 무엇인지 알려 주는 글: 왼쪽 칸과 열 머리글."""
        return f"{_beside(cell) or ''}\n{self.heads.get(cell.column, ('', 0))[0]}"

    def birth(self, cell) -> bool:
        return any(_BIRTH_LABEL_ONLY.match(t) for t in self.label(cell).split("\n") if t)

    def pieces(self, row, no: int, sheet: str) -> None:
        """여러 칸에 나눠 적은 번호: 900101 | 1234567, 010 | 1234 | 5678, 한 칸에 한 자씩 적은 것."""
        run: list = []
        last = None
        for cell in [*row, None]:
            value = cell.value if cell is not None else None
            if cell is not None and value is None:
                continue
            digits = None
            if isinstance(value, bool):
                pass
            elif isinstance(value, int) and value >= 0 and not re.search(r"[#.]", cell.number_format or ""):
                digits = str(value)
            elif isinstance(value, str) and re.fullmatch(r"\d{1,8}", value.strip()):
                digits = value.strip()
            near = last is None or (cell is not None and cell.column - last <= 3)
            if digits is not None and near:
                run.append((cell, digits))
                last = cell.column
                continue
            if cell is not None and near and run and isinstance(value, str) and re.fullmatch(rf"\s*{HY}\s*", value):
                last = cell.column
                continue
            self.join(run, no, sheet)
            run, last = ([(cell, digits)], cell.column) if digits is not None else ([], None)

    def join(self, run: list, no: int, sheet: str) -> None:
        if len(run) < 2:
            return
        first = run[0][0]
        label = _beside(first) or ""
        head, line = self.heads.get(first.column, ("", 0))
        if head and first.parent.cell(line, run[1][0].column).value is None:
            label += "\n" + head                    # 옆 칸에 다른 머리글이 있으면 나눠 적은 것이 아니다
        self.joined(run, [t.strip() for t in label.split("\n") if t.strip()], no, sheet)

    def joined(self, run: list, names: list[str], no: int, sheet: str) -> None:
        def named(rx) -> bool:
            return any(rx.fullmatch(t) for t in names)

        texts = [d for _, d in run]
        written = [isinstance(c.value, str) for c, _ in run]
        phone, rrn = named(_PHONE_FULL), named(_RRN_FULL)
        tries: list[tuple[int, list[str], str]] = []         # (칸 수, 칸마다의 글, 사이에 넣을 글자)
        if all(len(t) == 1 for t in texts):
            whole = "".join(texts)
            if (len(run) == 13 and (rrn or _valid_rrn_sum(whole))) or (len(run) in (10, 11) and phone):
                tries.append((len(run), texts, ""))
        elif len(texts[1]) == 7 and 4 <= len(texts[0]) <= 6 and len(run) == 2:
            if rrn or (written[0] and written[1] and _valid_rrn_sum(texts[0] + texts[1])):
                tries.append((2, [texts[0].zfill(6), texts[1]], "-"))
        elif len(run) == 3:
            code = texts[0] if texts[0].startswith("0") else "0" + texts[0]
            if phone or (written[0] and re.fullmatch(r"01[016789]", texts[0]) and len(texts[1]) in (3, 4) and len(texts[2]) == 4):
                tries.append((3, [code, texts[1], texts[2].zfill(4)], "-"))
        if named(_LONG_FULL) and len(run) in (3, 4):
            tries.append((len(run), [t.zfill(4) if any("카드" in n for n in names) else t for t in texts], "-"))
        for size, parts, sep in tries:
            text = sep.join(parts)
            found = [m for m in _find(text, self.opts) if m.start == 0 and m.end == len(text)]
            if not found:
                continue
            m = found[0]
            self.result.findings.append(Finding(no, m.kind, _preview(text), f"{sheet}!{run[0][0].coordinate}"))
            if self.apply:
                hidden, at = mask_text(text, [m], self.opts.partial), 0
                for (cell, _), part in zip(run, parts):
                    new = hidden[at:at + len(part)]
                    at += len(part) + len(sep)
                    if "*" in new:
                        cell.value, cell.number_format = new, "@"
            return

    def filters(self, ws, no: int) -> None:
        """자동 필터에 적힌 값. 칸을 가려도 고른 값이 파일에 남는다."""
        from openpyxl.worksheet.cell_range import CellRange

        for holder in [ws.auto_filter, *(t.autoFilter for t in ws.tables.values())]:
            for column in list(getattr(holder, "filterColumn", None) or []):
                kept = [str(v) for v in getattr(column.filters, "filter", None) or []]
                kept += [str(c.val) for c in getattr(column.customFilters, "customFilter", None) or []]
                hits = [m for v in kept for m in _find(v, self.opts)]
                area = CellRange(holder.ref)
                head = ws.cell(area.min_row, area.min_col + (column.colId or 0)).value
                for d in getattr(column.filters, "dateGroupItem", None) or []:
                    if isinstance(head, str) and _BIRTH_LABEL_ONLY.match(head):
                        hits += _find(f"{int(d.year)}-{int(d.month or 1):02}-{int(d.day or 1):02}", self.opts, "생년월일")
                if hits:
                    for m in hits:
                        self.result.findings.append(Finding(no, m.kind, _preview(m.text), f"{ws.title} 필터"))
                    if self.apply:
                        holder.filterColumn.remove(column)
                        if not holder.filterColumn:
                            # 거르는 조건이 없어졌으니 숨은 줄도 보이게 한다. 까닭 없이 숨은 줄이 남지 않게
                            for line in range(area.min_row + 1, area.max_row + 1):
                                if line in ws.row_dimensions:
                                    ws.row_dimensions[line].hidden = False

    def formula(self, cell, no: int, where: str) -> bool:
        """수식의 결과에 개인정보가 있으면 수식 대신 가린 글자를 남긴다. 다시 계산하면 도로 나타나기 때문이다."""
        shown = self.shown[cell.coordinate].value if self.shown is not None else None
        text = getattr(cell.value, "text", None) or (cell.value if isinstance(cell.value, str) else "")
        prev = _left_text(cell)
        if isinstance(shown, (dt.datetime, dt.date)) and self.birth(cell):
            shown, prev = shown.strftime("%Y-%m-%d"), "생년월일"
        if isinstance(shown, str) and _find(shown, self.opts, prev):
            new = self.text(shown, no, where, prev)
            self.formulas += 1
            if self.apply:
                cell.value = new.lstrip("=")
            return True
        # 결과가 저장돼 있지 않거나 지금은 다른 값인 수식: 따옴표 안의 글을 이어 보고, 수식은 살려 둔 채 그 글만 가린다
        plain = re.sub(r'"\s*&\s*"', "", text)
        if not _find(plain, self.opts):
            return False
        new = self.text(plain, no, where)
        if self.apply:
            if isinstance(cell.value, str):
                cell.value = new
            else:
                cell.value.text = new
        return True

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
        if value is None or (cell.data_type == "f" and self.formula(cell, no, where)):
            pass
        elif isinstance(value, str):
            prev = _left_text(cell)
            if cell.data_type != "f" and self.birth(cell):
                prev = "생년월일"
            column = self.columns.get(cell.column) if cell.data_type != "f" else None
            if column and value.strip() and cell.column in self.doubt:
                self.doubt.discard(cell.column)
                if next(column_pieces(column, value), None) is None:
                    self.columns.pop(cell.column)
                    column = None
            new = self.text(value, no, where, prev, column)
            if column:
                note_unsure(self.result, self.opts, column, value, where, _find(value, self.opts, prev, column))
            if self.apply and new != value:
                cell.value = new
                self.changed[value.strip()] = new
            if cell.data_type != "f":
                name = value.strip()
                kind = column_kind(name)
                if kind:
                    self.latest = (cell.column, kind)
                    for col in range(cell.column, cell.column + self.wide.get(cell.coordinate, 1)):
                        self.columns[col] = kind
                        self.doubt.discard(col)
                else:
                    if self.latest and name:
                        if is_filled(self.latest[1], name):
                            self.doubt.add(self.latest[0])
                        self.latest = None
                    if column in ("name", "person") and _known_label(name):
                        self.columns.pop(cell.column, None)
                if len(name) <= 20 and (_BIRTH_LABEL_ONLY.match(name) or _PHONE.search(name)
                                        or any(rx.fullmatch(name) for rx in (_AMOUNT, _RRN_FULL, _LONG_FULL))):
                    self.heads[cell.column] = (name.replace("\n", " "), cell.row)
                elif not re.search(r"[\d*]", name) and not _BLANK_WORD.fullmatch(name):
                    self.heads.pop(cell.column, None)      # 다른 머리글이 나오면 앞의 것은 끝난 것이다
        elif self.birth(cell) and self.birthday(cell, no, where):
            pass
        else:
            for digits in _number_text(value, cell.number_format, self.label(cell)):
                matches = _find(digits, self.opts)
                if matches:
                    new = self.text(digits, no, where)
                    if self.apply:
                        cell.value = new
                        cell.number_format = "@"
                    break

        self.around(cell, no, where)

    def birthday(self, cell, no: int, where: str) -> bool:
        """'생년월일' 칸의 날짜(엑셀이 날짜로 바꿔 저장한 것)와 19900101·900101 같은 숫자."""
        value = cell.value
        if isinstance(value, (dt.datetime, dt.date)):
            text = value.strftime("%Y-%m-%d")
        elif isinstance(value, (int, float)) and not isinstance(value, bool) and float(value).is_integer() and 0 < value < 10 ** 8:
            text = str(int(value))
            text = text if len(text) == 8 else text.zfill(6)
        else:
            return False
        new = self.text(text, no, where, "생년월일")
        if new == text:
            return False
        if self.apply:
            cell.value, cell.number_format = new, "@"
        return True

    def around(self, cell, no: int, where: str) -> None:
        """칸에 딸린 메모와 링크."""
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
            for attr in ("target", "tooltip", "location", "display"):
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


def _mask_part(name: str, xml: str, opts: MaskOptions, result: MaskResult, changed: dict[str, str] | None = None) -> str:
    """openpyxl 이 손대지 않는 부분: 차트 제목·축 이름·저장된 값, 외부 연결의 저장된 값·경로."""
    import html

    where = "차트" if _CHART.search(name) else "외부 연결"

    def fix(value: str) -> str | None:
        matches = _find(value, opts)
        for m in matches:
            result.findings.append(Finding(0, m.kind, _preview(m.text), where))
        if value.strip() in (changed or {}):        # 가린 칸의 사본 (차트의 가로축에 저장된 이름)
            return changed[value.strip()]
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


def _has_drawings(path: Path) -> bool:
    with zipfile.ZipFile(path) as z:
        return any(n.startswith("xl/drawings/") for n in z.namelist())


def _is_extra_part(name: str) -> bool:
    return bool(_CHART.search(name) or _EXTERNAL.search(name) or _EXTERNAL_RELS.search(name))


def _extra_parts(src: Path, dst: Path | None, opts: MaskOptions, result: MaskResult, masked: dict[str, str] | None = None) -> None:
    """차트·외부 연결처럼 셀 밖에 따로 저장된 글을 검사한다. dst 가 있으면 그 파일에서 가린다."""
    if dst is None:
        with zipfile.ZipFile(src) as z:
            for name in z.namelist():
                if _is_extra_part(name):
                    _mask_part(name, z.read(name).decode("utf-8", "replace"), opts, result)
        return
    with zipfile.ZipFile(dst) as z:
        items = [(info, z.read(info)) for info in z.infolist()]
    changed, out = False, []
    for info, data in items:
        if _is_extra_part(info.filename):
            new = _mask_part(info.filename, data.decode("utf-8"), opts, result, masked).encode("utf-8")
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
    values = _load_values(path)
    _Walker(wb, opts, result, apply=False, values=values).run()
    if values is not None:
        values.close()
    wb.close()
    _extra_parts(path, None, opts, result)
    copy_shapes(path, None, opts, result)
    _images(path, None, opts, result)
    return result


def mask_xlsx(src: str | Path, dst: str | Path, opts: MaskOptions | None = None) -> MaskResult:
    """src 의 개인정보를 가려 dst 로 저장한다. 원본은 바꾸지 않는다."""
    opts = opts or MaskOptions()
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        raise ValueError("원본 파일을 덮어쓸 수 없습니다. 다른 저장 위치를 지정하세요.")

    result = MaskResult(source=src, output=dst, unit="개 시트")
    wb = _load(src, rich=True)
    styled = _take_styled(wb)
    result.pages = len(wb.worksheets)
    values = _load_values(src)
    walker = _Walker(wb, opts, result, apply=True, values=values)
    walker.run()
    if values is not None:
        values.close()

    if opts.clear_metadata:
        from openpyxl.packaging.core import DocumentProperties

        wb.properties = DocumentProperties(creator="", lastModifiedBy="")

    dst.parent.mkdir(parents=True, exist_ok=True)
    plain = {(ws.title, c.coordinate): c.value for ws in wb.worksheets for c in ws._cells.values()} if _has_drawings(src) else {}
    _give_styled(styled)
    wb.save(dst)
    _extra_parts(src, dst, opts, result, walker.changed)
    copy_shapes(src, dst, opts, result, lambda sheet, cell: plain.get((sheet, cell)))
    wb.close()
    _images(src, dst, opts, result)

    # 저장된 결과를 다시 열어 남은 개인정보가 없는지 확인
    # 그림은 처리하면서 이미 다시 확인했으므로 글만 재검사한다
    result.remaining += len(scan_xlsx(dst, replace(opts, ocr=False)).findings)
    return result
