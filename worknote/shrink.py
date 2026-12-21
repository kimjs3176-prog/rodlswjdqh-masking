# SPDX-License-Identifier: AGPL-3.0-or-later
"""한글(hwpx) 문서 용량 줄이기.

hwpx 는 zip 묶음이다. 글(XML)은 이미 압축되어 있어 줄일 것이 적고, 용량은 대부분 붙여 넣은 그림
(BinData/…)에서 나온다. 그래서 다음을 한다.

1. 그림을 문서에 보이는 크기에 맞춰 줄인다. 보이는 크기는 본문의 그림 칸(curSz, 1/7200 인치)과
   잘라 낸 부분(imgClip/imgDim)으로 계산하고, 인쇄에 충분한 해상도(기본 200 dpi)보다 큰 만큼만 줄인다.
2. 다시 저장한다. JPEG 는 JPEG 로, 투명한 곳이 있는 그림은 PNG 로. 투명한 곳이 없는 PNG·BMP 는
   JPEG 가 훨씬 작을 때(사진)만 JPEG 로 바꾼다. 글자가 있는 화면 캡처는 PNG 로 두는 편이 작고 또렷하다.
3. 문서 어디에서도 쓰지 않는 그림을 뺀다 (목록에는 있는데 아무 곳에서도 부르지 않는 것만).
4. 묶음을 가장 높은 압축률로 다시 묶는다. mimetype 은 규칙대로 맨 앞에 압축하지 않고 둔다.

원본은 바꾸지 않고 '이름_용량줄임.hwpx' 로 따로 저장한다. 더 작아지지 않으면 파일을 만들지 않는다.
암호가 걸렸거나 전자서명된 문서는 고치면 열리지 않거나 서명이 깨지므로 건드리지 않는다.
"""

from __future__ import annotations

import io
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

HWPUNIT = 7200                                  # 1 인치 = 7200 HWPUNIT
IMAGE_EXT = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".bmp": "BMP"}
MEDIA = {"PNG": "image/png", "JPEG": "image/jpg"}      # 한글이 저장할 때 쓰는 값과 같게
NEW_EXT = {"PNG": ".png", "JPEG": ".jpg"}
SUFFIX = "_용량줄임"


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
    notes: list[str] = field(default_factory=list)

    @property
    def saved(self) -> int:
        return max(0, self.before - self.after) if self.output else 0


@dataclass
class _Use:
    """그림 하나가 문서에 보이는 가장 큰 크기 (인치). 알 수 없으면 None."""
    width_in: float = 0.0
    height_in: float = 0.0
    unknown: bool = False


def default_output(src: Path) -> Path:
    dst = src.with_name(f"{src.stem}{SUFFIX}{src.suffix}")
    n = 2
    while dst.exists():
        dst = src.with_name(f"{src.stem}{SUFFIX}({n}){src.suffix}")
        n += 1
    return dst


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


def _uses(xml: str, uses: dict[str, _Use]) -> None:
    """본문 XML 에서 그림마다 보이는 크기를 모은다."""
    for pic in re.finditer(r"<((?:[\w-]+:)?)pic\b.*?</\1pic>", xml, re.S):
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
        # 그림의 일부만 잘라 보이게 했으면, 보이는 부분이 칸을 채우도록 전체 그림은 그만큼 더 커야 한다
        clip, dim = (re.search(rf"<(?:[\w-]+:)?{t}\b[^>]*>", body) for t in ("imgClip", "imgDim"))
        if clip and dim:
            c, d = _attrs(clip.group(0)), _attrs(dim.group(0))
            dw, dh = _number(d, "dimwidth"), _number(d, "dimheight")
            cw, ch = _number(c, "right") - _number(c, "left"), _number(c, "bottom") - _number(c, "top")
            if dw > 0 and dh > 0 and 0 < cw and 0 < ch:
                w, h = w * max(1.0, dw / cw), h * max(1.0, dh / ch)
            else:
                use.unknown = True
        elif clip and any(_number(_attrs(clip.group(0)), k) > 0 for k in ("left", "top")):
            use.unknown = True                  # 잘랐는데 원래 크기를 모르면 줄이지 않는다
        use.width_in, use.height_in = max(use.width_in, w), max(use.height_in, h)
    # 테두리·배경 채우기처럼 크기 없이 쓰인 그림
    for ref in re.finditer(r'binaryItemIDRef\s*=\s*"([^"]+)"', re.sub(r"<((?:[\w-]+:)?)pic\b.*?</\1pic>", "", xml, flags=re.S)):
        uses.setdefault(ref.group(1), _Use()).unknown = True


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
        img.save(buf, "PNG", optimize=True, **{k: v for k, v in extra.items() if k != "exif"})
    return buf.getvalue()


def _shrink_image(data: bytes, fmt: str, use: _Use | None, dpi: int, quality: int, max_px: int):
    """(새 바이트, 새 형식, 크기를 줄였는지) 를 돌려준다. 줄일 것이 없으면 None."""
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    if getattr(img, "n_frames", 1) > 1 or img.mode not in ("1", "L", "LA", "P", "PA", "RGB", "RGBA", "CMYK"):
        return None
    info = dict(img.info)
    alpha = _has_alpha(img)
    w, h = img.size
    limit_w = limit_h = max_px
    if use and not use.unknown and use.width_in > 0:
        limit_w, limit_h = min(max_px, round(use.width_in * dpi)), min(max_px, round(use.height_in * dpi))
    scale = min(1.0, limit_w / w, limit_h / h)
    resized = False
    if scale < 0.9:                             # 조금 줄이는 것은 화질만 잃으므로 하지 않는다
        if img.mode in ("1", "P", "PA"):
            img = img.convert("RGBA" if alpha else "RGB")
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
        resized = True
        if "dpi" in info:
            info.pop("dpi")
    candidates = []
    if fmt == "JPEG":
        candidates.append(("JPEG", _encode(img, "JPEG", quality, info)))
    else:
        png = _encode(img, "PNG", quality, info)
        candidates.append(("PNG", png))
        if not alpha and img.mode != "1":
            jpg = _encode(img, "JPEG", quality, info)
            if len(jpg) < len(png) * 0.6:       # 사진이면 JPEG 가 훨씬 작다. 화면 캡처·도표는 PNG 로 둔다
                candidates.append(("JPEG", jpg))
    new_fmt, new = min(candidates, key=lambda c: len(c[1]))
    if len(new) >= len(data) * (0.98 if resized else 0.9):
        return None                             # 거의 안 줄면 원래 그림을 그대로 둔다
    return new, new_fmt, resized


def _refuse(names: list[str], zin: zipfile.ZipFile) -> None:
    lower = {n.lower(): n for n in names}
    if "mimetype" not in lower or b"hwp" not in zin.read(lower["mimetype"]).lower():
        raise ValueError("한글(hwpx) 문서가 아닙니다.")
    manifest = lower.get("meta-inf/manifest.xml")
    if manifest and b"encryption-data" in zin.read(manifest):
        raise ValueError("암호가 걸린 문서입니다. 한글에서 암호를 풀어 저장한 뒤 다시 해 보세요.")
    if any(re.match(r"meta-inf/.*sign", n) for n in lower):
        raise ValueError("전자서명된 문서입니다. 고치면 서명이 깨지므로 줄이지 않았습니다.")


def shrink_hwpx(src: str | Path, dst: str | Path | None = None, *, dpi: int = 200, quality: int = 85,
                max_px: int = 3000, drop_unused: bool = True) -> ShrinkResult:
    """src 의 용량을 줄여 dst(기본: 같은 폴더의 '이름_용량줄임.hwpx')로 저장한다."""
    src = Path(src)
    result = ShrinkResult(source=src, before=src.stat().st_size)
    dst = Path(dst) if dst else default_output(src)
    if dst.resolve() == src.resolve():
        raise ValueError("원본 파일을 덮어쓸 수 없습니다.")
    try:
        zin = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise ValueError("한글(hwpx) 문서가 아니거나 손상된 파일입니다.") from None
    with zin:
        infos = zin.infolist()
        names = [i.filename for i in infos]
        _refuse(names, zin)
        try:
            data = {i.filename: zin.read(i) for i in infos}
        except (zipfile.BadZipFile, OSError, RuntimeError) as e:
            raise ValueError(f"문서를 읽을 수 없습니다. ({e})") from None

    hpf_name = next((n for n in names if n.lower() == "contents/content.hpf"), None)
    hpf = data[hpf_name].decode("utf-8") if hpf_name else ""
    items = _manifest_items(hpf)
    by_href = {a.get("href", ""): (raw, a) for raw, a in items if a.get("href")}

    uses: dict[str, _Use] = {}
    texts = {}
    for name in names:
        if name.lower().endswith((".xml", ".hpf", ".rdf")):
            try:
                texts[name] = data[name].decode("utf-8")
            except UnicodeDecodeError:
                continue
            if name != hpf_name:
                _uses(texts[name], uses)

    def used(item_id: str) -> bool:                 # 목록(content.hpf) 말고 다른 곳에서 이 이름을 부르는지
        needle = re.compile(rf'=\s*"{re.escape(item_id)}"')
        return any(needle.search(t) for n, t in texts.items() if n != hpf_name)

    renames: dict[str, str] = {}
    drop: set[str] = set()
    for name in names:
        if not name.lower().startswith("bindata/"):
            continue
        raw, a = by_href.get(name, (None, {}))
        item_id = a.get("id", "")
        fmt = IMAGE_EXT.get(Path(name).suffix.lower())
        if fmt:
            result.images += 1
        if drop_unused and item_id and not used(item_id):
            drop.add(name)
            hpf = hpf.replace(raw, "")
            result.removed += 1
            continue
        if not fmt:
            continue
        done = _shrink_image(data[name], fmt, uses.get(item_id), dpi, quality, max_px)
        if not done:
            continue
        new, new_fmt, resized = done
        result.recoded += 1
        result.resized += resized
        if new_fmt != fmt:                           # 형식이 바뀌면 파일 이름(확장자)과 목록도 바꾼다
            if raw is None:                          # 목록에 없는 그림은 어디서 부르는지 몰라 이름을 바꿀 수 없다
                result.recoded -= 1
                result.resized -= resized
                continue
            stem, parent = Path(name).stem, Path(name).parent.as_posix()
            new_name, n = f"{parent}/{stem}{NEW_EXT[new_fmt]}", 2
            while new_name in data or new_name in renames.values():
                new_name, n = f"{parent}/{stem}_{n}{NEW_EXT[new_fmt]}", n + 1
            renames[name] = new_name
            new_raw = re.sub(r'href\s*=\s*"[^"]*"', f'href="{new_name}"', raw)
            new_raw = re.sub(r'media-type\s*=\s*"[^"]*"', f'media-type="{MEDIA[new_fmt]}"', new_raw)
            hpf = hpf.replace(raw, new_raw)
        data[name] = new

    if hpf_name:
        data[hpf_name] = hpf.encode("utf-8")
    for name, text in texts.items():                 # META-INF/manifest.xml 같은 다른 목록의 파일 이름도 바꾼다
        if name == hpf_name:
            continue
        changed = text
        for old, new_name in renames.items():
            changed = changed.replace(f'"{old}"', f'"{new_name}"')
        for old in drop:
            changed = re.sub(rf'<[^<>]*"{re.escape(old)}"[^<>]*/>\s*', "", changed)
        if changed != text:
            data[name] = changed.encode("utf-8")

    if result.removed:
        result.notes.append(f"쓰지 않는 그림 {result.removed}개를 뺐습니다")
    if result.images and not result.recoded and not result.removed:
        result.notes.append("그림이 이미 작아 더 줄일 것이 없습니다")
    if not result.images:
        result.notes.append("그림이 없는 문서라 많이 줄지 않습니다")

    order = ["mimetype"] + [n for n in names if n != "mimetype" and n not in drop]
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".hwpx", dir=str(dst.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w") as zout:
            for name in order:
                old = next(i for i in infos if i.filename == name)
                info = zipfile.ZipInfo(renames.get(name, name), date_time=old.date_time)
                info.external_attr = old.external_attr
                if name == "mimetype":
                    info.compress_type = zipfile.ZIP_STORED
                    zout.writestr(info, data[name])
                else:
                    info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(info, data[name], compresslevel=9)
        _verify(Path(tmp))
        after = os.path.getsize(tmp)
        if after >= result.before * 0.98:
            os.remove(tmp)
            result.after = result.before
            result.notes.append("더 작아지지 않아 새 파일을 만들지 않았습니다")
            return result
        os.replace(tmp, dst)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    result.output, result.after = dst, after
    return result


def _verify(path: Path) -> None:
    """만든 파일이 제대로 묶였는지, 목록에 적힌 그림이 모두 들어 있는지 확인한다."""
    import xml.etree.ElementTree as ET

    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:
            raise ValueError("새 파일을 만드는 중 문제가 생겼습니다.")
        names = set(z.namelist())
        if z.infolist()[0].filename != "mimetype" or z.infolist()[0].compress_type != zipfile.ZIP_STORED:
            raise ValueError("새 파일을 만드는 중 문제가 생겼습니다. (mimetype)")
        hpf = next((n for n in names if n.lower() == "contents/content.hpf"), None)
        if hpf:
            text = z.read(hpf).decode("utf-8")
            ET.fromstring(text)
            for _, a in _manifest_items(text):
                href = a.get("href", "")
                if href.lower().startswith("bindata/") and href not in names:
                    raise ValueError(f"새 파일에 그림이 빠졌습니다: {href}")
