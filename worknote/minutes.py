# SPDX-License-Identifier: AGPL-3.0-or-later
"""회의록을 한글(hwpx) 문서로: 서식 보관함의 '회의록' 서식에 적은 내용을 채운다.

모르는 것(부서 이름, 작성자·확인자, 불참자, 다음 회의)은 채우지 않고 두어 한글에서 이어 적게 한다.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import date, datetime, timezone
from xml.sax.saxutils import escape

from .forms import FILES

FORM = "회의록.hwpx"
_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]")      # XML 에 넣을 수 없는 글자
_ROW = re.compile(r"<hp:tr>.*?</hp:tr>", re.S)
_CELL = re.compile(r"<hp:tc .*?</hp:tc>", re.S)
_PARA = re.compile(r"<hp:p [^>]*>.*?</hp:p>", re.S)
_TEXT = re.compile(r"<hp:t>.*?</hp:t>", re.S)


def _clean(text: str) -> str:
    return _BAD.sub("", str(text or "")).replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")


def _day(text: str) -> str:
    """'2026-12-24 14:00' → '2026. 12. 24.(목) 14:00'. 날짜가 아니면 적은 그대로."""
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)(?:[ T](\d\d:\d\d))?", text or "")
    try:
        d = date(int(m[1]), int(m[2]), int(m[3])) if m else None
    except ValueError:
        d = None
    return f"{d.year}. {d.month}. {d.day}.({'월화수목금토일'[d.weekday()]}){' ' + m[4] if m[4] else ''}" if d else _clean(text)


def _task(n: int, a: dict) -> str:
    due = re.sub(r"^\d{4}\. ", "", _day(a["due"])) if a["due"] else ""
    extra = ", ".join(x for x in (f"담당: {a['owner'].strip()}" if a["owner"].strip() else "", f"기한: {due}" if due else "", "완료" if a["done"] else "") if x)
    return f"{n}. {' '.join(a['task'].split())}" + (f"({extra})" if extra else "")


def _fill_cell(cell: str, text: str) -> str:
    """칸의 첫 문단 모양 그대로, 줄마다 문단 하나씩."""
    first = _PARA.search(cell)
    lines = _clean(text).strip("\n").split("\n")
    paras = "".join(_TEXT.sub(lambda _, t=line: f"<hp:t>{escape(t.rstrip())}</hp:t>", first.group(), count=1) for line in lines)
    return cell[:first.start()] + paras + cell[_last_para(cell):]


def _last_para(cell: str) -> int:
    return max(m.end() for m in _PARA.finditer(cell))


def make(meeting: dict, actions: list[dict]) -> bytes:
    """회의록 하나를 hwpx 로."""
    name = " ".join(_clean(meeting["title"]).split())
    title = name if name.endswith("회의록") else f"{name} 회의록".strip()
    values = {"회의명": name, "일시": _day(meeting["date"]), "장소": meeting["place"], "참석자": meeting["attendees"], "불참자": "", "안건": meeting["agenda"],
              "협의내용": meeting["content"], "결정사항": meeting["decisions"], "후속조치": "\n".join(_task(n, a) for n, a in enumerate((a for a in actions if a["task"].strip()), 1)), "다음회의": ""}
    with zipfile.ZipFile(FILES / FORM) as z:
        parts = [(i, z.read(i)) for i in z.infolist()]
    section = next(d for i, d in parts if i.filename == "Contents/section0.xml").decode("utf-8")
    head, table = section[:section.index('<hp:tbl id="1001"')], section[section.index('<hp:tbl id="1001"'):]
    end = table.index("</hp:tbl>")
    table, tail = table[:end], table[end:]
    rows, seen = [], []
    for row in _ROW.findall(table):
        cells = _CELL.findall(row)
        if len(cells) < 2:                         # 협의 내용의 둘째 줄: 한 칸에 모두 적으므로 뺀다
            continue
        label = re.sub(r"<[^>]+>|\s", "", cells[0])
        seen.append(label)
        n = len(rows)
        cells = [re.sub(r'rowSpan="\d+"', 'rowSpan="1"', re.sub(r'rowAddr="\d+"', f'rowAddr="{n}"', c)) for c in (cells[0].replace('height="4600"', 'height="2300"'), _fill_cell(cells[1], values[label]))]
        rows.append("<hp:tr>" + "".join(cells) + "</hp:tr>")
    first = _ROW.search(table).start()
    table = re.sub(r'rowCnt="\d+"', f'rowCnt="{len(rows)}"', table[:first], count=1) + "".join(rows)
    head = re.sub(r"<hp:t>[^<]*회의록</hp:t>", lambda _: f"<hp:t>{escape(title)}</hp:t>", head, count=1)
    year = re.match(r"(\d{4})-", meeting["date"] or "")
    if year:
        tail = tail.replace("<hp:t>20○○.", f"<hp:t>{year[1]}.", 1)
    section = head + table + tail
    stamp = f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
    preview = "\r\n".join(t for t in (re.sub(r"<[^>]+>", "", p) for p in _TEXT.findall(section)) if t)[:1000]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for info, data in parts:
            if info.filename == "Contents/section0.xml":
                data = section.encode("utf-8")
            elif info.filename == "Preview/PrvText.txt":
                data = preview.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").encode("utf-8")
            elif info.filename == "Contents/content.hpf":
                text = re.sub(r"<opf:title>.*?</opf:title>", lambda _: f"<opf:title>{escape(title)}</opf:title>", data.decode("utf-8"), flags=re.S)
                data = re.sub(r'(<opf:meta name="(?:CreatedDate|ModifiedDate|date)" content="text">)[^<]*', rf"\g<1>{stamp}", text).encode("utf-8")
            z.writestr(info, data)
    return out.getvalue()


def file_name(meeting: dict) -> str:
    day = re.match(r"\d{4}-\d\d-\d\d", meeting["date"] or "")
    name = " ".join(_clean(meeting["title"]).split())[:60].strip()
    return " ".join(x for x in (day[0] if day else "", name, "" if name.endswith("회의록") else "회의록") if x) + ".hwpx"
