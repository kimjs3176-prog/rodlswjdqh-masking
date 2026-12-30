# SPDX-License-Identifier: AGPL-3.0-or-later
"""여러 부 만들기: 한글(hwpx) 양식의 {{이름}} 자리에 명단의 값을 넣어 사람마다 한 부씩 만든다.

한글 없이 파일만으로 한다. 양식은 고치지 않고, 글자 모양은 {{ 가 있던 자리의 것을 따른다. 칸 하나가 여러 조각으로 나뉘어 저장되어 있어도 이어서 찾는다.
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape, unescape

from . import forms
from .shrink import _load

MAX_COPIES = 500
_PART = re.compile(r"^contents/(section|masterpage)\d*\.xml$", re.I)
_TAG = re.compile(r"<(/?)([\w.-]+:)?([\w.-]+)[^>]*?(/?)>")
_FIELD = re.compile(r"\{\{\s*([^{}\x00]{1,60}?)\s*\}\}")
_LINES = re.compile(r"<(\w+:)?linesegarray\b(?:[^>]*/>|.*?</(?:\w+:)?linesegarray>)", re.S)      # 줄을 나눈 자리의 기억. 글이 바뀌면 맞지 않으므로 지워, 한글이 새로 셈하게 한다


def _finds(xml: str) -> list[tuple[str, list[tuple[int, int]]]]:
    """(칸 이름, [글이 놓인 자리 (처음, 끝), …]). 문단 안에서 조각난 글을 이어 본다."""
    out: list = []
    stack: list[list] = []
    inside, last = False, 0

    def close(pieces) -> None:
        text = "".join("\x00" if p is None else xml[p[0]:p[1]] for p in pieces)
        for m in _FIELD.finditer(text):
            spots, at = [], 0
            for p in pieces:
                size = 1 if p is None else p[1] - p[0]
                a, b = max(m.start(), at), min(m.end(), at + size)
                if a < b:
                    spots.append((p[0] + a - at, p[0] + b - at))
                at += size
            out.append((unescape(m[1]), spots))

    for tag in _TAG.finditer(xml):
        if inside and stack and tag.start() > last:
            stack[-1].append((last, tag.start()))
        last = tag.end()
        ends, name, empty = tag[1], tag[3], tag[4]
        if name == "p" and not empty:
            if ends:
                if stack:
                    close(stack.pop())
            else:
                stack.append([])
        elif name == "t":
            inside = not ends and not empty
        elif stack and (name in ("tab", "lineBreak", "tbl", "pic", "ctrl")):
            stack[-1].append(None)                  # 탭·줄바꿈·표를 건너 이어지는 칸은 없다
    out.sort(key=lambda f: f[1][0])
    return out


def _parts(package) -> list[str]:
    return [n for n in package.texts if _PART.match(n)]


def fields(path: str | Path) -> list[str]:
    """양식에 있는 칸 이름. 나온 차례대로, 한 번씩."""
    if Path(path).suffix.lower() != ".hwpx":
        raise ValueError("hwpx 양식만 쓸 수 있습니다. 한글에서 ‘다른 이름으로 저장하기’로 hwpx 로 저장해 주세요.")
    package = _load(Path(path))
    return list(dict.fromkeys(name for part in _parts(package) for name, _ in _finds(package.texts[part])))


def _clean(value: str) -> str:
    return re.sub(r"[\x00-\x08\x0b-\x1f\ufffe\uffff\ud800-\udfff]", "", value.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " "))


def fill(package, values: dict[str, str]) -> bytes:
    """한 부. values 에 없는 칸은 그대로 둔다."""
    values = {k: _clean(v) for k, v in values.items()}
    changed: dict[str, bytes] = {}
    for part in _parts(package):
        xml = package.texts[part]
        prefix = m[1] if (m := re.search(r"<(\w+:)t[ />]", xml)) else "hp:"
        edits = []
        for name, spots in _finds(xml):
            if name in values:
                edits += [(*spots[0], escape(values[name]).replace("\n", f"<{prefix}lineBreak/>")), *((a, b, "") for a, b in spots[1:])]
        if not edits:
            continue
        for a, b, new in sorted(edits, reverse=True):
            xml = xml[:a] + new + xml[b:]
        xml = _LINES.sub("", xml)
        ElementTree.fromstring(xml.encode("utf-8"))  # 틀린 파일은 만들지 않는다
        changed[part] = xml.encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for old in package.infos:
            data = changed.get(old.filename, package.data[old.filename])
            if old.filename.lower() == "preview/prvtext.txt":
                data = _FIELD.sub(lambda m: values.get(m[1], m[0]), data.decode("utf-8", "replace")).encode("utf-8")
            info = zipfile.ZipInfo(old.filename, date_time=old.date_time)
            info.compress_type = zipfile.ZIP_STORED if old.filename.lower() == "mimetype" else old.compress_type if old.compress_type in (0, 8) else 8
            z.writestr(info, data)
    return out.getvalue()


def make(path: str | Path, copies: list[dict]) -> dict:
    """copies: [{name: 파일 이름, values: {칸: 값}}]. 양식 옆의 새 폴더에 저장한다."""
    path = Path(path)
    if not 0 < len(copies) <= MAX_COPIES:
        raise ValueError(f"한 번에 1부부터 {MAX_COPIES}부까지 만들 수 있습니다.")
    if not fields(path):
        raise ValueError("양식에 {{이름}} 처럼 적은 칸이 없습니다.")
    package, base = _load(path), path.with_name(f"{path.stem} 만든 문서")
    folder, n = base, 1
    while folder.exists():                          # 전에 만든 것과 섞이지 않게 늘 새 폴더에
        n += 1
        folder = base.with_name(f"{base.name} ({n})")
    for one in copies:
        name = forms.safe_name(str(one["name"]))[:80].strip(" .") or path.stem
        forms.save_new(fill(package, one["values"]), folder, f"{name}.hwpx")
    return {"folder": str(folder), "count": len(copies)}
