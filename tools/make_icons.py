# SPDX-License-Identifier: AGPL-3.0-or-later
"""서무비서 앱 아이콘을 그린다: 남색 바탕 위의 수첩 한 장, 노란 형광펜 줄, 파란 펜으로 친 체크.

    python tools/make_icons.py        → worknote/web/icon-*.png, apple-touch-icon.png, worknote/icon.ico

그림을 고쳤을 때만 실행하고 결과를 함께 올린다 (빌드는 올려 둔 파일을 쓴다). Pillow 필요.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
INK, PAPER, LINE, MARK, PEN = "#17202E", "#FBFBF7", "#B9C0CC", "#FFE14A", "#2545E8"


def draw(size: int, shape: str = "rounded") -> Image.Image:
    """shape: rounded(모서리 둥근 배경) · full(꽉 찬 배경: 아이폰은 기기가 깎는다) · maskable(안드로이드: 가운데 80% 안에 그린다)"""
    scale = 8 if size <= 64 else 4                   # 크게 그려 줄여서 가장자리를 매끄럽게
    s = size * scale
    small = size <= 32                               # 작은 아이콘은 가는 줄과 고리를 빼고 굵게
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=s * 0.22 if shape == "rounded" else 0, fill=INK)
    k = 0.8 if shape == "maskable" else 1.0          # 그림 전체의 크기

    def at(x, y):                                    # 0~1 자리를 가운데 기준으로 줄여서
        return s * (0.5 + (x - 0.5) * k), s * (0.5 + (y - 0.5) * k)

    def box(x0, y0, x1, y1, r, fill):
        d.rounded_rectangle([*at(x0, y0), *at(x1, y1)], radius=s * r * k, fill=fill)

    def stroke(points, width, fill):                 # 끝과 꺾이는 곳이 둥근 선
        pts, w = [at(*p) for p in points], s * width * k
        d.line(pts, fill=fill, width=round(w), joint="curve")
        for x, y in pts:
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=fill)

    if small:
        box(0.17, 0.12, 0.83, 0.88, 0.07, PAPER)
        box(0.17, 0.25, 0.83, 0.44, 0, MARK)
        stroke([(0.33, 0.64), (0.45, 0.75), (0.68, 0.53)], 0.11, PEN)
        return im.resize((size, size), Image.LANCZOS)

    box(0.23, 0.17, 0.79, 0.83, 0.055, PAPER)
    for i in range(4):                               # 책등의 고리
        y = 0.275 + i * 0.15
        box(0.165, y - 0.018, 0.285, y + 0.018, 0.018, LINE)
    # 형광펜: 종이 오른쪽으로 살짝 삐져나온, 조금 기운 넓은 줄
    d.polygon([at(0.35, 0.292), at(0.835, 0.272), at(0.845, 0.392), at(0.342, 0.412)], fill=MARK)
    box(0.385, 0.334, 0.665, 0.362, 0.014, INK)      # 칠한 글줄
    stroke([(0.415, 0.6), (0.52, 0.7), (0.72, 0.5)], 0.066, PEN)
    return im.resize((size, size), Image.LANCZOS)


def main() -> None:
    web = ROOT / "worknote" / "web"
    for n in (32, 192, 512):
        draw(n).save(web / f"icon-{n}.png", optimize=True)
    draw(512, "maskable").save(web / "icon-maskable-512.png", optimize=True)
    draw(180, "full").convert("RGB").save(web / "apple-touch-icon.png", optimize=True)
    sizes = [256, 128, 64, 48, 32, 24, 16]
    first, *rest = [draw(n) for n in sizes]
    first.save(ROOT / "worknote" / "icon.ico", sizes=[(n, n) for n in sizes], append_images=rest)


if __name__ == "__main__":
    main()
