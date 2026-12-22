# SPDX-License-Identifier: AGPL-3.0-or-later
"""하이패스 영수증을 화면에서 찍은 그림. 한 장에 여러 건이 칸칸이 있고, 글자가 작은 점 글꼴이라 글자 인식이 숫자를 자주 틀린다.

그래서 칸을 나누고, 날짜와 금액의 숫자는 점 모양을 그대로 견줘 읽는다. 화면을 100% 배율로 찍었을 때만 맞으며,
맞지 않으면 아무것도 내놓지 않는다 (글자 인식 결과를 그대로 쓴다)."""

from __future__ import annotations

import re
from collections import Counter

# 숫자 한 자: 가로 5, 세로 9 점
_DIGITS = {
    "0": ".###. #...# #...# #...# #...# #...# #...# #...# .###.",
    "1": "..#.. .##.. ..#.. ..#.. ..#.. ..#.. ..#.. ..#.. ..#..",
    "2": ".###. #...# #...# ....# ...#. ..#.. .#... #.... #####",
    "3": ".###. #...# ....# ....# .###. ....# ....# #...# .###.",
    "4": "..##. ..##. .#.#. .#.#. #..#. #..#. ##### ...#. ...#.",
    "5": "##### #.... #.... ####. #...# ....# ....# #...# .###.",
    "6": ".###. #...# #.... #.... ####. #...# #...# #...# .###.",
    "7": "##### ....# ...#. ...#. ...#. ..#.. ..#.. ..#.. ..#..",
    "8": ".###. #...# #...# #...# .###. #...# #...# #...# .###.",
    "9": ".###. #...# #...# #...# .#### ....# ....# #...# .###.",
}
# 공급가액·부가세 줄은 한 점 낮은 글꼴이다. 견본에 없던 숫자(3·5·6·7)는 비워 두며, 그 숫자가 든 금액은 글자 인식으로 읽는다
_SMALL = {
    "0": ".###. #...# #...# #...# #...# #...# #...# .###.",
    "1": "..#.. ###.. ..#.. ..#.. ..#.. ..#.. ..#.. ..#..",
    "2": ".###. #...# #...# ....# ...#. ..#.. .#... #####",
    "4": "..##. ..##. .#.#. .#.#. #..#. ##### ...#. ...#.",
    "8": ".###. #...# #...# .###. #...# #...# #...# .###.",
    "9": ".###. #...# #...# #...# .#### ....# #...# .###.",
}
DARK = 100


def crisp(img) -> bool:
    """점 글꼴인가: 번짐 없이 새까만 점이 대부분이다 (사진과 휴대폰 화면은 아니다)."""
    h = img.histogram()
    dark = sum(h[:130])
    return max(img.size) <= 1600 and dark > 200 and sum(h[:40]) > dark * 0.7


def cells(img) -> list:
    """너비가 같은 칸이 옆으로 둘 이상 늘어선 그림이면 칸마다 잘라 낸다. 아니면 그림 하나."""
    from PIL import Image

    w, h = img.size
    if not (300 <= w <= 2400 and 150 <= h <= 4000):
        return [img]
    band = max(80, h // 6)
    upright = set()
    for y in range(0, max(1, h - band + 1), band // 2):
        means = img.crop((0, y, w, min(h, y + band))).resize((w, 1), Image.BOX).tobytes()
        upright.update(x for x, v in enumerate(means) if v < 90)
    strips = _between(upright, w, 120)
    if len(strips) < 2 or max(b - a for a, b in strips) > 1.12 * min(b - a for a, b in strips):
        return [img]
    out = []
    for a, b in strips:
        column = img.crop((a, 0, b, h))
        level = [y for y, v in enumerate(column.resize((1, h), Image.BOX).tobytes()) if v < 90]
        for y0, y1 in _between(level, h, 120):
            cell = column.crop((0, y0, b - a, y1))
            if sum(cell.histogram()[:DARK]) > 200:
                out.append((y0 // 60, a, cell))
    out.sort(key=lambda c: c[:2])                       # 윗줄부터, 왼쪽부터
    return [c for *_, c in out] if len(out) > 1 else [img]


def _between(lines, end: int, least: int) -> list[tuple[int, int]]:
    edges = [-1, *sorted(lines), end]
    return [(a + 1, b) for a, b in zip(edges, edges[1:]) if b - a - 1 >= least]


def numbers(img, shapes=None) -> list[list[str]]:
    """점 모양이 꼭 맞는 숫자들을 줄마다. 붙은 숫자는 한 덩어리이고, 쉼표만큼 떨어진 것은 이어 붙인다.

    숫자가 다 갖춰지지 않은 작은 글꼴에서는 바로 옆에 못 읽은 점이 있으면 그 줄을 버린다: 4,300 에서 3 을 못 읽고 00 만 내놓지 않게."""
    w, h = img.size
    data = img.point([0 if v < DARK else 1 for v in range(256)]).tobytes()
    white = [int(data[y * w:(y + 1) * w][::-1].translate(_BIT).decode(), 2) for y in range(h)]       # 오른쪽 끝 비트가 왼쪽 끝 점
    shapes = shapes or _DIGITS
    tall = len(shapes["0"].split())
    full = (1 << w) - 1
    black = [full ^ row for row in white]
    out = []
    for y in range(h - tall + 1):
        hits = []
        for digit, shape in shapes.items():
            at = full >> 4
            for j, line in enumerate(shape.split()):
                for i, dot in enumerate(line):
                    at &= (black if dot == "#" else white)[y + j] >> i
                if not at:
                    break
            while at:
                x = (at & -at).bit_length() - 1
                hits.append((x, digit))
                at &= at - 1
        parts: list[str] = []
        last, spans, commas = None, [], 0
        for x, digit in sorted(hits):
            if last is not None and x - last in (5, 7, 8):
                parts[-1] += digit
                commas |= 0b111 << last + 5 if x - last > 5 else 0
            else:
                parts.append(digit)
            last = x
            spans.append(x)
        ink = 0
        for row in black[y:y + tall]:
            ink |= row
        for x in spans:
            ink &= ~(0b11111 << x)
        near = 0
        for x in spans:                                 # 쉼표는 밑으로 처지고 두 점 너비 안에 있다
            near |= (0b11 << x + 5) | (0b11 << x >> 2)
        if parts and (shapes is _DIGITS or not ink & near & ~commas):
            out.append(parts)
    return out


_BIT = bytes(48 + (i & 1) for i in range(256))


def facts(img) -> tuple[str, int]:
    """(통행일시, 낸 금액). 공급가액과 부가세가 서로 맞아떨어질 때만 금액으로 친다."""
    when, paid = "", 0
    for parts in numbers(img):
        m = re.fullmatch(r"(20\d\d) (0[1-9]|1[0-2]) (0[1-9]|[12]\d|3[01]) ([01]\d|2[0-3]) ([0-5]\d)", " ".join(parts))
        if m:
            when = "{}년 {}월 {}일 {}:{}".format(*m.groups())
    for parts in numbers(img, _SMALL):
        if len(parts) == 2 and all(str(int(p)) == p for p in parts):
            supply, vat = map(int, parts)
            if supply >= 50 and _taxed(supply, vat):
                paid = supply + vat
    return when, paid


def _taxed(supply: int, vat: int) -> bool:
    return vat == 0 or abs(vat - supply / 10) <= 1


def money(text: str) -> list[int]:
    """글자 인식 결과에서 고른 금액 후보: '2,800원(카드)' 와 '공급가액 + 부가세'."""
    out = []
    flat = re.sub(r"[ \t]", "", text)
    m = re.search(r"(?<!\d)(\d{1,3}(?:[.,]?\d{3})+|\d{3,6})원?\(?카", flat)
    if m:
        out.append(int(re.sub(r"\D", "", m[1])))
    m = re.search(r"급가액[:;.]*(\d[\d,.]*)원", flat)
    v = re.search(r"가세[:;.]*(\d[\d,.]*)원", flat)
    if m and v:
        supply, vat = (int(re.sub(r"\D", "", x[1])) for x in (m, v))
        if _taxed(supply, vat):
            out.append(supply + vat)
    return [n for n in out if 100 <= n < 200_000 and n % 10 == 0]


ENTRY = re.compile(r"입구.{0,2}업소[:;.]*([가-힣]{2,7})")
EXIT = re.compile(r"(?:.*(?:공[사나]|도로|\)))?([가-힣]{2,7}?)[영명]업[소주조]")


def places(text: str) -> tuple[str, str]:
    """(입구, 출구) 영업소 이름."""
    lines = [re.sub(r"\s", "", line) for line in text.split("\n")]
    way_in = next((m[1] for line in lines if (m := ENTRY.search(line))), "")
    way_out = next((m[1] for line in lines if not line.startswith("입구") and (m := EXIT.match(line))), "")
    return way_in, way_out


def is_toll(text: str) -> bool:
    flat = re.sub(r"\s", "", text)
    return bool(re.search(r"하[이미]패스|도로공사|고속도로", flat)) and bool(re.search(r"[영명]업[소주조]|입구|통행", flat))


def read(img, ocr) -> str:
    """점 글꼴 영수증 하나. ocr(그림) 은 글자를 읽어 준다. 배율을 바꿔 여러 번 읽고 많이 나온 이름을 고른다."""
    from PIL import Image, ImageOps

    flat = img.point([0 if v < 60 else 255 for v in range(256)])
    texts, ins, outs, sums = [], Counter(), Counter(), Counter()
    when, paid = facts(img)
    for kx, ky in ((4, 4), (6, 5), (5, 3.5), (8, 5)):
        k = min(1, 3600 / (max(img.width * kx, img.height * ky)))
        big = flat.resize((round(img.width * kx * k), round(img.height * ky * k)), Image.LANCZOS)
        texts.append(ocr(ImageOps.expand(big, 40, 255)))
        if not is_toll(texts[0]):
            return texts[0]
        way_in, way_out = places(texts[-1])
        ins.update([way_in] if way_in else [])
        outs.update([way_out] if way_out else [])
        sums.update([paid] * 2 if paid else money(texts[-1]))
        if all(c and c.most_common(1)[0][1] > 1 for c in (ins, outs, sums)):
            break
    if not paid and sums and sums.most_common(1)[0][1] > 1:        # 두 번 넘게 같은 값으로 읽힌 것
        paid = sums.most_common(1)[0][0]
    way_in, way_out = (c.most_common(1)[0][0] if c else "" for c in (ins, outs))
    head = ["하이패스 통행료 영수증"]
    head += [f"입구영업소: {way_in}"] if way_in else []
    head += [f"출구영업소: {way_out}"] if way_out else []
    head += [f"통행일시 {when}"] if when else []
    head += [f"영수금액 {paid:,}원"] if paid else []
    # 정확히 읽은 것이 있으면 글자 인식이 틀리게 읽은 같은 줄은 뺀다
    rest = [line for line in texts[0].split("\n")
            if not (when and re.search(r"20\d\d|\d\s*시|월.*일", line)) and not (paid and re.search(r"원|급가|부가", line))]
    return "\n".join([*head, *rest])
