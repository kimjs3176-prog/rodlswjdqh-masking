# SPDX-License-Identifier: AGPL-3.0-or-later
"""한글(hwpx) 문서 용량 줄이기와, 한글·PDF(shrink_pdf.py)가 함께 쓰는 진행·목표 용량·저장.

hwpx 는 zip 묶음이다. 글(XML)은 이미 압축되어 있어 줄일 것이 적고, 용량은 대부분 붙여 넣은 그림
(BinData/…)에서 나온다. 그래서 다음을 한다.

1. 그림을 문서에 보이는 크기에 맞춰 줄인다. 보이는 크기는 본문의 그림 칸(curSz, 1/7200 인치)과
   잘라 낸 부분(imgClip/imgDim)으로 계산하고, 고른 해상도(dpi)보다 큰 만큼만 줄인다.
   보이는 크기를 모르는 그림(배경 채우기 등)은 긴 변이 정한 픽셀을 넘을 때만 줄인다.
2. 다시 저장한다. JPEG 는 JPEG 로, 투명한 곳이 있는 그림은 PNG 로. 투명한 곳이 없는 PNG·BMP·GIF 는
   JPEG 가 훨씬 작을 때(사진)만 JPEG 로 바꾼다. 글자가 있는 화면 캡처는 PNG 가 작고 또렷하다.
   형식이 바뀌면 목록(content.hpf, manifest.xml)의 이름·형식도 함께 고친다. 본문은 이름이 아니라
   id(binaryItemIDRef)로 그림을 부르므로 본문은 건드리지 않는다.
3. 문서 어디에서도 부르지 않는 그림을 뺀다.
4. 묶음을 가장 높은 압축률로 다시 묶는다. mimetype 은 규칙대로 맨 앞에 압축하지 않고 둔다.

목표 용량(예: 메일 첨부 10MB)을 정하면 해상도·화질을 조금씩 낮춰 가며 목표 아래가 될 때까지 다시 만든다.
원본은 바꾸지 않고 '이름_용량줄임.hwpx' 로 따로 저장한다. 더 작아지지 않으면 파일을 만들지 않는다.
암호·전자서명이 있는 문서는 고치면 열리지 않거나 서명이 깨지므로 건드리지 않는다.
"""

from __future__ import annotations

import io
import os
import re
import tempfile
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

HWPUNIT = 7200                                  # 1 인치 = 7200 HWPUNIT
SUFFIX = "_용량줄임"
IMAGE_EXT = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".bmp": "BMP", ".gif": "GIF"}
MEDIA = {"PNG": "image/png", "JPEG": "image/jpg"}      # 한글이 저장할 때 쓰는 값과 같게
NEW_EXT = {"PNG": ".png", "JPEG": ".jpg"}
MAX_ENTRIES = 20000                             # 묶음 안의 항목 수 (이보다 많으면 비정상 파일로 본다)
MAX_EXPANDED = 2 * 1024 ** 3                    # 풀었을 때 크기 합계
SMALL_BYTES, SMALL_EDGE = 150 * 1024, 1500      # 용량·크기가 모두 이보다 작은 그림은 그대로 둔다


@dataclass(frozen=True)
class Step:
    dpi: int
    quality: int
    max_px: int


PRESETS = {
    "quality": ("화질 우선", Step(300, 90, 4000)),
    "standard": ("표준", Step(200, 85, 3000)),
    "small": ("용량 우선", Step(150, 75, 2000)),
}
# 목표 용량을 맞출 때 차례로 시도하는 단계 (뒤로 갈수록 작고 거칠다)
TARGET_STEPS = [Step(200, 85, 3000), Step(150, 80, 2400), Step(130, 75, 2000), Step(110, 70, 1700),
                Step(96, 62, 1400), Step(80, 55, 1200)]


class Cancelled(Exception):
    """작업을 멈췄다. 원본은 바뀌지 않았다."""


@dataclass
class ImageReport:
    name: str
    before: int
    after: int
    size_before: tuple[int, int] | None = None
    size_after: tuple[int, int] | None = None
    note: str = ""                              # 바꾸지 않았거나 뺀 까닭

    @property
    def changed(self) -> bool:
        return not self.note


@dataclass
class ShrinkResult:
    source: Path
    output: Path | None = None
    before: int = 0
    after: int = 0
    images: int = 0                             # 문서 안의 그림 수
    resized: int = 0                            # 크기를 줄인 그림 수
    recoded: int = 0                            # 다시 저장해 작아진 그림 수 (크기를 줄인 것 포함)
    removed: int = 0                            # 쓰지 않아 뺀 그림 수
    target: int | None = None                   # 목표 용량 (바이트)
    target_reached: bool | None = None
    steps: int = 0                              # 목표를 맞추느라 다시 만든 횟수
    details: list[ImageReport] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def saved(self) -> int:
        return max(0, self.before - self.after) if self.output else 0


@dataclass
class _Use:
    """그림 하나가 문서에 보이는 가장 큰 크기 (인치). 알 수 없으면 unknown."""
    width_in: float = 0.0
    height_in: float = 0.0
    unknown: bool = False


@dataclass
class _Package:
    infos: list[zipfile.ZipInfo]
    data: dict[str, bytes]
    hpf_name: str | None
    hpf: str
    items: list[tuple[str, dict[str, str]]]
    texts: dict[str, str]
    uses: dict[str, _Use]


def default_output(src: Path) -> Path:
    dst = src.with_name(f"{src.stem}{SUFFIX}{src.suffix}")
    n = 2
    while dst.exists():
        dst = src.with_name(f"{src.stem}{SUFFIX}({n}){src.suffix}")
        n += 1
    return dst


# ---------------------------------------------------------------- 문서 읽기

def _attrs(tag: str) -> dict[str, str]:
    return {k.split(":")[-1]: v for k, v in re.findall(r'([\w:.-]+)\s*=\s*"([^"]*)"', tag)}


def _manifest_items(hpf: str) -> list[tuple[str, dict[str, str]]]:
    """content.hpf 의 <opf:item …/> 원문과 속성들."""
    return [(m.group(0), _attrs(m.group(0))) for m in re.finditer(r"<(?:[\w-]+:)?item\b[^>]*>", hpf)]


def _number(a: dict[str, str], key: str) -> float:
    try:
        return float(a.get(key, ""))
    except ValueError:
        return 0.0


_PIC = re.compile(r"<((?:[\w-]+:)?)pic\b.*?</\1pic>", re.S)


def _uses(xml: str, uses: dict[str, _Use]) -> None:
    """본문 XML 에서 그림마다 보이는 크기를 모은다."""
    for pic in _PIC.finditer(xml):
        body = pic.group(0)
        ref = re.search(r'binaryItemIDRef\s*=\s*"([^"]+)"', body)
        if not ref:
            continue
        use = uses.setdefault(ref.group(1), _Use())
        size = re.search(r"<(?:[\w-]+:)?curSz\b[^>]*>", body)
        w = h = 0.0
        if size:
            a = _attrs(size.group(0))
            w, h = _number(a, "width") / HWPUNIT, _number(a, "height") / HWPUNIT
        if w <= 0 or h <= 0:
            use.unknown = True
            continue
        # imgClip 은 잘라 낸 뒤 남은 사각형, imgDim 은 원래 그림 크기. 일부만 보이면 전체 그림은 그만큼 커야 한다
        clip, dim = (re.search(rf"<(?:[\w-]+:)?{t}\b[^>]*>", body) for t in ("imgClip", "imgDim"))
        if clip and dim:
            c, d = _attrs(clip.group(0)), _attrs(dim.group(0))
            dw, dh = _number(d, "dimwidth"), _number(d, "dimheight")
            cw, ch = _number(c, "right") - _number(c, "left"), _number(c, "bottom") - _number(c, "top")
            if dw > 0 and dh > 0 and cw > 0 and ch > 0:
                w, h = w * max(1.0, dw / cw), h * max(1.0, dh / ch)
            else:
                use.unknown = True
        elif clip and any(_number(_attrs(clip.group(0)), k) > 0 for k in ("left", "top")):
            use.unknown = True                  # 잘랐는데 원래 크기를 모르면 보이는 크기로 줄이지 않는다
        use.width_in, use.height_in = max(use.width_in, w), max(use.height_in, h)
    for ref in re.finditer(r'binaryItemIDRef\s*=\s*"([^"]+)"', _PIC.sub("", xml)):
        uses.setdefault(ref.group(1), _Use()).unknown = True      # 테두리·배경 채우기처럼 크기 없이 쓰인 그림


def _safe_name(name: str) -> bool:
    if not name or name.startswith(("/", "\\")) or ":" in name or "\\" in name:
        return False
    return ".." not in PurePosixPath(name).parts


_SIGNED = re.compile(r"(^|/)(_xmlsignatures/|meta-inf/signatures?\b|meta-inf/[^/]*sign)|documentsignature|digitalsignature")


def _load(src: Path) -> _Package:
    try:
        return _read(src)
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError):
        raise ValueError("한글(hwpx) 문서가 아니거나 손상된 파일입니다.") from None


def _read(src: Path) -> _Package:
    try:
        zin = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise ValueError("한글(hwpx) 문서가 아니거나 손상된 파일입니다.") from None
    with zin:
        infos = zin.infolist()
        if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_EXPANDED:
            raise ValueError("파일 안의 항목이 너무 많거나 너무 커서 안전하게 처리할 수 없습니다.")
        names = [i.filename for i in infos]
        # 윈도우의 zipfile은 이름 속 '\\'를 '/'로 바꿔 읽으므로, 파일에 적힌 원래 이름도 함께 본다
        if not all(_safe_name(i.filename) and _safe_name(i.orig_filename) for i in infos):
            raise ValueError("파일 내부 구조가 안전하지 않아 처리할 수 없습니다.")
        if len({n.lower() for n in names}) != len(names):
            raise ValueError("파일 안에 같은 이름의 항목이 겹쳐 있어 처리할 수 없습니다.")
        lower = {n.lower(): n for n in names}
        if "mimetype" not in lower or b"hwp" not in zin.read(lower["mimetype"]).lower():
            raise ValueError("한글(hwpx) 문서가 아닙니다.")
        manifest = lower.get("meta-inf/manifest.xml")
        if manifest and b"encryption-data" in zin.read(manifest):
            raise ValueError("암호가 걸린 문서입니다. 한글에서 암호를 풀어 저장한 뒤 다시 해 보세요.")
        if any(_SIGNED.search(n) for n in lower):
            raise ValueError("전자서명이 있는 문서입니다. 고치면 서명이 깨지므로 줄이지 않았습니다.")
        try:
            data = {i.filename: zin.read(i) for i in infos}
        except (zipfile.BadZipFile, zlib.error, OSError, RuntimeError, EOFError) as e:
            raise ValueError(f"손상되었거나 보호된 문서입니다. ({e})") from None

    hpf_name = lower.get("contents/content.hpf")
    hpf = data[hpf_name].decode("utf-8", "replace") if hpf_name else ""
    texts: dict[str, str] = {}
    uses: dict[str, _Use] = {}
    for name in names:
        if name.lower().endswith((".xml", ".hpf", ".rdf")):
            try:
                texts[name] = data[name].decode("utf-8")
            except UnicodeDecodeError:
                continue
            if name != hpf_name:
                _uses(texts[name], uses)
    return _Package(infos, data, hpf_name, hpf, _manifest_items(hpf), texts, uses)


# ---------------------------------------------------------------- 그림

def _has_alpha(img) -> bool:
    if "transparency" in img.info:
        return True
    if img.mode in ("RGBA", "LA", "PA"):
        return img.getchannel("A").getextrema()[0] < 255
    return False


def _encode(img, fmt: str, quality: int, info: dict) -> bytes:
    buf = io.BytesIO()
    extra = {k: info[k] for k in ("icc_profile", "exif", "dpi") if info.get(k)}
    if fmt == "JPEG":
        if img.mode not in ("RGB", "L", "CMYK"):
            img = img.convert("RGB")
        img.save(buf, "JPEG", quality=quality, optimize=True, **extra)
    else:
        if img.mode == "CMYK":
            img = img.convert("RGB")
        img.save(buf, "PNG", optimize=True, **{k: v for k, v in extra.items() if k != "exif"})
    return buf.getvalue()


def _shrink_image(data: bytes, fmt: str, use: _Use | None, step: Step, skip_small: bool, report: ImageReport):
    """(새 바이트, 새 형식, 크기를 줄였는지) 를 돌려준다. 그대로 두면 None (까닭은 report.note)."""
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        report.note = "읽을 수 없는 그림이라 그대로 둠"
        return None
    w, h = img.size
    report.size_before = report.size_after = (w, h)
    if getattr(img, "n_frames", 1) > 1:
        report.note = "움직이는 그림이라 그대로 둠"
        return None
    if img.mode not in ("1", "L", "LA", "P", "PA", "RGB", "RGBA", "CMYK"):
        report.note = "지원하지 않는 색 형식이라 그대로 둠"
        return None
    if skip_small and len(data) < SMALL_BYTES and max(w, h) <= SMALL_EDGE:
        report.note = "이미 작은 그림이라 그대로 둠"
        return None
    info = dict(img.info)
    alpha = _has_alpha(img)
    limit_w = limit_h = step.max_px
    if use and not use.unknown and use.width_in > 0:
        limit_w, limit_h = min(step.max_px, round(use.width_in * step.dpi)), min(step.max_px, round(use.height_in * step.dpi))
    # 가로세로를 다르게 늘린 그림은 더 크게 보이는 쪽에 맞춘다 (한쪽이 흐려지지 않게). 최대 크기는 언제나 지킨다
    across, down = limit_w / w, limit_h / h
    scale = min(1.0, max(across, down) if max(across, down) > min(across, down) * 1.25 else min(across, down), step.max_px / max(w, h))
    resized = False
    if scale < 0.9:                             # 조금 줄이는 것은 화질만 잃으므로 하지 않는다
        if img.mode in ("1", "P", "PA"):
            img = img.convert("RGBA" if alpha else "RGB")
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
        info.pop("dpi", None)
        resized = True
    candidates = []
    if fmt == "JPEG":
        candidates.append(("JPEG", _encode(img, "JPEG", step.quality, info)))
    else:
        png = _encode(img, "PNG", step.quality, info)
        candidates.append(("PNG", png))
        if not alpha and img.mode != "1":
            jpg = _encode(img, "JPEG", step.quality, info)
            if len(jpg) < len(png) * 0.6:       # 사진이면 JPEG 가 훨씬 작다. 화면 캡처·도표는 PNG 로 둔다
                candidates.append(("JPEG", jpg))
    new_fmt, new = min(candidates, key=lambda c: len(c[1]))
    if len(new) >= len(data) * (0.98 if resized else 0.9):
        report.note = "더 작아지지 않아 그대로 둠"
        return None
    report.size_after = img.size
    return new, new_fmt, resized


# ---------------------------------------------------------------- 새 묶음 만들기

def _build(pkg: _Package, step: Step | None, skip_small: bool, drop_unused: bool,
           tick: Callable[[str], None]) -> tuple[bytes, ShrinkResult]:
    """그림을 step 대로 줄인 새 묶음(바이트)과 그 결과. step 이 None 이면 그림은 그대로 두고 다시 묶기만 한다."""
    out = ShrinkResult(source=Path())
    data = dict(pkg.data)
    hpf = pkg.hpf
    by_href = {a.get("href", ""): (raw, a) for raw, a in pkg.items if a.get("href")}

    def used(item_id: str) -> bool:                 # 목록(content.hpf) 말고 다른 곳에서 이 id 를 부르는지
        needle = re.compile(rf'=\s*"{re.escape(item_id)}"')
        return any(needle.search(t) for n, t in pkg.texts.items() if n != pkg.hpf_name)

    names = [i.filename for i in pkg.infos]
    pictures = [n for n in names if n.lower().startswith("bindata/") and Path(n).suffix.lower() in IMAGE_EXT]
    renames: dict[str, str] = {}
    drop: set[str] = set()
    done = 0
    for name in names:
        if not name.lower().startswith("bindata/"):
            continue
        raw, a = by_href.get(name, (None, {}))
        item_id = a.get("id", "")
        fmt = IMAGE_EXT.get(Path(name).suffix.lower())
        report = ImageReport(name=name.split("/", 1)[-1], before=len(data[name]), after=len(data[name]))
        if fmt:
            out.images += 1
            done += 1
            tick(f"그림 {done}/{len(pictures)} 줄이는 중")
        if drop_unused and item_id and not used(item_id):
            drop.add(name)
            hpf = hpf.replace(raw, "")
            out.removed += 1
            report.after, report.note = 0, "문서에서 쓰지 않아 뺌"
            out.details.append(report)
            continue
        if not fmt:
            continue
        out.details.append(report)
        if step is None:
            report.note = "목표 용량 이하라 그대로 둠"
            continue
        made = _shrink_image(data[name], fmt, pkg.uses.get(item_id), step, skip_small, report)
        if not made:
            continue
        new, new_fmt, resized = made
        if new_fmt != fmt:                           # 형식이 바뀌면 파일 이름(확장자)과 목록도 바꾼다
            if raw is None:                          # 목록에 없는 그림은 어디서 부르는지 몰라 이름을 바꿀 수 없다
                report.note, report.size_after = "목록에 없는 그림이라 그대로 둠", report.size_before
                continue
            stem, parent = Path(name).stem, PurePosixPath(name).parent.as_posix()
            new_name, n = f"{parent}/{stem}{NEW_EXT[new_fmt]}", 2
            while new_name.lower() in {x.lower() for x in data} or new_name in renames.values():
                new_name, n = f"{parent}/{stem}_{n}{NEW_EXT[new_fmt]}", n + 1
            renames[name] = new_name
            new_raw = re.sub(r'href\s*=\s*"[^"]*"', f'href="{new_name}"', raw)
            new_raw = re.sub(r'media-type\s*=\s*"[^"]*"', f'media-type="{MEDIA[new_fmt]}"', new_raw)
            hpf = hpf.replace(raw, new_raw)
        data[name] = new
        report.after = len(new)
        out.recoded += 1
        out.resized += resized

    if pkg.hpf_name:
        data[pkg.hpf_name] = hpf.encode("utf-8")
    for name, text in pkg.texts.items():             # META-INF/manifest.xml 같은 다른 목록의 파일 이름도 바꾼다
        if name == pkg.hpf_name:
            continue
        changed = text
        for old, new_name in renames.items():
            changed = changed.replace(f'"{old}"', f'"{new_name}"')
        for old in drop:
            changed = re.sub(rf'<[^<>]*"{re.escape(old)}"[^<>]*/>\s*', "", changed)
        if changed != text:
            data[name] = changed.encode("utf-8")

    tick("새 파일을 묶는 중")
    buf = io.BytesIO()
    order = [i for i in pkg.infos if i.filename.lower() == "mimetype"] + [i for i in pkg.infos if i.filename.lower() != "mimetype"]
    with zipfile.ZipFile(buf, "w") as zout:
        for old in order:
            if old.filename in drop:
                continue
            info = zipfile.ZipInfo(renames.get(old.filename, old.filename), date_time=old.date_time)
            info.external_attr = old.external_attr
            if old.filename.lower() == "mimetype":
                info.compress_type = zipfile.ZIP_STORED
                zout.writestr(info, data[old.filename])
            else:
                info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(info, data[old.filename], compresslevel=9)
    return buf.getvalue(), out


def _verify(blob: bytes, original: _Package) -> None:
    """만든 묶음이 제대로인지: 압축이 온전하고, mimetype 이 맨 앞이고, 목록의 그림이 모두 있고 열린다."""
    import xml.etree.ElementTree as ET

    from PIL import Image

    def broken(why: str) -> ValueError:
        return ValueError(f"새 파일을 확인하다 문제를 찾아 저장하지 않았습니다. ({why}) 원본은 그대로입니다.")

    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if z.testzip() is not None:
            raise broken("압축")
        first = z.infolist()[0]
        if first.filename != "mimetype" or first.compress_type != zipfile.ZIP_STORED:
            raise broken("mimetype")
        names = set(z.namelist())
        kept = {i.filename for i in original.infos if not i.filename.lower().startswith("bindata/")}
        if kept - names:
            raise broken(f"빠진 항목: {sorted(kept - names)[0]}")
        if original.hpf_name:
            text = z.read(original.hpf_name).decode("utf-8")
            try:
                ET.fromstring(text)
            except ET.ParseError:
                raise broken("문서의 목록. 원본이 손상되었을 수 있습니다") from None
            for _, a in _manifest_items(text):
                href = a.get("href", "")
                if href.lower().startswith("bindata/"):
                    if href not in names:
                        raise broken(f"빠진 그림: {href}")
                    if href.lower().endswith((".png", ".jpg", ".jpeg")) and z.read(href) != original.data.get(href):
                        try:
                            Image.open(io.BytesIO(z.read(href))).verify()
                        except Exception:
                            raise broken(f"그림을 열 수 없음: {href}") from None


# ---------------------------------------------------------------- 바깥에서 부르는 곳

def shrink_hwpx(src: str | Path, dst: str | Path | None = None, **options) -> ShrinkResult:
    """한글(hwpx) 문서만 받는다. 나머지는 shrink_file 과 같다."""
    if Path(src).suffix.lower() != ".hwpx":
        raise ValueError("한글(hwpx) 파일만 줄일 수 있습니다. hwp 파일은 한글에서 hwpx 로 저장한 뒤 해 보세요.")
    return shrink_file(src, dst, **options)


def shrink_file(src: str | Path, dst: str | Path | None = None, *, preset: str = "standard", target_mb: float | None = None,
                skip_small: bool = True, drop_unused: bool = True,
                progress: Callable[[int, str], None] | None = None, cancel=None) -> ShrinkResult:
    """src(hwpx·pdf)의 용량을 줄여 dst(기본: 같은 폴더의 '이름_용량줄임.확장자')로 저장한다.

    preset: "quality"(화질 우선) · "standard"(표준) · "small"(용량 우선).
    target_mb 를 주면 preset 대신 그 용량 아래가 될 때까지 단계를 낮춰 가며 다시 만든다.
    progress(백분율, 설명) 로 진행을 알리고, cancel(threading.Event 등)이 켜지면 Cancelled 를 낸다.
    """
    src = Path(src)
    load, build, verify = _load, _build, _verify
    if src.suffix.lower() == ".pdf":
        from . import shrink_pdf

        load, build, verify = shrink_pdf.load, shrink_pdf.build, shrink_pdf.verify
    elif src.suffix.lower() != ".hwpx":
        raise ValueError("한글(hwpx)과 PDF 파일만 줄일 수 있습니다. hwp 파일은 한글에서 hwpx 로 저장한 뒤 해 보세요.")
    if not src.is_file():
        raise ValueError("파일을 찾을 수 없습니다. 옮기거나 지운 것 같습니다.")
    dst = Path(dst) if dst else default_output(src)
    if dst.resolve() == src.resolve():
        raise ValueError("원본 파일을 덮어쓸 수 없습니다.")
    if preset not in PRESETS:
        raise ValueError(f"모르는 방식입니다: {preset}")
    report = progress or (lambda pct, msg: None)

    def check() -> None:
        if cancel is not None and cancel.is_set():
            raise Cancelled("멈췄습니다. 원본은 그대로입니다.")

    report(0, "문서를 확인하는 중")
    try:
        pkg = load(src)
    except PermissionError:
        raise ValueError("이 파일이 다른 프로그램에서 열려 있습니다. 닫은 뒤 다시 해 보세요.") from None
    before = src.stat().st_size
    target = int(target_mb * 1024 * 1024) if target_mb else None
    if target is not None and target <= 0:
        raise ValueError("목표 용량은 0보다 커야 합니다.")
    steps: list[Step | None]
    if target is not None and before <= target:
        steps = [None]                               # 이미 목표 이하: 그림은 원래 화질 그대로, 다시 묶기만
    elif target is not None:
        steps = list(TARGET_STEPS)
    else:
        steps = [PRESETS[preset][1]]

    blob, result = b"", ShrinkResult(source=src)
    for n, step in enumerate(steps):
        base, span = int(90 * n / len(steps)), 90 / len(steps)

        def tick(msg: str, _base=base, _span=span, _n=n) -> None:
            check()
            m = re.match(r"그림 (\d+)/(\d+)", msg)
            pct = _base + (int(_span * int(m.group(1)) / max(1, int(m.group(2)))) if m else int(_span))
            report(min(pct, 95), msg if len(steps) == 1 else f"{_n + 1}단계: {msg}")

        blob, result = build(pkg, step, skip_small, drop_unused, tick)
        result.steps = n + 1
        if target is None or len(blob) <= target:
            break

    result.source, result.before, result.target = src, before, target
    if target is not None:
        result.target_reached = len(blob) <= target
        if steps == [None]:
            result.notes.append("이미 목표 용량 이하라 그림은 원래 화질 그대로 두고 다시 묶기만 했습니다")
        elif not result.target_reached:
            result.notes.append("가장 낮은 단계까지 줄였지만 목표 용량에는 닿지 못했습니다")
    if result.removed:
        result.notes.append(f"문서에서 쓰지 않는 그림 {result.removed}개를 뺐습니다")
    if not result.images:
        result.notes.append("그림이 없는 문서라 많이 줄지 않습니다")
    elif not result.recoded and not result.removed and steps != [None]:
        result.notes.append("그림이 이미 작아 더 줄일 것이 없습니다")

    report(96, "새 파일을 확인하는 중")
    check()
    if len(blob) >= before * 0.98:
        result.after = before
        result.notes.append("더 작아지지 않아 새 파일을 만들지 않았습니다")
        report(100, "끝")
        return result
    verify(blob, pkg)
    save(blob, dst)
    result.output, result.after = dst, len(blob)
    report(100, "끝")
    return result


def save(blob: bytes, dst: Path) -> None:
    """다 적은 임시 파일만 제 이름으로 바꾼다."""
    tmp = None
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{dst.stem}.", suffix=".partial", dir=str(dst.parent))
        with os.fdopen(fd, "wb") as f:
            f.write(blob)
        os.replace(tmp, dst)
        tmp = None
    except PermissionError:
        raise ValueError("저장할 수 없습니다. 같은 이름의 결과 파일이 열려 있거나 폴더에 쓸 권한이 없습니다.") from None
    except OSError as e:
        raise ValueError(f"저장할 수 없습니다. ({e.strerror or e})") from None
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def as_dict(r: ShrinkResult) -> dict:
    """화면에 보낼 모양."""
    return {
        "source": str(r.source), "output": str(r.output) if r.output else None, "before": r.before, "after": r.after,
        "saved": r.saved, "images": r.images, "resized": r.resized, "recoded": r.recoded, "removed": r.removed,
        "target": r.target, "target_reached": r.target_reached, "steps": r.steps, "notes": r.notes,
        "details": [{"name": d.name, "before": d.before, "after": d.after, "size_before": d.size_before,
                     "size_after": d.size_after, "note": d.note} for d in r.details],
    }
