# SPDX-License-Identifier: AGPL-3.0-or-later
"""파일 찾기. 고른 폴더 아래에서 이름(과 원하면 내용)으로 파일을 찾는다."""

from __future__ import annotations

import fnmatch
import html
import os
import re
import stat
import threading
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

# 화면의 '종류' 목록
TYPES: dict[str, tuple[str, ...]] = {
    "모든 파일": (),
    "문서 (한글·워드·PDF·글)": (".hwp", ".hwpx", ".doc", ".docx", ".pdf", ".txt", ".rtf", ".odt", ".md"),
    "엑셀": (".xls", ".xlsx", ".xlsm", ".csv"),
    "파워포인트": (".ppt", ".pptx"),
    "그림": (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"),
    "압축 파일": (".zip", ".7z", ".egg", ".alz", ".rar"),
}
# 내용을 읽을 수 있는 형식
TEXT_EXTS = {".txt", ".csv", ".md", ".log", ".json", ".xml", ".html", ".htm", ".ini", ".py", ".sql", ".bat", ".rtf"}
ZIP_EXTS = {".docx", ".xlsx", ".xlsm", ".pptx", ".hwpx"}
CONTENT_EXTS = TEXT_EXTS | ZIP_EXTS
MAX_CONTENT_BYTES = 20 * 1024 * 1024
# 찾을 일이 거의 없고 파일만 많은 폴더 (직접 고른 폴더는 그대로 찾는다)
SKIP_DIRS = {"windows", "$recycle.bin", "system volume information", "appdata", "node_modules", "program files",
             "program files (x86)", "programdata", "__pycache__"}
MAX_HITS = 3000


@dataclass
class Hit:
    path: str
    name: str
    folder: str
    size: int
    mtime: float
    where: str = "이름"      # "이름" 또는 "내용"


@dataclass
class Progress:
    """찾는 동안 화면에 보여 줄 숫자. 찾기 스레드가 고치고 화면이 읽는다."""
    scanned: int = 0
    truncated: bool = False
    stop: threading.Event = field(default_factory=threading.Event)


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def name_matches(name: str, words: list[str]) -> bool:
    """낱말이 모두 이름에 들어 있는지. * 와 ? 가 있는 낱말은 이름 전체와 견준다 (예: *.hwp, 보고서*)."""
    name = _norm(name)
    for word in words:
        if "*" in word or "?" in word:
            if not fnmatch.fnmatchcase(name, word):
                return False
        elif word not in name:
            return False
    return True


def read_text(path: str) -> str:
    """파일에서 글자를 꺼낸다. 읽을 수 없으면 빈 글."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in ZIP_EXTS:
            parts = []
            total = 0
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    if not info.filename.lower().endswith(".xml") or info.file_size > MAX_CONTENT_BYTES:
                        continue
                    total += info.file_size
                    if total > MAX_CONTENT_BYTES * 2:
                        break
                    xml = z.read(info).decode("utf-8", "ignore")
                    parts.append(html.unescape(re.sub(r"<[^>]+>", "", xml)))
            return "\n".join(parts)
        if ext in TEXT_EXTS:
            with open(path, "rb") as f:
                data = f.read(MAX_CONTENT_BYTES)
            if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                return data.decode("utf-16", "ignore")
            try:
                return data.decode("utf-8-sig")
            except UnicodeDecodeError:
                return data.decode("cp949", "ignore")
    except (OSError, zipfile.BadZipFile, KeyError, RuntimeError, ValueError):
        pass
    return ""


def _is_hidden(entry: os.DirEntry) -> bool:
    if entry.name.startswith("."):
        return True
    try:
        attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attrs & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM))


def _roots(folders) -> list[str]:
    """겹치는 폴더(한 폴더가 다른 폴더 안에 있음)는 바깥 것만 남긴다."""
    paths = []
    for folder in folders:
        try:
            p = Path(folder).resolve()
        except OSError:
            continue
        if p.is_dir() and p not in paths:
            paths.append(p)
    return [str(p) for p in paths if not any(o != p and o in p.parents for o in paths)]


def search(folders, text: str = "", exts: tuple[str, ...] = (), since: float | None = None, content: bool = False,
           recursive: bool = True, hidden: bool = False, progress: Progress | None = None) -> Iterator[Hit]:
    """조건에 맞는 파일을 찾는 대로 하나씩 내놓는다.

    text 는 띄어 쓴 낱말이 모두 이름에 들어 있어야 한다. content 가 켜져 있으면 이름에 없어도
    파일 내용에 모두 들어 있으면 찾는다. since 는 이 시각 뒤에 고친 파일만.
    """
    progress = progress or Progress()
    words = _norm(text).split()
    plain = [w.replace("*", "").replace("?", "") for w in words]
    plain = [w for w in plain if w]
    exts = tuple(e.lower() for e in exts)
    found = 0
    stack = _roots(folders)[::-1]
    while stack:
        if progress.stop.is_set():
            return
        folder = stack.pop()
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name.casefold())
        except OSError:
            continue       # 권한이 없는 폴더 등
        subdirs = []
        for entry in entries:
            if progress.stop.is_set():
                return
            try:
                if entry.is_symlink() or (not hidden and _is_hidden(entry)):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if recursive and entry.name.casefold() not in SKIP_DIRS:
                        subdirs.append(entry.path)
                    continue
                if not entry.is_file(follow_symlinks=False) or entry.name.startswith("~$"):
                    continue
                progress.scanned += 1
                ext = os.path.splitext(entry.name)[1].lower()
                if exts and ext not in exts:
                    continue
                info = entry.stat()
                if since is not None and info.st_mtime < since:
                    continue
                where = "이름"
                if not name_matches(entry.name, words):
                    if not (content and plain and ext in CONTENT_EXTS and info.st_size <= MAX_CONTENT_BYTES):
                        continue
                    body = _norm(read_text(entry.path))
                    if not all(w in body for w in plain):
                        continue
                    where = "내용"
            except OSError:
                continue
            yield Hit(entry.path, entry.name, folder, info.st_size, info.st_mtime, where)
            found += 1
            if found >= MAX_HITS:
                progress.truncated = True
                return
        stack.extend(reversed(subdirs))


def default_folders() -> list[str]:
    """처음 켰을 때 찾을 폴더: 바탕 화면·문서·다운로드 (있는 것만)."""
    home = Path.home()
    candidates = [home / n for n in ("Desktop", "Documents", "Downloads", "바탕 화면", "문서", "다운로드")]
    one = os.environ.get("OneDrive")
    if one:
        candidates += [Path(one) / n for n in ("Desktop", "Documents", "바탕 화면", "문서")]
    found = [str(p) for p in candidates if p.is_dir()]
    return found or [str(home)]


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return ""
