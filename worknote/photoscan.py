# SPDX-License-Identifier: AGPL-3.0-or-later
"""휴대전화로 찍은 문서 사진을 스캔한 것처럼 보정한다. 인터넷 없이 Pillow 만 쓴다 (exe 에 numpy·OpenCV 는 넣지 않는다).

1. 사진에서 종이의 네 모서리를 찾아 비스듬히 찍힌 것을 반듯하게 편다. 확실하지 않으면 자르지 않고 사진 전체를 쓴다.
2. 모서리를 찾지 못한 사진은 글줄을 보고 조금 기운 것만 바로 세운다.
3. 종이 바탕의 밝기를 자리마다 어림해 나눠, 그늘과 누런 기운을 걷어 내고 바탕을 희게 만든다.
4. 컬러·흑백(회색조)·글자만 또렷하게(검정과 하양) 가운데 고른 것으로 마무리한다.

doctools 가 따로 띄운 프로세스에서 work 와 bind 를 부르고, 모서리 고르기 창은 작은 그림으로 look 을 부른다.
"""

from __future__ import annotations

import base64
import io
import math
import os
from pathlib import Path

from .bindpdf import A4, IMAGES, _pictures

EXTS = (*IMAGES, ".webp")
MODES = ("color", "gray", "bw")
OUTPUTS = ("pdf", "each", "image")          # PDF 하나로 · 사진마다 PDF · 그림 파일
LONG_SIDE = 3508                            # A4 를 300dpi 로 스캔한 긴 변
FIND_SIDE = 400                             # 모서리를 찾을 때 줄여 보는 크기
WHOLE = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]


# ---------------------------------------------------------------- 종이 모서리 찾기

def _spread(img, size: int, bright: bool):
    """밝은 곳(bright) 또는 어두운 곳을 size 픽셀만큼 넓힌다."""
    from PIL import ImageFilter

    for _ in range(max(1, size // 2)):
        img = img.filter(ImageFilter.MaxFilter(5) if bright else ImageFilter.MinFilter(5))
    return img


def _blobs(mask: bytes, w: int, h: int, least: int):
    """켜진 점이 이어진 덩어리마다 (안쪽 구멍을 메운 넓이, 줄마다 [왼쪽 끝, 오른쪽 끝])."""
    seen = bytearray(mask)                      # 켜진 점 = 1. 본 점은 0 으로 지운다
    for start in range(w * h):
        if not seen[start]:
            continue
        seen[start] = 0
        stack, count, rows = [start], 0, {}
        while stack:
            p = stack.pop()
            y, x = divmod(p, w)
            count += 1
            r = rows.get(y)
            if r is None:
                rows[y] = [x, x]
            elif x < r[0]:
                r[0] = x
            elif x > r[1]:
                r[1] = x
            if x and seen[p - 1]:
                seen[p - 1] = 0
                stack.append(p - 1)
            if x < w - 1 and seen[p + 1]:
                seen[p + 1] = 0
                stack.append(p + 1)
            if y and seen[p - w]:
                seen[p - w] = 0
                stack.append(p - w)
            if y < h - 1 and seen[p + w]:
                seen[p + w] = 0
                stack.append(p + w)
        if count >= least:
            yield sum(b - a + 1 for a, b in rows.values()), rows


def _cross(o, a, b) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _hull(points: list[tuple]) -> list[tuple]:
    """볼록 껍질 (화면에서 시계 방향)."""
    points = sorted(set(points))
    out: list[tuple] = []
    for turn in (points, points[::-1]):
        part: list[tuple] = []
        for p in turn:
            while len(part) > 1 and _cross(part[-2], part[-1], p) <= 0:
                part.pop()
            part.append(p)
        out += part[:-1]
    return out


def _area(q) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(q, [*q[1:], q[0]]))) / 2


def _four(hull: list[tuple]) -> list[tuple] | None:
    """껍질을 네 점으로. 빼도 넓이가 가장 적게 줄어드는 점부터 뺀다."""
    pts = list(hull)
    while len(pts) > 4:
        n = len(pts)
        pts.pop(min(range(n), key=lambda i: abs(_cross(pts[i - 1], pts[i], pts[(i + 1) % n]))))
    return pts if len(pts) == 4 else None


def _line(points):
    """점들에 맞춘 곧은 줄 (지나는 점, 방향)."""
    n = len(points)
    mx, my = sum(p[0] for p in points) / n, sum(p[1] for p in points) / n
    sxx = sum((p[0] - mx) ** 2 for p in points)
    syy = sum((p[1] - my) ** 2 for p in points)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in points)
    t = 0.5 * math.atan2(2 * sxy, sxx - syy)
    return (mx, my), (math.cos(t), math.sin(t))


def _refine(quad, border):
    """모서리가 접히거나 둥글어도 맞도록, 네 변의 가운데 부분에 곧은 줄을 맞춰 만나는 점을 모서리로 삼는다."""
    lines = []
    for a, b in zip(quad, [*quad[1:], quad[0]]):
        length = math.dist(a, b)
        if length < 8:
            return quad
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        near = []
        for p in border:
            dx, dy = p[0] - a[0], p[1] - a[1]
            if 0.1 * length < dx * ux + dy * uy < 0.9 * length and abs(dy * ux - dx * uy) < max(3, length * 0.02):
                near.append(p)
        lines.append(_line(near) if len(near) >= 8 else (a, (ux, uy)))
    out = []
    for i, old in enumerate(quad):
        (px, py), (dx, dy) = lines[i - 1]
        (qx, qy), (ex, ey) = lines[i]
        det = dx * ey - dy * ex
        if abs(det) < 0.2:
            return quad
        t = ((qx - px) * ey - (qy - py) * ex) / det
        new = (px + t * dx, py + t * dy)
        out.append(new if math.dist(new, old) < 0.12 * FIND_SIDE else old)
    return out


def order(quad) -> list:
    """왼쪽 위부터 시계 방향으로."""
    cx, cy = sum(p[0] for p in quad) / 4, sum(p[1] for p in quad) / 4
    q = sorted(quad, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
    first = min(range(4), key=lambda i: q[i][0] + q[i][1])
    return q[first:] + q[:first]


def _square(q) -> bool:
    """네 모서리가 모두 직각에 가까운지 (비스듬히 찍은 종이도 이 안에 든다)."""
    for i in range(4):
        a, o, b = q[i - 1], q[i], q[(i + 1) % 4]
        if _cross(a, o, b) <= 0:
            return False
        va, vb = (a[0] - o[0], a[1] - o[1]), (b[0] - o[0], b[1] - o[1])
        size = math.hypot(*va) * math.hypot(*vb)
        if not size or abs(va[0] * vb[0] + va[1] * vb[1]) / size > 0.5:          # 60~120도
            return False
    return True


def _edges_clear(q, px, w: int, h: int) -> bool:
    """네 변마다 안쪽이 바깥쪽보다 뚜렷이 밝은지. 사진 밖으로 나간 변은 보지 않는다."""
    cx, cy = sum(p[0] for p in q) / 4, sum(p[1] for p in q) / 4
    seen = 0
    for a, b in zip(q, [*q[1:], q[0]]):
        length = math.dist(a, b)
        nx, ny = (b[1] - a[1]) / length, -(b[0] - a[0]) / length
        if (cx - a[0]) * nx + (cy - a[1]) * ny > 0:
            nx, ny = -nx, -ny                   # 바깥쪽
        good = tried = 0
        for i in range(2, 39):
            x, y = a[0] + (b[0] - a[0]) * i / 40, a[1] + (b[1] - a[1]) * i / 40
            ox, oy, ix, iy = round(x + nx * 5), round(y + ny * 5), round(x - nx * 5), round(y - ny * 5)
            if not (0 <= ox < w and 0 <= oy < h and 0 <= ix < w and 0 <= iy < h):
                continue
            tried += 1
            good += px[ix, iy] - px[ox, oy] >= 14
        if tried >= 12:
            if good < tried * 0.75:
                return False
            seen += 1
    return seen >= 2


def _edge_near(q, px, w: int, h: int) -> float:
    """변이 꺾인 종이가 얼마나 뚜렷한지 (0~60). 변마다 가까이에서 안쪽이 바깥쪽보다 가장 밝은 곳을 본다. 흐린 변이 있으면 0."""
    cx, cy = sum(p[0] for p in q) / 4, sum(p[1] for p in q) / 4
    sides = []
    for a, b in zip(q, [*q[1:], q[0]]):
        length = math.dist(a, b)
        nx, ny = (b[1] - a[1]) / length, -(b[0] - a[0]) / length
        if (cx - a[0]) * nx + (cy - a[1]) * ny > 0:
            nx, ny = -nx, -ny
        drops = []
        for i in range(2, 39):
            x, y = a[0] + (b[0] - a[0]) * i / 40, a[1] + (b[1] - a[1]) * i / 40
            best = None
            for s in range(-10, 11, 2):
                ox, oy, ix, iy = round(x + nx * (s + 4)), round(y + ny * (s + 4)), round(x + nx * (s - 4)), round(y + ny * (s - 4))
                if 0 <= ox < w and 0 <= oy < h and 0 <= ix < w and 0 <= iy < h:
                    best = max(best or 0, px[ix, iy] - px[ox, oy])
            if best is not None:
                drops.append(min(60, best))
        if len(drops) >= 12:
            if sum(d >= 14 for d in drops) < len(drops) * 0.7:
                return 0.0
            sides.append(sum(drops) / len(drops))
    return sum(sides) / len(sides) if len(sides) >= 2 else 0.0


def find_corners(img, loose: bool = False) -> list[list[float]] | None:
    """종이의 네 모서리 (왼쪽 위부터 시계 방향, 폭·높이에 대한 비율). 확실하지 않으면 None.

    밝기를 여러 단계로 끊어 보며 네모난 덩어리를 찾고, 맞는 것 가운데 가장 큰 것을 고른다.
    종이에 그늘이 졌을 때 밝은 절반만 잘라 내지 않기 위해서다. loose 는 접혀서 가장자리가 꺾인 종이까지 받아들인다.
    """
    from PIL import ImageChops, ImageFilter

    small = img.convert("RGB")
    small.thumbnail((FIND_SIDE, FIND_SIDE))
    r, g, b = small.split()
    white = ImageChops.darker(ImageChops.darker(r, g), b)       # 색이 있는 책상은 어둡게, 흰 종이만 밝게
    white = _spread(_spread(white, 6, True), 6, False).filter(ImageFilter.GaussianBlur(1))      # 글자를 메운다
    w, h = white.size
    if min(w, h) < 40:
        return None
    total, px = w * h, white.load()
    ranked = sorted(white.tobytes())
    low, high = ranked[total // 50], ranked[total - 1 - total // 50]
    if high - low < 30:
        return None
    best, best_area = None, 0.0
    for step in range(1, 12):
        cut = low + (high - low) * step / 12
        mask = white.point([0 if v < cut else 1 for v in range(256)]).tobytes()
        for area, rows in _blobs(mask, w, h, int(total * 0.12)):
            border = [(a, y) for y, (a, _) in rows.items()] + [(b, y) for y, (_, b) in rows.items()]
            columns: dict[int, list[int]] = {}
            for y, (a, b) in rows.items():      # 위아래 변은 세로로 훑어야 고르게 잡힌다
                for x in range(a, b + 1):
                    c = columns.get(x)
                    if c is None:
                        columns[x] = [y, y]
                    else:
                        c[0], c[1] = min(c[0], y), max(c[1], y)
            border += [(x, a) for x, (a, _) in columns.items()] + [(x, b) for x, (_, b) in columns.items()]
            quad = _four(_hull(border))
            if not quad:
                continue
            quad = order(_refine(quad, border))
            size = _area(quad)
            if (size <= best_area and not loose) or not 0.15 * total < size < 0.97 * total or not _square(quad):
                continue
            if not (0.82 if loose else 0.9) < area / size < (1.15 if loose else 1.08) or not (loose or _edges_clear(quad, px, w, h)):
                continue
            if loose:                           # 변이 꺾인 만큼 덜 엄하게 보므로, 큰 것보다 뚜렷한 것을 고른다
                size = _edge_near(quad, px, w, h) * size ** 0.4
                if size <= best_area:
                    continue
            best, best_area = quad, size
    if best is None:
        return None
    # 책상이 실처럼 남지 않게 아주 조금 안쪽으로
    cx, cy = sum(p[0] for p in best) / 4, sum(p[1] for p in best) / 4
    out = []
    for x, y in best:
        x, y = (x + 0.5 + (cx - x) * 0.012) / w, (y + 0.5 + (cy - y) * 0.012) / h
        out.append([min(1.0, max(0.0, x)), min(1.0, max(0.0, y))])
    return out


def check_corners(value) -> list[list[float]] | None:
    """화면에서 고른 모서리. 없으면 None, 네모가 되지 않으면 ValueError."""
    if not value:
        return None
    try:
        q = [[float(x), float(y)] for x, y in value]
    except (TypeError, ValueError):
        raise ValueError("모서리 자리가 잘못됐습니다.") from None
    if len(q) != 4 or not all(math.isfinite(v) and -0.001 <= v <= 1.001 for p in q for v in p):
        raise ValueError("모서리 자리가 잘못됐습니다.")
    q = [[min(1.0, max(0.0, v)) for v in p] for p in q]
    if _area(q) < 0.002 or any(_cross(q[i - 1], q[i], q[(i + 1) % 4]) <= 0 for i in range(4)):
        raise ValueError("네 모서리가 서로 엇갈렸습니다. 종이의 모서리에 맞춰 주세요.")
    return q


# ---------------------------------------------------------------- 펴기와 바로 세우기

def _solve(rows: list[list[float]]) -> list[float]:
    """연립 일차방정식 (가우스 소거)."""
    n = len(rows)
    for i in range(n):
        p = max(range(i, n), key=lambda k: abs(rows[k][i]))
        rows[i], rows[p] = rows[p], rows[i]
        head = rows[i][i]
        rows[i] = [v / head for v in rows[i]]
        for k in range(n):
            if k != i and rows[k][i]:
                m = rows[k][i]
                rows[k] = [a - m * b for a, b in zip(rows[k], rows[i])]
    return [r[n] for r in rows]


def straighten(img, corners):
    """네 모서리 안쪽을 반듯한 네모로 편다."""
    from PIL import Image

    q = [(x * img.width, y * img.height) for x, y in corners]
    w = (math.dist(q[0], q[1]) + math.dist(q[3], q[2])) / 2
    h = (math.dist(q[0], q[3]) + math.dist(q[1], q[2])) / 2
    ratio = A4[1] / A4[0]
    # 비스듬히 찍을수록(마주 보는 변의 길이가 다를수록) 비율이 어긋난다. 그만큼 너그럽게 A4 로 본다
    sides = [math.dist(q[i], q[(i + 1) % 4]) for i in range(4)]
    slant = 1 - min(min(a, b) / max(a, b, 1) for a, b in (sides[::2], sides[1::2]))
    if abs(max(w, h) / max(min(w, h), 1) / ratio - 1) < 0.05 + min(0.12, slant):
        if h >= w:
            h = w * ratio
        else:
            w = h * ratio
    k = min(1.0, LONG_SIDE / max(w, h))
    w, h = max(16, round(w * k)), max(16, round(h * k))
    rows = []
    for (u, v), (x, y) in zip(((0, 0), (w, 0), (w, h), (0, h)), q):
        rows.append([u, v, 1, 0, 0, 0, -u * x, -v * x, x])
        rows.append([0, 0, 0, u, v, 1, -u * y, -v * y, y])
    return img.transform((w, h), Image.Transform.PERSPECTIVE, _solve(rows), Image.Resampling.BICUBIC)


def tilt(gray) -> float:
    """바탕을 희게 만든 그림에서 글줄이 기운 각도. 글줄이 뚜렷하지 않으면 0."""
    from PIL import Image, ImageOps

    small = gray.copy()
    small.thumbnail((900, 900))
    ink = ImageOps.invert(small).point([0 if v < 70 else 255 for v in range(256)])

    def score(angle: float) -> float:
        # 가로로 뭉갠 줄마다의 진하기. 글줄과 나란해지면 이웃한 줄끼리 차이가 커진다
        turned = ink.rotate(angle, Image.Resampling.BILINEAR) if angle else ink
        rows = turned.convert("F").resize((1, ink.height), Image.Resampling.BOX).get_flattened_data()
        return sum((a - b) ** 2 for a, b in zip(rows, rows[1:]))

    flat = score(0)
    best = max(range(-8, 9), key=score)
    best = max((best + n / 4 for n in range(-4, 5)), key=score)
    if abs(best) < 0.25 or abs(best) > 8 or score(best) < 1.2 * max(flat, 1.0):
        return 0.0
    return float(best)


# ---------------------------------------------------------------- 바탕을 희게

def _bridge(back, known: list[bool]):
    """모르는 자리를 가까운 아는 자리의 평균으로 메운다. 가까이에 없으면 점점 넓게 본다."""
    from PIL import Image

    size, values = back.size, list(back.tobytes())
    mask, light = Image.new("F", size), Image.new("F", size)
    mask.putdata([float(k) for k in known])
    light.putdata([float(v) if k else 0.0 for v, k in zip(values, known)])
    left = [i for i, k in enumerate(known) if not k]
    for step in (4, 8, 16, 32, 64, 128, 256):
        if not left:
            break
        less = (max(1, size[0] // step), max(1, size[1] // step))
        m, v = (list(p.resize(less, Image.Resampling.BOX).resize(size, Image.Resampling.BILINEAR).get_flattened_data()) for p in (mask, light))
        rest = []
        for i in left:
            if m[i] > 0.15:
                values[i] = min(255, max(1, round(v[i] / m[i])))
            else:
                rest.append(i)
        left = rest
    return Image.frombytes("L", size, bytes(values))


def whiten(img):
    """그늘과 누런 기운을 걷어 낸다. RGB 를 받아 RGB 를 돌려준다."""
    from PIL import Image, ImageFilter, ImageMath

    gray = img.convert("L")
    small = gray.copy()
    small.thumbnail((200, 200), Image.Resampling.BOX)
    # 어두운 글자와 작은 그림을 메워 종이만 남긴다. 넓힌 만큼 되돌려야 그늘의 경계가 번지지 않는다
    reach = max(6, max(small.size) // 7)
    pad = Image.new("L", (small.width + 2 * reach, small.height + 2 * reach), 0)
    pad.paste(small, (reach, reach))
    back = _spread(pad, reach // 2, True)
    # 가장자리 밖은 비어 있으므로, 줄일 때 안쪽 값이 깎이지 않게 밝은 값으로 둘러싼다
    inner = back.crop((reach, reach, reach + small.width, reach + small.height))
    pad = Image.new("L", back.size, 255)
    pad.paste(inner, (reach, reach))
    back = _spread(pad, reach // 2, False).crop((reach, reach, reach + small.width, reach + small.height))
    ranked = sorted(back.tobytes())
    paper = max(1, ranked[len(ranked) * 9 // 10])
    floor = max(1, round(paper * 0.42))         # 이보다 어두우면 그늘이 아니라 어두운 그림으로 본다
    back = back.point([max(v, floor) for v in range(256)]).filter(ImageFilter.GaussianBlur(2))

    # 종이의 색: 바탕만큼 밝은 점들의 가운데 색
    tiny = img.resize(small.size, Image.Resampling.BOX)
    ground = [c for c, v, b in zip(tiny.get_flattened_data(), small.tobytes(), back.tobytes()) if v >= b * 0.93]
    if ground:
        tint = [max(1, sorted(c[i] for c in ground)[len(ground) // 2]) for i in range(3)]
    else:
        tint = [1, 1, 1]
    level = max(1.0, 0.299 * tint[0] + 0.587 * tint[1] + 0.114 * tint[2])
    # 색이 든 큰 상자나 그림은 종이가 아니다. 그 자리의 밝기는 둘레의 종이에서 이어 온다 (색이 날아가지 않게)
    known = []
    for c in tiny.get_flattened_data():
        part = [v / t for v, t in zip(c, tint)]
        known.append(max(part) - min(part) < 0.2 * max(part))
    if 0.2 < sum(known) / len(known) < 1:
        back = _bridge(back, known).filter(ImageFilter.GaussianBlur(1))
    back = back.resize(img.size, Image.Resampling.BICUBIC)
    out = []
    for band, c in zip(img.split(), tint):
        gain = round(255 * 256 * min(1.8, max(0.6, level / c)))
        out.append(ImageMath.lambda_eval(lambda a, gain=gain: a["convert"](a["im"] * gain / (a["back"] * 256 + 1), "L"), im=band, back=back))
    return Image.merge("RGB", out)


def _levels(black: int, white: int) -> list[int]:
    return [min(255, max(0, round((v - black) * 255 / (white - black)))) for v in range(256)]


def finish(img, mode: str):
    """바탕을 희게 만든 그림을 고른 모양으로."""
    from PIL import Image, ImageFilter

    if mode == "bw":
        gray = img.convert("L")
        if max(gray.size) < 2400:               # 글자 가장자리가 계단처럼 보이지 않게 키워서 나눈다
            k = min(2.0, 2400 / max(gray.size))
            gray = gray.resize((round(gray.width * k), round(gray.height * k)), Image.Resampling.LANCZOS)
        gray = gray.filter(ImageFilter.UnsharpMask(2, 120, 2))
        return gray.point([0 if v < 178 else 255 for v in range(256)]).convert("1", dither=Image.Dither.NONE)
    if mode == "gray":
        img = img.convert("L")
    img = img.point(_levels(28, 232) * len(img.getbands()))
    return img.filter(ImageFilter.UnsharpMask(1.6, 70, 3))


def _plain(img):
    """투명한 곳은 흰 바탕에 놓은 RGB."""
    from PIL import Image

    if img.mode in ("RGBA", "LA", "PA", "P") or "transparency" in img.info:
        img = img.convert("RGBA")
        return Image.alpha_composite(Image.new("RGBA", img.size, "white"), img).convert("RGB")
    return img.convert("RGB")


def enhance(img, corners=None, crop: bool = True, mode: str = "color", turn: int = 0):
    """사진 하나를 보정한다. corners 가 없으면 crop 일 때 스스로 찾는다. (그림, 쓴 모서리 또는 None)"""
    from PIL import Image

    img = _plain(img)
    quad = corners or (find_corners(img) if crop else None)
    if quad and all(math.dist(a, b) < 0.005 for a, b in zip(quad, WHOLE)):
        quad = None
    if quad:
        img = straighten(img, quad)
    elif max(img.size) > LONG_SIDE:
        img.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.LANCZOS)
    img = whiten(img)
    if not quad:
        angle = tilt(img.convert("L"))
        if angle:
            img = img.rotate(angle, Image.Resampling.BICUBIC, expand=True, fillcolor="white")
    if turn % 360:
        img = img.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[turn % 360])
    return finish(img, mode), quad


# ---------------------------------------------------------------- 파일로

def _open(data: bytes):
    from PIL import Image

    img = Image.open(io.BytesIO(data))
    img.load()
    return img


def _frames(path: str):
    if not os.path.isfile(path):
        raise ValueError("파일을 찾을 수 없습니다. 옮기거나 지운 것 같습니다.")
    try:
        for data, _, _ in _pictures(path):
            yield _open(data)
    except Exception as e:                      # noqa: BLE001 — 깨진 그림은 종류마다 다른 오류를 낸다
        if type(e).__name__ == "DecompressionBombError":
            raise ValueError("사진이 너무 큽니다. 크기를 줄여 다시 넣어 주세요.") from None
        raise ValueError(f"사진을 읽을 수 없습니다. 파일이 망가졌을 수 있습니다. ({type(e).__name__})") from None


def work(path: str, options: dict, folder: str) -> dict:
    """파일 하나의 장면마다 보정한 그림을 folder 에 적는다. 모서리와 돌리기는 화면에서 고른 것."""
    mode = options.get("mode") if options.get("mode") in MODES else "color"
    corners, turn = check_corners(options.get("corners")), int(options.get("turn") or 0) // 90 * 90
    files, cropped = [], 0
    for n, img in enumerate(_frames(path)):     # 고른 모서리는 첫 장면의 것
        made, quad = enhance(img, corners if n == 0 else None, options.get("crop", True) is not False, mode, turn)
        dest = Path(folder) / f"{n + 1:04}{'.png' if mode == 'bw' else '.jpg'}"
        dpi = max(72, round(max(made.size) / (A4[1] / 72)))     # 긴 변을 A4 에 맞춘 해상도
        if mode == "bw":
            made.save(dest, "PNG", optimize=True, dpi=(dpi, dpi))
        else:
            made.save(dest, "JPEG", quality=88, optimize=True, dpi=(dpi, dpi))
        files.append(str(dest))
        cropped += quad is not None
    if not files:
        raise ValueError("그림이 들어 있지 않은 파일입니다.")
    return {"files": files, "pages": len(files), "cropped": cropped}


def bind(files: list[str], dest: str) -> int:
    """보정한 그림들을 A4 쪽마다 하나씩 앉힌 PDF 로."""
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    with pymupdf.open() as doc:
        for path in files:
            pix = _open(Path(path).read_bytes())
            size = A4 if pix.height >= pix.width else A4[::-1]
            k = min(size[0] / pix.width, size[1] / pix.height)
            w, h = pix.width * k, pix.height * k
            x, y = (size[0] - w) / 2, (size[1] - h) / 2
            doc.new_page(width=size[0], height=size[1]).insert_image((x, y, x + w, y + h), filename=path)
        doc.save(dest, garbage=3, deflate=True)
        return doc.page_count


def look(path: str, corners=None, crop: bool = True, mode: str = "color", turn: int = 0) -> dict:
    """모서리 고르기 창에 보여 줄 원본(첫 장면)과 보정한 모습. 빨리 보이도록 작은 그림으로 만든다."""
    from PIL import Image

    given = check_corners(corners)
    img = None
    for img in _frames(path):
        break
    if img is None:
        raise ValueError("그림이 들어 있지 않은 파일입니다.")
    img = _plain(img)
    img.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
    quad = given or (find_corners(img) if crop else None)
    after, _ = enhance(img, quad or WHOLE, crop, mode if mode in MODES else "color", int(turn) // 90 * 90)

    def url(picture) -> str:
        out = io.BytesIO()
        picture.convert("RGB").save(out, "JPEG", quality=85)
        return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")

    return {"before": url(img), "after": url(after), "ratio": img.height / img.width, "corners": quad or WHOLE, "found": bool(quad)}
