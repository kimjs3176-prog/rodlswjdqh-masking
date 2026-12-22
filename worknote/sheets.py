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


CHECK = "FFF3A8"                                # 아직 확인하지 않은 값


def cost_sheet(m: dict) -> bytes:
    """산출내역서. 품목마다 단위·수량·단가·기간·참여율을 적고 소계를 차례로 쌓는다.
    m: {name, title, period, dept, basis, groups: [{key, name, half, rows: [{name, measure, unit, qty, dur, pct, note}]}],
    adds: [{key, name, rate, base: [key], why}], cut, vat, last}. half: 단가가 참여율 50% 기준. last: 부가세까지 더한 뒤 버린다"""
    cut = int(m.get("cut") or 1)
    if cut not in (1, 10, 100, 1000, 10000, 100000):
        raise ValueError("단수 정리 단위가 다릅니다")
    p = _Page("산출내역서", [48, 6, 10, 14, 10, 9, 17, 42])
    ws = p.ws
    ws.page_setup.orientation = "landscape"
    title = _text(m.get("title")) or _text(m.get("name"))
    p.put(1, 1, title if title.endswith("산출내역서") else f"{title} 산출내역서", to=8, bold=True, size=16, align="center", box=False)
    ws.row_dimensions[1].height = 34
    facts = [f"{k}: {_text(m.get(key))}" for k, key in (("용역 기간", "period"), ("요청 부서", "dept")) if _text(m.get(key))]
    p.put(2, 1, "   ".join([*facts, "작성일: {0.year}. {0.month}. {0.day}.".format(date.today())]), to=8, size=9, align="right", box=False, color="5F6775")
    r = 3
    for c, head in enumerate(["품목", "단위", "수량", "단가", "기간(횟수)", "참여율", "금액", "비고"], 1):
        p.put(r, c, head, bold=True, fill="E2EFDA", align="center")
    ws.print_title_rows = "3:3"
    no = 0

    def line(label, formula, *, fill="", bold=False, note="", rate=None, number=True, formula_label=False) -> str:
        nonlocal r, no
        r += 1
        if number:
            no += 1
            label = f'="{no}. "&' + label if formula_label else f"{no}. {label}"
        p.put(r, 1, label, bold=bold or number, fill=fill, formula=formula_label)
        for c in range(2, 7):
            p.put(r, c, "", fill=fill)
        if rate is not None:
            ws[p.put(r, 6, rate, align="right")].number_format = "0.0##%"
        p.put(r, 8, note, fill=fill)
        return p.put(r, 7, formula, money=True, formula=True, bold=bold, fill=fill)

    sums: dict[str, str] = {}
    for g in m["groups"]:
        r += 1
        no += 1
        p.put(r, 1, f"{no}. {_text(g['name'])}", to=8, bold=True)
        first = r + 1
        for row in g["rows"]:
            r += 1
            dur, pct = _num(row.get("dur")), _num(row.get("pct"))
            plain = g["key"] != "labor" and dur == 1 and pct == 100              # 기간과 비율을 쓰지 않는 경비
            p.put(r, 1, "  " + _text(row.get("name")))
            p.put(r, 2, _text(row.get("measure"), 10), align="center")
            p.put(r, 3, _num(row.get("qty")), align="center")
            p.put(r, 4, _num(row.get("unit")), money=True)
            p.put(r, 5, "" if plain else dur, align="center")
            ws[p.put(r, 6, "" if plain else pct / 100, align="right")].number_format = "0.0##%"
            share = "" if plain else f"*E{r}*F{r}/50%" if g.get("half") else f"*E{r}*F{r}"
            p.put(r, 7, f"=ROUNDDOWN(ROUND(C{r}*D{r}{share},4),0)", money=True, formula=True)
            p.put(r, 8, _text(row.get("note")))
        sums[g["key"]] = line(f"  {_text(g['name'])} 합계", f"=SUM(G{first}:G{r})" if g["rows"] else 0, fill="FFFF00", bold=True, number=False)
    BLUE = "D9E1F2"
    level, inside = 1, [g["key"] for g in m["groups"]]
    so_far = line(f"소계1({'+'.join(_text(g['name']) for g in m['groups'])})", "=" + "+".join(sums[k] for k in inside), fill=BLUE, bold=True)
    names = {x["key"]: _text(x["name"]).replace('"', "") for x in (*m["groups"], *m["adds"])}
    for a in m["adds"]:
        whole = sorted(a["base"]) == sorted(inside)
        base = so_far if whole else "(" + "+".join(sums[k] for k in a["base"]) + ")"
        what = f"소계{level}" if whole else "+".join(names[k] for k in a["base"])
        label = f'"{names[a["key"]]}({what}의 "&ROUND(F{r + 1}*100,3)&"%)"'
        sums[a["key"]] = line(label, f"=ROUNDDOWN(ROUND({base}*F{r + 1},4),0)", fill=BLUE, rate=_num(a["rate"]) / 100, formula_label=True)
        inside.append(a["key"])
        so_far = line(f"소계{level + 1}(소계{level}+{names[a['key']]})", f"={so_far}+{sums[a['key']]}", fill=BLUE)
        level += 1
    trim = f"{cut:,}원 미만 버림" if cut > 1 else ""
    end = f"=ROUNDDOWN({so_far}/{cut},0)*{cut}"
    if m.get("vat"):
        if not m.get("last") and cut > 1:
            so_far = line("공급가액", end, fill=BLUE, bold=True, note=trim)
            trim = ""
        what = "공급가액" if not m.get("last") and cut > 1 else f"소계{level}"
        vat = line(f"부가가치세({what}의 10%)", f"=ROUNDDOWN({so_far}/10,0)", fill=BLUE)
        so_far = line(f"소계{level + 1}({what}+부가가치세)", f"={so_far}+{vat}", fill="D9D9D9", bold=True)
        end = f"=ROUNDDOWN({so_far}/{cut},0)*{cut}" if m.get("last") else f"={so_far}"
    total = line("  합계", end, fill="C6E0B4", bold=True, number=False, note=trim)
    r += 1
    p.put(r, 1, "  한글 금액")
    p.put(r, 2, f'="일금 "&TEXT({total},"[DBNum4][$-412]General")&"원정"', to=8, formula=True)
    if m.get("basis"):
        r += 2
        p.put(r, 1, "※ " + _text(m["basis"], 400), to=8, size=9, box=False, color="5F6775")
        ws.row_dimensions[r].height = 28
    return p.bytes()


KINDS = ["교통비", "유류비", "숙박비", "기타"]


def receipt_sheet(m: dict, pictures: list[tuple[str, bytes]]) -> bytes:
    """출장증빙서식. m: {user, dept, region, purpose, rows: [{date, content, kind, amount, check}]}. pictures: (이름, 그림)"""
    from openpyxl.drawing.image import Image as Picture
    from PIL import Image

    rows = m["rows"]
    if not rows:
        raise ValueError("내역이 없습니다")
    heads = ["대중교통비", "유류비", "숙박비용"]
    if any(row.get("kind") not in KINDS[:3] for row in rows):
        heads.append("기타")                    # 식비·회의비처럼 서식에 칸이 없는 것이 있을 때만
    p = _Page("출장증빙서식", [12, 34, 14, 15, 15, 15, *([14] if len(heads) == 4 else [])])
    ws, end, blue = p.ws, 3 + len(heads), "DDEBF7"
    p.put(1, 1, "출 장 증 빙 서 식", to=end, bold=True, size=20, align="center", box=False)
    ws.row_dimensions[1].height = 34
    p.put(3, 1, "사용자", bold=True, size=12, fill=blue)
    p.put(3, 2, _text(m.get("user")), to=3, bold=True, size=12, align="center")
    p.put(3, 4, "부서명", bold=True, size=12, fill=blue)
    p.put(3, 5, _text(m.get("dept")), to=end, bold=True, size=12, align="center")
    for r, name, key in ((4, "사용지역", "region"), (5, "적요", "purpose")):
        p.put(r, 1, name, bold=True, size=12, fill=blue)
        p.put(r, 2, _text(m.get(key)), to=end, bold=True, size=12, align="center")
    for r in (3, 4, 5):
        ws.row_dimensions[r].height = 26
    r = 7
    for c, head in enumerate(["내용", "날짜", *heads], 2):
        p.put(r, c, head, bold=True, size=12, align="center")
    first, unsure = r + 1, False
    for row in [*rows, *[{}] * (3 - len(rows))]:             # 적어도 세 줄
        r += 1
        fill = CHECK if row.get("check") else ""
        unsure = unsure or bool(fill)
        p.put(r, 2, _text(row.get("content")), size=11, align="center")
        day = str(row.get("date") or "")
        cell = ws[p.put(r, 3, date.fromisoformat(day) if day else "", size=11, align="center", fill=fill)]
        if day:
            cell.number_format = "yyyy-mm-dd"
        kind = -1 if not row else KINDS.index(row["kind"]) if row.get("kind") in KINDS else 3
        for k in range(len(heads)):
            p.put(r, 4 + k, _num(row.get("amount")) if k == kind else "", size=11, money=True, fill=fill if k == kind else "")
    p.put(7, 1, "사용내역", bold=True, size=12, align="center", fill=blue)
    for n in range(8, r + 1):
        p.put(n, 1, None, fill=blue)
    ws.merge_cells(start_row=7, start_column=1, end_row=r, end_column=1)
    last = r
    r += 1
    p.put(r, 1, "합계", bold=True, size=12, align="center", fill=blue)
    p.put(r, 2, f'="총 "&TEXT(SUM(D{first}:{p.letter(end)}{last}),"#,##0")&"원"', bold=True, size=11, align="center", formula=True)
    p.put(r, 3, "")
    for c in range(4, end + 1):
        p.put(r, c, f"=SUM({p.letter(c)}{first}:{p.letter(c)}{last})", size=11, bold=True, money=True, formula=True)
    if unsure:
        r += 1
        p.put(r, 1, "노란 칸은 사진에서 자동으로 읽고 아직 확인하지 않은 값입니다. 영수증과 견줘 보세요.", to=end, size=9, box=False, color="5F6775")
    if pictures:
        r += 2
        p.put(r, 1, "<증빙>", to=end, bold=True, size=18, box=False)
        ws.row_dimensions[r].height = 28
        r += 1
    # 옆으로 넓은 그림(화면을 찍은 것)은 한 줄에 하나, 나머지는 두 장씩 나란히
    sized = [(name, data, Image.open(io.BytesIO(data)).size) for name, data in pictures]
    lines: list[list] = []
    for shot in sized:
        wide = shot[2][0] > shot[2][1] * 1.25
        if wide or not lines or len(lines[-1]) == 2 or lines[-1][0][2][0] > lines[-1][0][2][1] * 1.25:
            lines.append([shot])
        else:
            lines[-1].append(shot)
    keep = []
    for shots in lines:
        tall, room = 0, 700 if len(shots) == 1 and shots[0][2][0] > shots[0][2][1] * 1.25 else 350
        for (name, data, (w, h)), (col, to) in zip(shots, ((1, 3), (4, end))):
            k = min(room / w, 560 / h, 1)
            view = Picture(io.BytesIO(data))
            view.width, view.height = round(w * k), round(h * k)
            view.anchor = f"{p.letter(col)}{r}"
            ws.add_image(view)
            keep.append(view)
            tall = max(tall, view.height)
        need = tall * 0.75 + 12                 # 픽셀 → 포인트
        rows_for = max(1, int(need // 400) + 1)
        for n in range(rows_for):               # 한 줄은 409포인트를 넘을 수 없다
            ws.row_dimensions[r + n].height = need / rows_for
        r += rows_for
    return p.bytes()
