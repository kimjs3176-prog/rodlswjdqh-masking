# SPDX-License-Identifier: AGPL-3.0-or-later
"""파일 찾기. 고른 폴더 아래에서 이름(과 원하면 내용)으로 파일을 찾는다."""

from __future__ import annotations

import fnmatch
import html
import importlib.util
import os
import re
import stat
import threading
import time
import unicodedata
import zipfile
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from .hwp import hwp_text
from .store import _CHOSUNG, chosung, split_joined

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
TEXT_EXTS = {".txt", ".csv", ".md", ".log", ".json", ".xml", ".html", ".htm", ".ini", ".py", ".sql", ".bat"}
ZIP_EXTS = {".docx", ".xlsx", ".xlsm", ".pptx", ".hwpx"}
# PDF 는 PyMuPDF 가 있을 때만 읽는다 (exe 와 실행.bat 에는 들어 있다)
PDF_OK = importlib.util.find_spec("pymupdf") is not None
CONTENT_EXTS = TEXT_EXTS | ZIP_EXTS | {".hwp"} | ({".pdf"} if PDF_OK else set())
MAX_CONTENT_BYTES = 20 * 1024 * 1024
MAX_DOCUMENT_BYTES = 150 * 1024 * 1024      # PDF·hwp 는 그림 때문에 파일이 커도 글은 적다
MAX_PDF_PAGES = 3000
_pdf_lock = threading.Lock()                # MuPDF 는 여러 스레드에서 한꺼번에 쓰면 안 된다


# 문단·칸이 끝나는 꼬리표: 여기서 줄을 바꿔야 앞뒤 글자가 붙지 않는다
_BREAKS = re.compile(r"</(?:w:p|a:p|hp:p|text:p|si|c|row)>|<(?:w:br|w:tab|hp:lineBreak)\s*/>")
# 본문이 아닌 것(만든 프로그램 이름, 꾸밈새 등): 여기서 찾으면 'microsoft' 가 모든 문서에서 나온다
_ZIP_SKIP = ("docprops/", "[content_types].xml", "_rels/", "word/theme/", "word/styles", "word/fonttable", "word/settings",
             "xl/theme/", "xl/styles", "ppt/theme/", "ppt/slidemasters/", "ppt/slidelayouts/", "customxml/", "meta-inf/")


def content_limit(ext: str) -> int:
    return MAX_DOCUMENT_BYTES if ext in (".pdf", ".hwp") else MAX_CONTENT_BYTES


def pdf_text(path: str) -> str:
    """PDF 의 글자. 스캔한(그림뿐인) 쪽과 암호가 걸린 문서는 읽지 못한다."""
    import pymupdf

    with _pdf_lock:
        pymupdf.TOOLS.mupdf_display_errors(False)
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                return ""
            return "\n".join(doc[i].get_text() for i in range(min(doc.page_count, MAX_PDF_PAGES)))
# 찾을 일이 거의 없고 파일만 많은 폴더 (직접 고른 폴더는 그대로 찾는다)
SKIP_DIRS = {"windows", "$recycle.bin", "system volume information", "appdata", "node_modules", "program files",
             "program files (x86)", "programdata", "__pycache__"}
MAX_HITS = 3000
# 클라우드에만 있는 파일(FILE_ATTRIBUTE_OFFLINE, RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS)
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000


@dataclass
class Hit:
    path: str
    name: str
    folder: str
    size: int
    mtime: float
    where: str = "이름"      # "이름" 또는 "내용"
    snippet: str = ""        # 내용에서 찾았을 때 그 둘레의 글


@dataclass
class Progress:
    """찾는 동안 화면에 보여 줄 숫자. 찾기 스레드가 고치고 화면이 읽는다."""
    scanned: int = 0
    truncated: bool = False
    cloud: int = 0           # 클라우드에만 있어 내용을 읽지 않은 파일 수
    stop: threading.Event = field(default_factory=threading.Event)


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


class Matcher:
    """찾을 말을 한 번 풀어 두고 파일 이름마다 견준다.

    낱말은 모두 들어 있어야 한다. `*`·`?` 가 있으면 이름 전체와 견주고(*.hwp, 보고서*),
    첫소리만 적으면 첫소리로 견주고(ㅊㅈㅂㄱㅅ → 출장보고서), `-낱말` 은 그 말이 든 파일을 뺀다.
    """

    def __init__(self, text: str):
        self.plain: list[str] = []          # 이름(또는 내용)에 들어 있어야 하는 말
        self.wild: list[re.Pattern] = []
        self.initials: list[str] = []
        self.exclude: list[str] = []
        for word in _norm(text).split():
            if word.startswith("-") and len(word) > 1:
                self.exclude.append(word[1:])
            elif "*" in word or "?" in word:
                self.wild.append(re.compile(fnmatch.translate(word.replace("[", "[[]"))))     # [붙임1]* 의 [ 는 글자 그대로
            elif all(ch in _CHOSUNG for ch in split_joined(word)):
                self.initials.append(split_joined(word))
            else:
                self.plain.append(word)

    def allows(self, name: str) -> bool:
        """이름으로만 따지는 조건(빼는 말, * 무늬). 내용에서 찾을 때도 지킨다."""
        return not any(word in name for word in self.exclude) and all(p.match(name) for p in self.wild)

    def first(self, name: str, first: str | None = None) -> bool:
        """첫소리로 적은 말이 이름에 모두 있는지."""
        if not self.initials:
            return True
        if first is None:
            first = chosung(name).replace(" ", "")
        return all(word in first for word in self.initials)

    def name(self, name: str, first: str | None = None) -> bool:
        """name 은 _norm 을 거친 파일 이름. first 는 미리 구해 둔 첫소리(없으면 여기서 구한다)."""
        if not self.allows(name):
            return False
        for word in self.plain:
            if word not in name:
                return False
        return self.first(name, first)


def name_matches(name: str, words: list[str]) -> bool:
    return Matcher(" ".join(words)).name(_norm(name))


def snippet(text: str, words: list[str], width: int = 46) -> str:
    """내용에서 찾은 말 둘레의 글 한 토막."""
    flat = re.sub(r"\s+", " ", unicodedata.normalize("NFC", text))
    low = flat.casefold()
    at = min((i for i in (low.find(w) for w in words) if i >= 0), default=-1)
    if at < 0 or len(low) != len(flat):
        return flat[:width * 2].strip()
    start = max(0, at - width)
    end = min(len(flat), at + width + width // 2)
    return ("…" if start else "") + flat[start:end].strip() + ("…" if end < len(flat) else "")


def read_text(path: str) -> str:
    """파일에서 글자를 꺼낸다. 읽을 수 없으면 빈 글."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in ZIP_EXTS:
            parts = []
            total = 0
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    inner = info.filename.lower()
                    if not inner.endswith(".xml") or info.file_size > MAX_CONTENT_BYTES or inner.startswith(_ZIP_SKIP):
                        continue
                    total += info.file_size
                    if total > MAX_CONTENT_BYTES * 2:
                        break
                    xml = z.read(info).decode("utf-8", "ignore")
                    parts.append(html.unescape(re.sub(r"<[^>]+>", "", _BREAKS.sub("\n", xml))))
            return "\n".join(parts)
        if ext == ".hwp":
            return hwp_text(path)
        if ext == ".pdf" and PDF_OK:
            return pdf_text(path)
        if ext in TEXT_EXTS:
            with open(path, "rb") as f:
                data = f.read(MAX_CONTENT_BYTES)
            if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                return data.decode("utf-16", "ignore")
            try:
                return data.decode("utf-8-sig")
            except UnicodeDecodeError:
                return data.decode("cp949", "ignore")
    except Exception:                       # noqa: BLE001 — 망가진 파일 하나 때문에 찾기가 멈추면 안 된다
        pass
    return ""


class TextCache:
    """한 번 꺼낸 글을 기억해 둔다. 말을 바꿔 다시 찾을 때 파일을 또 풀지 않아 빨라진다 (프로그램을 끄면 사라진다)."""

    def __init__(self, limit: int = 30_000_000, each: int = 2_000_000):
        self.limit, self.each = limit, each     # 글자 수: 전체, 파일 하나
        self.items: OrderedDict[str, tuple[float, int, str]] = OrderedDict()
        self.total = 0
        self._lock = threading.Lock()

    def get(self, path: str, mtime: float, size: int) -> str:
        with self._lock:
            kept = self.items.get(path)
            if kept and kept[:2] == (mtime, size):
                self.items.move_to_end(path)
                return kept[2]
        text = read_text(path)
        if text and len(text) <= self.each:         # 빈 글은 못 읽은 것일 수 있다(다른 프로그램이 쓰는 중): 다음에 다시 읽는다
            with self._lock:
                old = self.items.pop(path, None)
                self.total += len(text) - (len(old[2]) if old else 0)
                self.items[path] = (mtime, size, text)
                while self.total > self.limit and self.items:
                    self.total -= len(self.items.popitem(last=False)[1][2])
        return text


_texts = TextCache()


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


def walk(folders, recursive: bool = True, hidden: bool = False, progress: Progress | None = None):
    """폴더 아래의 파일을 (이름, 폴더, 크기, 고친 때, Windows 파일 속성) 으로 하나씩 내놓는다."""
    progress = progress or Progress()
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
                info = entry.stat()
            except OSError:
                continue
            progress.scanned += 1
            yield entry.name, folder, info.st_size, info.st_mtime, getattr(info, "st_file_attributes", 0)
        stack.extend(reversed(subdirs))


def search(folders, text: str = "", exts: tuple[str, ...] = (), since: float | None = None, content: bool = False,
           recursive: bool = True, hidden: bool = False, progress: Progress | None = None) -> Iterator[Hit]:
    """조건에 맞는 파일을 찾는 대로 하나씩 내놓는다.

    text 는 Matcher 의 규칙대로 이름과 견준다. content 가 켜져 있으면 이름에 없어도
    파일 내용에 모두 들어 있으면 찾는다. since 는 이 시각 뒤에 고친 파일만.
    """
    progress = progress or Progress()
    matcher = Matcher(text)
    words = matcher.plain
    exts = tuple(e.lower() for e in exts)
    found = 0
    for name, folder, size, mtime, attrs in walk(folders, recursive, hidden, progress):
        ext = os.path.splitext(name)[1].lower()
        if (exts and ext not in exts) or (since is not None and mtime < since):
            continue
        norm = _norm(name)
        where = clip = ""
        if matcher.name(norm):
            where = "이름"
        elif (content and words and ext in CONTENT_EXTS and size <= content_limit(ext) and matcher.allows(norm)
              and matcher.first(norm)):
            if attrs & CLOUD_ONLY:              # 읽으면 원드라이브 등이 파일을 내려받기 시작한다
                progress.cloud += 1
                continue
            raw = _texts.get(os.path.join(folder, name), mtime, size)
            body = _norm(raw)
            inside = [w for w in words if w in body]
            if inside and all(w in norm or w in body for w in words):      # 낱말마다 이름이나 내용 어느 쪽에든 있으면 된다
                where, clip = "내용", snippet(raw, inside)
        if not where:
            continue
        yield Hit(os.path.join(folder, name), name, folder, size, mtime, where, clip)
        found += 1
        if found >= MAX_HITS:
            progress.truncated = True
            return


class Index:
    """파일 이름 색인. 폴더를 한 번 훑어 두고, 글자를 칠 때마다 여기서 바로 찾는다."""

    MAX_AGE = 600           # 이만큼(초) 지나면 다음에 찾을 때 뒤에서 다시 훑는다
    STALE = 30              # 찾은 것이 없을 때는 이만큼만 지났어도 다시 훑는다

    def __init__(self):
        self.entries: list[tuple] = []      # (견줄 이름, 이름, 폴더 번호, 크기, 고친 때, 확장자)
        self._initials: tuple[list, list[str]] = ([], [])     # 첫소리로 찾을 때 한 번 구해 두고 다시 쓴다
        self.dirs: list[str] = []
        self.folders: tuple[str, ...] = ()
        self.building = False
        self.built_at = 0.0
        self.progress = Progress()
        self.gone: set[str] = set()         # 색인을 만든 뒤 지운 파일
        self._moves: list[str] = []      # 다시 훑는 동안 옮긴 파일. 새 목록에도 옮겨 적는다
        self._lock = threading.Lock()
        self._initials_lock = threading.Lock()

    def ensure(self, folders, refresh: bool = False) -> None:
        """색인이 없거나 폴더가 바뀌었거나 오래됐으면 뒤에서 새로 만든다."""
        folders = tuple(_roots(folders))
        with self._lock:
            changed = folders != self.folders
            if self.building and not changed:
                return
            if not (changed or refresh or time.time() - self.built_at > self.MAX_AGE):
                return
            self.progress.stop.set()            # 폴더가 바뀌어 하던 것을 버린다
            self.progress = progress = Progress()
            self.folders, self.building = folders, True
            self._moves = []
            if changed:
                self.entries, self.dirs = [], []
        threading.Thread(target=self._build, args=(folders, progress, changed), daemon=True).start()

    def _build(self, folders, progress: Progress, publish_as_it_goes: bool) -> None:
        # 처음 만들 때는 훑는 대로 찾을 수 있게 바로 내놓고, 다시 만들 때는 다 만든 뒤 바꿔 끼운다
        entries, dirs = (self.entries, self.dirs) if publish_as_it_goes else ([], [])
        last, at = None, 0
        for name, folder, size, mtime, _ in walk(folders, progress=progress):
            if folder != last:
                with self._lock:                # 그사이 파일을 옮기면 moved() 도 같은 목록에 폴더를 더한다
                    dirs.append(folder)
                    at = len(dirs) - 1
                last = folder
            entries.append((_norm(name), name, at, size, mtime, os.path.splitext(name)[1].lower()))
        with self._lock:
            if progress is not self.progress:
                return                          # 그사이 다른 폴더로 새로 시작했다
            self.entries, self.dirs = entries, dirs
            self.building, self.built_at = False, time.time()
            self.gone = {p for p in self.gone if not os.path.exists(p)}
            for new in self._moves:
                self._put(new)

    def forget(self, paths) -> None:
        """지운 파일은 폴더를 다시 훑기 전에도 나오지 않게 한다."""
        with self._lock:
            self.gone = self.gone | set(paths)

    def moved(self, old: str, new: str) -> None:
        """옮긴 파일은 폴더를 다시 훑기 전에도 새 자리로 나오게 한다."""
        with self._lock:
            self.gone = (self.gone - {new}) | {old}
            if self.building:
                self._moves.append(new)
            self._put(new)

    def _put(self, path: str) -> None:
        """목록에 없으면 한 줄 더한다 (되돌린 것은 원래 줄이 남아 있기도 하다). 잠근 채로 부른다."""
        folder, name = os.path.split(path)
        inside = any(folder == f or folder.startswith(f.rstrip(os.sep) + os.sep) for f in self.folders)
        if inside and os.path.exists(path) and not any(e[1] == name and self.dirs[e[2]] == folder for e in self.entries):
            st = os.stat(path)
            self.dirs.append(folder)
            self.entries.append((_norm(name), name, len(self.dirs) - 1, st.st_size, st.st_mtime, os.path.splitext(name)[1].lower()))

    def wait(self, timeout: float = 30) -> None:
        end = time.time() + timeout
        while self.building and time.time() < end:
            time.sleep(0.01)

    def find(self, text: str = "", exts: tuple[str, ...] = (), since: float | None = None, sort: str = "new",
             limit: int = 200) -> dict:
        matcher = Matcher(text)
        entries, dirs, gone = self.entries, self.dirs, self.gone
        if "\0" in text:                           # 찾을 말 없이 색인 상태만 묻는다
            return {"hits": [], "total": 0, "counts": {}, "indexed": len(entries), "building": self.building,
                    "built_at": self.built_at}
        groups = {ext: kind for kind, kind_exts in TYPES.items() for ext in kind_exts}
        counts: dict[str, int] = {}
        found = []
        exts = tuple(e.lower() for e in exts)
        count = len(entries)                        # 훑는 중이면 지금까지 모인 만큼만
        firsts = None
        if matcher.initials:
            with self._initials_lock:               # 글자를 빨리 치면 여러 요청이 한꺼번에 온다 — 한 번에 하나만 채운다
                owner, firsts = self._initials
                if owner is not entries:
                    firsts = []
                    self._initials = (entries, firsts)
                for i in range(len(firsts), count):
                    firsts.append(chosung(entries[i][0]).replace(" ", ""))
        for i in range(count):
            entry = entries[i]
            if since is not None and entry[4] < since:
                continue
            if not matcher.name(entry[0], firsts[i] if firsts else None):
                continue
            if gone and os.path.join(dirs[entry[2]], entry[1]) in gone:
                continue
            kind = groups.get(entry[5])
            if kind:
                counts[kind] = counts.get(kind, 0) + 1
            counts[""] = counts.get("", 0) + 1
            if not exts or entry[5] in exts:
                found.append(entry)
        key = {"name": lambda e: e[0], "size": lambda e: -e[3]}.get(sort, lambda e: -e[4])
        found.sort(key=key)
        if not found and not self.building and self.folders and time.time() - self.built_at > self.STALE:
            self.ensure(self.folders, refresh=True)     # 방금 만든 파일일 수 있다: 뒤에서 다시 훑고, 화면은 곧 다시 묻는다
        hits = [{"path": os.path.join(dirs[e[2]], e[1]), "name": e[1], "folder": dirs[e[2]], "size": e[3], "mtime": e[4],
                 "where": "이름", "snippet": ""} for e in found[:limit]]
        return {"hits": hits, "total": len(found), "counts": counts, "indexed": len(entries), "building": self.building,
                "built_at": self.built_at}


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
