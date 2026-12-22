# SPDX-License-Identifier: AGPL-3.0-or-later
"""산출내역서와 출장 증빙을 엑셀(xlsx)로. 금액은 수식으로 넣어 엑셀에서 고쳐도 합계가 따라온다."""

from __future__ import annotations

import io
from datetime import date

FONT = "맑은 고딕"


def _num(v) -> float | int:
    n = float(v or 0)
    if not -1e15 < n < 1e15:
        raise ValueError("숫자가 너무 큽니다")
    return int(n) if n == int(n) else n


def _text(v, limit: int = 200) -> str:
    """엑셀이 수식으로 읽지 않는 글 (= 로 시작해도 글자로 남게 셀 종류를 따로 적는다)."""
    import re

    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v or ""))[:limit]


class _Page:
    """자주 쓰는 모양을 묶은 시트."""

    def __init__(self, title: str, widths: list[float]):
        import openpyxl
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter

        self.book = openpyxl.Workbook()
        self.ws = self.book.active
        self.ws.title = title
        self.columns = len(widths)
        self.letter = get_column_letter
        for i, w in enumerate(widths, 1):
            self.ws.column_dimensions[get_column_letter(i)].width = w
        line = Side(style="thin", color="7F7F7F")
        self.box = Border(left=line, right=line, top=line, bottom=line)
        self._font, self._fill, self._align = Font, PatternFill, Alignment
        self.ws.sheet_view.showGridLines = False
        page = self.ws.page_setup
        page.paperSize, page.fitToWidth, page.fitToHeight = 9, 1, 0          # A4, 너비는 한 쪽에
        self.ws.sheet_properties.pageSetUpPr = openpyxl.worksheet.properties.PageSetupProperties(fitToPage=True)
        self.ws.print_options.horizontalCentered = True
        self.ws.page_margins.left = self.ws.page_margins.right = 0.5

    def put(self, row: int, col: int, value, *, to: int = 0, bold=False, size=10, align="left", fill="", box=True, money=False, formula=False, color="000000"):
        """값 하나. to 가 있으면 그 칸까지 합친다. 글은 formula 가 아니면 언제나 글자로 넣는다."""
        for c in range(col, (to or col) + 1):
            if box:
                self.ws.cell(row, c).border = self.box
        cell = self.ws.cell(row, col)
        cell.value = value
        if isinstance(value, str) and not formula:
            cell.data_type = "s"
        cell.font = self._font(name=FONT, size=size, bold=bold, color=color)
        cell.alignment = self._align(horizontal="right" if money else align, vertical="center", wrap_text=True)
        if fill:
            cell.fill = self._fill("solid", fgColor=fill)
        if money:
            cell.number_format = "#,##0"
        if to > col:
            self.ws.merge_cells(start_row=row, start_column=col, end_row=row, end_column=to)
        return f"{self.letter(col)}{row}"

    def bytes(self) -> bytes:
        buf = io.BytesIO()
        self.book.save(buf)
        return buf.getvalue()


HEAD, SUM, TOTAL, CHECK = "E9EBE4", "F5F6F2", "FFF3A8", "FFF3A8"


def _fields(p: _Page, r: int, pairs) -> int:
    """이름과 값을 한 줄에 둘씩."""
    pairs = [(k, _text(v)) for k, v in pairs if _text(v)]
    half = p.columns // 2
    for i in range(0, len(pairs), 2):
        two = pairs[i:i + 2]
        p.put(r, 1, two[0][0], bold=True, fill=HEAD, align="center")
        p.put(r, 2, two[0][1], to=half if len(two) == 2 else p.columns)
        if len(two) == 2:
            p.put(r, half + 1, two[1][0], bold=True, fill=HEAD, align="center")
            p.put(r, half + 2, two[1][1], to=p.columns)
        r += 1
    return r


def cost_sheet(m: dict) -> bytes:
    """산출내역서. m: {name, title, period, dept, basis, groups: [{key, name, heads, rows: [{name, unit, qty, dur, pct, note}]}],
    adds: [{key, name, rate, base: [key], why}], cut, vat}"""
    p = _Page("산출내역서", [22, 14, 9, 10, 10, 16, 26])
    ws = p.ws
    p.put(1, 1, "산 출 내 역 서", to=7, bold=True, size=18, align="center", box=False)
    ws.row_dimensions[1].height = 36
    r = _fields(p, 3, [("용역명", m.get("title")), ("용역 종류", m.get("name")), ("용역 기간", m.get("period")), ("요청 부서", m.get("dept")),
                       ("작성일", "{0.year}. {0.month}. {0.day}.".format(date.today()))])
    r += 1
    totals: dict[str, str] = {}
    for g in m["groups"]:
        for c, head in enumerate(["세목", *[_text(x) for x in g["heads"]], "금액(원)", "비고"], 1):
            p.put(r, c, f"{_text(g['name'])} {head}" if c == 1 else head, bold=True, fill=HEAD, align="center")
        first = r = r + 1
        for row in g["rows"]:
            p.put(r, 1, _text(row.get("name")))
            p.put(r, 2, _num(row.get("unit")), money=True)
            for c, k in ((3, "qty"), (4, "dur"), (5, "pct")):
                p.put(r, c, _num(row.get(k)), align="right")
            p.put(r, 6, f"=ROUNDDOWN(ROUND(B{r}*C{r}*D{r}*E{r}/100,4),0)", money=True, formula=True)
            p.put(r, 7, _text(row.get("note")))
            r += 1
        p.put(r, 1, f"{_text(g['name'])} 소계", to=5, bold=True, fill=SUM, align="center")
        totals[g["key"]] = p.put(r, 6, f"=SUM(F{first}:F{r - 1})" if g["rows"] else 0, money=True, formula=True, bold=True, fill=SUM)
        p.put(r, 7, "", fill=SUM)
        r += 2
    for c, (head, to) in {1: ("구분", 1), 2: ("산출 기준", 4), 5: ("비율(%)", 5), 6: ("금액(원)", 6), 7: ("비고", 7)}.items():
        p.put(r, c, head, to=to, bold=True, fill=HEAD, align="center")
    r += 1
    parts = []
    for g in m["groups"]:
        p.put(r, 1, _text(g["name"]))
        p.put(r, 2, "위 소계", to=4)
        p.put(r, 5, "")
        parts.append(p.put(r, 6, f"={totals[g['key']]}", money=True, formula=True))
        p.put(r, 7, "")
        r += 1
    for a in m["adds"]:
        p.put(r, 1, _text(a["name"]))
        p.put(r, 2, _text(a["why"]), to=4)
        p.put(r, 5, _num(a["rate"]), align="right")
        base = "+".join(totals[k] for k in a["base"])
        cell = p.put(r, 6, f"=ROUNDDOWN(ROUND(({base})*E{r}/100,4),0)", money=True, formula=True)
        p.put(r, 7, "")
        totals[a["key"]] = cell
        parts.append(cell)
        r += 1

    def line(name: str, note: str, formula, **kw) -> str:
        nonlocal r
        p.put(r, 1, name, bold=True, fill=kw.get("fill", SUM))
        p.put(r, 2, note, to=5, fill=kw.get("fill", SUM))
        cell = p.put(r, 6, formula, money=True, formula=True, bold=True, fill=kw.get("fill", SUM))
        p.put(r, 7, "", fill=kw.get("fill", SUM))
        r += 1
        return cell

    total = line("합계", "", f"=SUM({parts[0]}:{parts[-1]})")
    cut = int(m.get("cut") or 1)
    if cut not in (1, 10, 100, 1000, 10000):
        raise ValueError("단수 정리 단위가 다릅니다")
    supply = line("공급가액" if m.get("vat") else "총액", f"{cut:,}원 미만 버림" if cut > 1 else "", f"=ROUNDDOWN({total}/{cut},0)*{cut}", **({} if m.get("vat") else {"fill": TOTAL}))
    if m.get("vat"):
        vat = line("부가가치세", "공급가액의 10%", f"=ROUNDDOWN({supply}/10,0)")
        supply = line("총액", "공급가액 + 부가가치세", f"={supply}+{vat}", fill=TOTAL)
    p.put(r, 1, "한글 금액", bold=True, fill=HEAD, align="center")
    p.put(r, 2, f'="일금 "&TEXT({supply},"[DBNum4][$-412]General")&"원정"', to=7, formula=True)
    r += 2
    if m.get("basis"):
        p.put(r, 1, _text(m["basis"], 400), to=7, size=9, box=False, color="5F6775")
        ws.row_dimensions[r].height = 28
    return p.bytes()


KINDS = ["교통비", "유류비", "숙박비", "기타"]


def receipt_sheet(m: dict, pictures: list[tuple[str, bytes]]) -> bytes:
    """출장 증빙. m: {user, dept, region, purpose, rows: [{date, content, kind, amount, check}]}. pictures: (이름, JPEG)"""
    from openpyxl.drawing.image import Image as Picture
    from PIL import Image

    p = _Page("출장 증빙", [6, 13, 30, 13, 13, 13, 13, 14])
    ws = p.ws
    p.put(1, 1, "출장 증빙", to=8, bold=True, size=18, align="center", box=False)
    ws.row_dimensions[1].height = 36
    r = 3
    for pairs in ((("사용자", m.get("user")), ("부서명", m.get("dept"))), (("사용 지역", m.get("region")), ("적요", m.get("purpose")))):
        p.put(r, 1, pairs[0][0], to=2, bold=True, fill=HEAD, align="center")
        p.put(r, 3, _text(pairs[0][1]))
        p.put(r, 4, pairs[1][0], bold=True, fill=HEAD, align="center")
        p.put(r, 5, _text(pairs[1][1]), to=8)
        r += 1
    r += 1
    for c, head in enumerate(["번호", "날짜", "내용", *KINDS, "합계(원)"], 1):
        p.put(r, c, head, bold=True, fill=HEAD, align="center")
    head_row, first = r, r + 1
    rows = m["rows"]
    if not rows:
        raise ValueError("내역이 없습니다")
    unsure = False
    for n, row in enumerate(rows, 1):
        r += 1
        fill = CHECK if row.get("check") else ""
        unsure = unsure or bool(fill)
        p.put(r, 1, n, align="center")
        day = str(row.get("date") or "")
        cell = ws[p.put(r, 2, date.fromisoformat(day) if day else "", align="center", fill=fill)]
        if day:
            cell.number_format = "yyyy-mm-dd"
        p.put(r, 3, _text(row.get("content")))
        kind = KINDS.index(row["kind"]) if row.get("kind") in KINDS else 3
        for k in range(4):
            p.put(r, 4 + k, _num(row.get("amount")) if k == kind else "", money=True, fill=fill if k == kind else "")
        p.put(r, 8, f"=SUM(D{r}:G{r})", money=True, formula=True)
    last = r
    r += 1
    p.put(r, 1, "합계", to=3, bold=True, fill=TOTAL, align="center")
    for c in range(4, 9):
        letter = p.letter(c)
        p.put(r, c, f"=SUM({letter}{first}:{letter}{last})", money=True, formula=True, bold=True, fill=TOTAL)
    if unsure:
        r += 1
        p.put(r, 1, "노란 칸은 사진에서 자동으로 읽고 아직 확인하지 않은 값입니다. 영수증과 견줘 보세요.", to=8, size=9, box=False, color="5F6775")
    ws.print_title_rows = f"{head_row}:{head_row}" if len(rows) > 40 else None
    # 증빙 사진: 두 장씩 나란히. 칸 너비에 맞춰 줄인다
    if pictures:
        r += 2
        p.put(r, 1, "증빙", to=8, bold=True, fill=HEAD, align="center")
        r += 1
    keep = []
    for i in range(0, len(pictures), 2):
        tall = 0
        for (name, data), (col, to) in zip(pictures[i:i + 2], ((1, 4), (5, 8))):
            p.put(r, col, _text(name, 80), to=to, size=9, box=False, color="5F6775")
            img = Image.open(io.BytesIO(data))
            k = min(400 / img.width, 560 / img.height, 1)
            view = Picture(io.BytesIO(data))
            view.width, view.height = round(img.width * k), round(img.height * k)
            view.anchor = f"{p.letter(col)}{r + 1}"
            ws.add_image(view)
            keep.append(view)
            tall = max(tall, view.height)
        need = tall * 0.75 + 12                 # 픽셀 → 포인트
        rows_for = max(1, int(need // 400) + 1)
        for n in range(rows_for):               # 한 줄은 409포인트를 넘을 수 없다
            ws.row_dimensions[r + 1 + n].height = need / rows_for
        r += 1 + rows_for
    return p.bytes()
