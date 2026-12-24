# SPDX-License-Identifier: AGPL-3.0-or-later
"""접혔던 종이를 찍은 사진 펴기. 인터넷 없이 Pillow 만 쓴다.

접힌 선으로 나뉜 면은 저마다 평평하다고 보고, 면마다 따로 반듯하게 펴서 이어 붙인다. 이웃한 두 면이 맞닿는 선에서는
두 면의 자리를 똑같이 맞춰 글줄이 어긋나지 않게 한다. 구겨지거나 둥글게 휜 종이는 다루지 않는다.

자리(points)는 접힌 선과 가장자리가 만나는 점들이다. 왼쪽 위부터 한 줄씩, (면의 줄 수 + 1) × (칸 수 + 1) 개.
"""

from __future__ import annotations

import math

from . import photoscan
from .bindpdf import A4

MOST = 4                                    # 한 방향으로 가장 많은 면
CELLS = 12                                  # 면 하나를 잘게 나누는 수
FRAME, MARGIN = 260, 34                     # 접힌 선을 찾을 때 펴 놓고 보는 그림의 긴 변과 둘레


def _homography(src, dst) -> list[float]:
    """src 네 점을 dst 네 점으로 옮기는 식."""
    rows = []
    for (u, v), (x, y) in zip(src, dst):
        rows.append([u, v, 1, 0, 0, 0, -u * x, -v * x, x])
        rows.append([0, 0, 0, u, v, 1, -u * y, -v * y, y])
    return photoscan._solve(rows)


def _at(m, u: float, v: float) -> tuple[float, float]:
    d = m[6] * u + m[7] * v + 1
    return (m[0] * u + m[1] * v + m[2]) / d, (m[3] * u + m[4] * v + m[5]) / d


def check(fold, points) -> tuple[int, int, list]:
    """화면에서 고른 접힌 모양과 점들. 면이 뒤집히거나 겹치면 ValueError."""
    try:
        rows, cols = (int(v) for v in fold)
        p = [(float(x), float(y)) for x, y in points]
    except (TypeError, ValueError):
        raise ValueError("접힌 자리가 잘못됐습니다.") from None
    if not (1 <= rows <= MOST and 1 <= cols <= MOST) or len(p) != (rows + 1) * (cols + 1) or not all(math.isfinite(v) and -0.001 <= v <= 1.001 for q in p for v in q):
        raise ValueError("접힌 자리가 잘못됐습니다.")
    p = [(min(1.0, max(0.0, x)), min(1.0, max(0.0, y))) for x, y in p]
    for q in _panels(rows, cols, p):
        if photoscan._area(q) < 0.0005 or any(photoscan._cross(q[i - 1], q[i], q[(i + 1) % 4]) <= 0 for i in range(4)):
            raise ValueError("점들이 서로 엇갈렸습니다. 접힌 선과 가장자리가 만나는 곳에 맞춰 주세요.")
    return rows, cols, p


def _panels(rows: int, cols: int, p: list) -> list:
    n = cols + 1
    return [[p[r * n + c], p[r * n + c + 1], p[(r + 1) * n + c + 1], p[(r + 1) * n + c]] for r in range(rows) for c in range(cols)]


# ---------------------------------------------------------------- 펴기

def flatten(img, rows: int, cols: int, points: list, even: bool = True, crease: bool = True):
    """면마다 반듯하게 펴서 한 장으로 잇는다. even 이면 면의 크기가 모두 같다고 본다 (같은 간격으로 접은 종이)."""
    from PIL import Image

    p = [(x * img.width, y * img.height) for x, y in points]
    n = cols + 1
    wide = [sum(math.dist(p[r * n + c], p[r * n + c + 1]) for r in range(rows + 1)) / (rows + 1) for c in range(cols)]
    tall = [sum(math.dist(p[r * n + c], p[(r + 1) * n + c]) for c in range(n)) / n for r in range(rows)]
    # 기운 면은 짧게 찍힌다. 같은 간격으로 접었다면 본디 길이는 보이는 합과 (가장 긴 면 × 면 수) 사이에 있다
    w, h = sum(wide), sum(tall)
    w2, h2 = (max(wide) * cols, max(tall) * rows) if even else (w, h)
    # 모든 면이 똑같이 기울면 견줄 것이 없으므로, 접은 방향으로는 조금 더 길었을 수 있다고 본다
    w2, h2 = w2 * (1.1 if cols > 1 else 1), h2 * (1.1 if rows > 1 else 1)
    ratio = A4[1] / A4[0]
    if h2 >= w2:
        w, h = _snap(w, w2, h, h2, ratio)
    else:
        h, w = _snap(h, h2, w, w2, ratio)
    k = min(1.0, photoscan.LONG_SIDE / max(w, h))
    w, h = max(16 * cols, round(w * k)), max(16 * rows, round(h * k))
    xs = _marks(w, [1.0] * cols if even else wide)
    ys = _marks(h, [1.0] * rows if even else tall)

    # 면마다 식을 세우고, 맞닿는 선에서는 두 면의 가운데로 모은다. 모은 만큼은 면 안쪽으로 갈수록 줄여 준다
    maps = [_homography([(0, 0), (1, 0), (1, 1), (0, 1)], q) for q in _panels(rows, cols, p)]

    def pull(r, c, r2, c2, a, b):               # (r, c) 면의 가장자리 점 a 를 이웃 면의 점 b 와 맞추는 데 옮길 거리
        if not (0 <= r2 < rows and 0 <= c2 < cols):
            return 0.0, 0.0
        x, y = _at(maps[r * cols + c], *a)
        x2, y2 = _at(maps[r2 * cols + c2], *b)
        return (x2 - x) / 2, (y2 - y) / 2

    mesh = []
    for r in range(rows):
        for c in range(cols):
            m = maps[r * cols + c]
            ticks = [i / CELLS for i in range(CELLS + 1)]
            top = [pull(r, c, r - 1, c, (t, 0), (t, 1)) for t in ticks]
            low = [pull(r, c, r + 1, c, (t, 1), (t, 0)) for t in ticks]
            left = [pull(r, c, r, c - 1, (0, t), (1, t)) for t in ticks]
            right = [pull(r, c, r, c + 1, (1, t), (0, t)) for t in ticks]
            xt = [xs[c] + round((xs[c + 1] - xs[c]) * t) for t in ticks]
            yt = [ys[r] + round((ys[r + 1] - ys[r]) * t) for t in ticks]
            spot = []
            for j in range(CELLS + 1):
                v, row = (yt[j] - ys[r]) / (ys[r + 1] - ys[r]), []
                for i in range(CELLS + 1):
                    u = (xt[i] - xs[c]) / (xs[c + 1] - xs[c])
                    x, y = _at(m, u, v)
                    row.append(tuple(a + top[i][k] * (1 - v) + low[i][k] * v + left[j][k] * (1 - u) + right[j][k] * u for k, a in enumerate((x, y))))
                spot.append(row)
            for j in range(CELLS):
                for i in range(CELLS):
                    if xt[i + 1] > xt[i] and yt[j + 1] > yt[j]:
                        mesh.append(((xt[i], yt[j], xt[i + 1], yt[j + 1]), (*spot[j][i], *spot[j + 1][i], *spot[j + 1][i + 1], *spot[j][i + 1])))
    out = img.transform((w, h), Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)
    if crease:
        for y in ys[1:-1]:
            out = _iron(out, y)
        if cols > 1:
            out = out.transpose(Image.Transpose.TRANSPOSE)
            for x in xs[1:-1]:
                out = _iron(out, x)
            out = out.transpose(Image.Transpose.TRANSPOSE)
    return out


def _snap(short: float, short2: float, long: float, long2: float, ratio: float) -> tuple[float, float]:
    """폭과 높이가 있을 만한 범위에 A4 가 들면 A4 로, 아니면 범위의 가운데로."""
    low, high = long / short2 / ratio, long2 / short / ratio
    s, g = (short + short2) / 2, (long + long2) / 2
    if low < 1.09 and high > 0.91:
        return (s, s * ratio) if s * ratio >= g else (g / ratio, g)
    return s, g


def _marks(size: int, parts: list[float]) -> list[int]:
    total, out, at = sum(parts), [0], 0.0
    for v in parts:
        at += v
        out.append(round(size * at / total))
    return out


def _iron(img, y0: int):
    """가로로 난 접힌 자국을 지운다. 자국 둘레의 종이 밝기를 자국 위아래의 밝기로 맞춘다. 글자의 진하기는 그대로 남는다."""
    from PIL import Image, ImageFilter, ImageMath

    reach = max(4, round(max(img.size) * 0.014))
    top, low = y0 - reach, y0 + reach
    if top < 0 or low > img.height:
        return img
    strip = img.crop((0, top, img.width, low))
    gray, high = strip.convert("L"), 2 * reach
    data, block = gray.tobytes(), max(12, round(max(img.size) * 0.03))
    n = max(1, round(img.width / block))
    paper = []                                  # 줄마다 · 토막마다 종이의 밝기 (글자보다 밝은 쪽)
    for y in range(high):
        line = data[y * img.width:(y + 1) * img.width]
        row = []
        for i in range(n):
            part = sorted(line[img.width * i // n:img.width * (i + 1) // n])
            row.append(part[len(part) * 4 // 5])
        paper.append(row)
    edge = max(1, reach // 4)
    gain = Image.new("F", (n, high), 1.0)
    px = gain.load()
    for i in range(n):
        a, b = (sorted(paper[y][i] for y in span)[edge // 2] for span in (range(edge), range(high - edge, high)))
        if min(a, b) < 40 or min(a, b) < 0.6 * max(a, b):       # 색 상자의 끝이 걸렸다. 그늘이 아니다
            continue
        for y in range(high):
            want, have = a + (b - a) * y / (high - 1), paper[y][i]
            if have > 0.5 * want:               # 이보다 어두우면 자국이 아니라 표의 줄이나 글자다
                px[i, y] = min(2.0, max(0.6, want / have))
    gain = gain.resize((img.width, high), Image.Resampling.BILINEAR)
    # 자국이 아닌 곳은 건드리지 않게 위아래 끝으로 갈수록 풀어 준다
    fade = Image.new("F", (1, high))
    fade.putdata([min(1.0, min(y, high - 1 - y) / max(1, edge)) for y in range(high)])
    fade = fade.resize(strip.size)
    bands = strip.split()
    made = [ImageMath.lambda_eval(lambda a: a["convert"](a["min"](a["im"] * (1 + (a["gain"] - 1) * a["fade"]) + 0.5, 255), "L"), im=b, gain=gain, fade=fade) for b in bands[:3]]
    img = img.copy()
    img.paste(Image.merge(strip.mode, (*made, *bands[3:])), (0, top))
    return img


# ---------------------------------------------------------------- 접힌 자리 찾기

def _fit(points: list, least: int):
    """동떨어진 점을 버려 가며 맞춘 곧은 줄 (지나는 점, 방향)."""
    pts = points
    for _ in range(6):
        if len(pts) < least:
            return None
        (mx, my), (dx, dy) = photoscan._line(pts)
        off = [abs((x - mx) * dy - (y - my) * dx) for x, y in pts]
        limit = max(1.2, 2.2 * sorted(off)[len(off) // 2])
        keep = [q for q, d in zip(pts, off) if d <= limit]
        if len(keep) == len(pts):
            break
        pts = keep
    return photoscan._line(pts)


def _meet(one, two):
    (px, py), (dx, dy) = one
    (qx, qy), (ex, ey) = two
    det = dx * ey - dy * ex
    if abs(det) < 0.3:
        return None
    t = ((qx - px) * ey - (qy - py) * ex) / det
    return px + t * dx, py + t * dy


def _through(a, b):
    d = math.dist(a, b) or 1.0
    return a, ((b[0] - a[0]) / d, (b[1] - a[1]) / d)


class _View:
    """펴 놓은 작은 그림에서 가로 방향의 선을 본다. 세로 선은 그림을 눕혀서 본다."""

    def __init__(self, img):
        self.w, self.h = img.size
        self.px = img.load()
        flat = img.tobytes()
        w, h = self.w, self.h
        self.step = [[0.0] * w for _ in range(h)]       # 그 자리 위아래의 밝기 차이
        for x in range(w):
            col = flat[x::w]
            total = [0]
            for v in col:
                total.append(total[-1] + v)
            for y in range(5, h - 5):
                self.step[y][x] = (total[y + 5] - total[y + 1] - total[y] + total[y - 4]) / 4

    def score(self, a, b) -> float:
        """두 점을 잇는 선을 따라 위아래 밝기가 얼마나 다른지."""
        total, n = 0.0, 0
        for i in range(1, 24):
            x, y = a[0] + (b[0] - a[0]) * i / 24, a[1] + (b[1] - a[1]) * i / 24
            j, k = round(y), round(x)
            if 0 <= j < self.h and 0 <= k < self.w:
                total += self.step[j][k]
                n += 1
        return abs(total) / n if n else 0.0


def find(img, rows: int, cols: int) -> list | None:
    """접힌 선과 가장자리가 만나는 점들. 종이를 찾지 못하면 None."""
    from PIL import Image, ImageChops, ImageFilter

    small = photoscan._plain(img)
    small.thumbnail((1000, 1000))
    quad = photoscan.find_corners(small, loose=True)
    if quad is None:
        return None
    q = [(x * small.width, y * small.height) for x, y in quad]
    w = (math.dist(q[0], q[1]) + math.dist(q[3], q[2])) / 2
    h = (math.dist(q[0], q[3]) + math.dist(q[1], q[2])) / 2
    k = FRAME / max(w, h)
    w, h, m = max(80, round(w * k)), max(80, round(h * k)), MARGIN
    to = _homography([(m, m), (m + w, m), (m + w, m + h), (m, m + h)], q)
    size = (w + 2 * m, h + 2 * m)
    # 사진 밖은 어둡게 두어 그 자리를 종이의 끝으로 본다
    flat = small.transform((size[0] * 2, size[1] * 2), Image.Transform.PERSPECTIVE, [v / 2 if i in (0, 1, 3, 4, 6, 7) else v for i, v in enumerate(to)], Image.Resampling.BICUBIC).resize(size, Image.Resampling.BOX)
    r, g, b = flat.split()
    white = ImageChops.darker(ImageChops.darker(r, g), b)
    rim = photoscan._spread(photoscan._spread(white, 2, True), 2, False).filter(ImageFilter.GaussianBlur(0.8))
    body = photoscan._spread(photoscan._spread(white, 6, True), 6, False)
    across = _View(body)
    down = _View(body.transpose(Image.Transpose.TRANSPOSE))

    turned = rim.transpose(Image.Transpose.TRANSPOSE)
    left, right = _profile(rim, m, w, False), _profile(rim, m, w, True)
    top, low = _profile(turned, m, h, False), _profile(turned, m, h, True)

    # 접힌 선 (처음에는 끝에서 끝까지 곧다고 본다)
    level = [_crease(across, m, m + w, m + h * i / rows, h / rows, left, right) for i in range(1, rows)]
    plumb = [[p[::-1] for p in _crease(down, m, m + h, m + w * i / cols, w / cols, top, low)] for i in range(1, cols)]

    # 가장자리: 면마다 곧은 줄을 맞춘다
    ends_y = [m, *((a[1] + b[1]) / 2 for a, b in level), m + h]
    ends_x = [m, *((a[0] + b[0]) / 2 for a, b in plumb), m + w]
    left, right = ([_rim(side, ends_y[i], ends_y[i + 1], edge) for i in range(rows)] for side, edge in ((left, m), (right, m + w)))
    top, low = ([_flip(_rim(side, ends_x[i], ends_x[i + 1], edge)) for i in range(cols)] for side, edge in ((top, m), (low, m + h)))

    n = cols + 1
    grid: list = [None] * ((rows + 1) * n)
    base = [(m, m), (m + w, m), (m + w, m + h), (m, m + h)]
    for at, one, two, old in ((0, top[0], left[0], base[0]), (cols, top[-1], right[0], base[1]), (rows * n + cols, low[-1], right[-1], base[2]), (rows * n, low[0], left[-1], base[3])):
        spot = _meet(one, two)
        grid[at] = spot if spot and math.dist(spot, old) < m else old

    def end(line, sides):                       # 접힌 선이 양쪽 면의 가장자리와 만나는 자리
        spots = [s for s in (_meet(line, side) for side in sides) if s]
        return tuple(sum(v) / len(spots) for v in zip(*spots)) if spots else line[0]

    for i, (a, b) in enumerate(level, 1):
        grid[i * n] = end(_through(a, b), left[i - 1:i + 1])
        grid[i * n + cols] = end(_through(a, b), right[i - 1:i + 1])
    for j, (a, b) in enumerate(plumb, 1):
        grid[j] = end(_through(a, b), top[j - 1:j + 1])
        grid[rows * n + j] = end(_through(a, b), low[j - 1:j + 1])
    for i in range(1, rows):
        for j in range(1, cols):
            grid[i * n + j] = _meet(_through(*level[i - 1]), _through(*plumb[j - 1]))

    # 십자로 접은 선은 가운데에서도 꺾인다. 안쪽 점을 조금씩 옮겨 네 갈래의 선이 가장 뚜렷한 곳을 고른다
    for _ in range(2):
        for i in range(1, rows):
            for j in range(1, cols):
                at = i * n + j
                x, y = grid[at]
                best, spot = -1.0, (x, y)
                for dy in range(-7, 8):
                    for dx in range(-7, 8):
                        s = (x + dx, y + dy)
                        v = across.score(grid[at - 1], s) + across.score(s, grid[at + 1]) + down.score(grid[at - n][::-1], s[::-1]) + down.score(s[::-1], grid[at + n][::-1]) - 0.05 * (abs(dx) + abs(dy))
                        if v > best:
                            best, spot = v, s
                grid[at] = spot
    out = []
    for i, (x, y) in enumerate(grid):
        # 책상이 실처럼 남지 않게 아주 조금 안쪽으로
        if i % n in (0, cols):
            x += 1.0 if i % n == 0 else -1.0
        if i // n in (0, rows):
            y += 1.0 if i // n == 0 else -1.0
        x, y = _at(to, x, y)
        out.append([min(1.0, max(0.0, x / small.width)), min(1.0, max(0.0, y / small.height))])
    try:
        check((rows, cols), out)
    except ValueError:
        return None
    return out


def _flip(line):
    (x, y), (dx, dy) = line
    return (y, x), (dy, dx)


def _crease(view: _View, x0: float, x1: float, y: float, part: float, near: dict, far: dict):
    """y 가까이를 가로지르는 접힌 선의 두 끝. 선 위아래의 밝기 차이와 가장자리의 꺾임을 함께 본다. part: 면의 높이."""
    room, span = max(3, round(part * 0.2)), part * 0.4
    kinks = [{d: 1.2 * _kink(rim, y + d, span) for d in range(-room, room + 1)} for rim in (near, far)]
    best, line = 0.0, ((x0, y), (x1, y))
    mid = (x0 + x1) / 2
    for a in range(-room, room + 1):
        for b in range(max(-room, a - room), min(room, a + room) + 1):
            p, q = (x0, y + a), (x1, y + b)
            c = (mid, y + (a + b) / 2)
            v = (view.score(p, c) + view.score(c, q) + kinks[0][a] + kinks[1][b]) * (1 - 0.3 * abs(a + b) / 2 / room - 0.3 * abs(a - b) / 2 / room)
            if v > best:
                best, line = v, (p, q)
    return line if best > 3 else ((x0, y), (x1, y))


def _profile(img, m: int, w: int, far: bool) -> dict[int, int]:
    """줄마다 종이의 왼쪽(far 면 오른쪽) 끝. 안쪽에서 바깥으로 나가며 가장 크게 어두워지는 곳이다."""
    px, found = img.load(), {}
    for y in range(img.height):
        best, at = 11, None
        for d in range(-m + 3, round(w * 0.1)):
            x = m + w - 1 - d if far else m + d
            out, inside = (x + 3, x - 3) if far else (x - 3, x + 3)
            if 0 <= min(out, inside) and max(out, inside) < img.width:
                v = px[inside, y] - px[out, y]
                if v > best:
                    best, at = v, x + (1 if far else 0)
        if at is not None:
            found[y] = at
    return found


def _kink(rim: dict[int, int], y: float, span: float) -> float:
    """가장자리가 y 에서 얼마나 꺾이는지 (점). 접힌 선이 닿는 곳에서 크다."""
    def mid(at):
        near = sorted(rim[v] for v in range(round(at) - 2, round(at) + 3) if v in rim)
        return near[len(near) // 2] if near else None

    a, b, c = mid(y - span), mid(y), mid(y + span)
    return 0.0 if None in (a, b, c) else min(6.0, abs(b - (a + c) / 2))


def _rim(rim: dict[int, int], y0: float, y1: float, edge: int):
    """한 면의 가장자리에 맞춘 줄."""
    pad = (y1 - y0) * 0.06
    rows = range(round(y0 + pad), round(y1 - pad) + 1)
    line = _fit([(rim[y], y) for y in rows if y in rim], max(6, len(rows) * 2 // 5))
    if line is None or abs(line[1][1]) < 0.85:
        return (edge, y0), (0.0, 1.0)
    return line
