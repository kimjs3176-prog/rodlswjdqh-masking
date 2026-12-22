# SPDX-License-Identifier: AGPL-3.0-or-later
"""중복 파일 정리: 내용이 똑같은 파일을 찾고, 고른 것만 Windows 휴지통으로 옮긴다.

이름이 아니라 내용으로 견준다. 크기가 같은 파일만 골라 앞부분, 전체 순서로 확인하므로 빠르다.
지우기 직전에 남길 파일과 바이트까지 다시 견주고, 묶음마다 한 개는 반드시 남긴다.
휴지통이 없는 곳(네트워크 드라이브·USB 메모리)의 파일은 되돌릴 수 없어 건드리지 않는다.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import sys
import threading
from pathlib import Path
from typing import Callable

from . import filesearch

HEAD = 64 * 1024
CHUNK = 1024 * 1024
MAX_GROUPS = 1000                               # 화면에 보내는 묶음 수 (아낄 수 있는 용량이 큰 것부터)
# 프로그램이 쓰는 파일은 같은 것이 여러 곳에 있어야 돌아가므로 찾지 않는다
PROGRAM_EXTS = {".exe", ".dll", ".sys", ".ini", ".lnk", ".url", ".msi", ".ocx", ".drv", ".cfg", ".dat", ".pyd", ".pyc", ".so", ".jar", ".class"}
_COPY = re.compile(r"^(?:사본|복사본|copy of)\b|(?:-\s*)?(?:사본|복사본|\bcopy)\s*(?:\(\d+\))?$|\(\d{1,3}\)$", re.I)
_PASSING = {"downloads", "다운로드"}


def _rank(file: dict) -> tuple:
    """남기기 좋은 순서: 이름이 사본 같지 않고, 다운로드 폴더가 아니고, 먼저 만든 것."""
    stem = os.path.splitext(file["name"])[0].strip()
    parts = {p.casefold() for p in Path(file["folder"]).parts}
    return bool(_COPY.search(stem)), bool(parts & _PASSING), file["mtime"], len(file["path"]), file["path"]


def _hash(path: str, stop: threading.Event, limit: int = 0) -> bytes | None:
    """파일 내용의 지문. limit 가 있으면 앞부분만. 읽지 못하면 None."""
    digest = hashlib.blake2b(digest_size=20)
    try:
        with open(path, "rb") as f:
            if limit:
                digest.update(f.read(limit))
                return digest.digest()
            while chunk := f.read(CHUNK):
                if stop.is_set():
                    return None
                digest.update(chunk)
    except OSError:
        return None
    return digest.digest()


def _split(files: list[dict], key: Callable[[dict], object]) -> list[list[dict]]:
    """key 가 같은 것끼리 나눠 둘 이상인 묶음만. key 가 None 이면 뺀다."""
    groups: dict = {}
    for f in files:
        k = key(f)
        if k is not None:
            groups.setdefault(k, []).append(f)
    return [g for g in groups.values() if len(g) > 1]


def _distinct(files: list[dict]) -> list[dict]:
    """같은 파일을 가리키는 두 이름(하드 링크)은 지워도 용량이 줄지 않으므로 하나로 본다."""
    seen, out = set(), []
    for f in files:
        try:
            st = os.stat(f["path"])
        except OSError:
            continue
        ident = (st.st_dev, st.st_ino)
        if st.st_ino and ident in seen:
            continue
        seen.add(ident)
        out.append(f)
    return out


def find(folders, exts: tuple[str, ...] = (), min_size: int = 1, skip: tuple[str, ...] = (),
         progress: filesearch.Progress | None = None, note: Callable[[str, int, int], None] = lambda *_: None) -> list[list[dict]]:
    """내용이 같은 파일의 묶음. 묶음 안은 남기기 좋은 순서, 묶음끼리는 아낄 수 있는 용량이 큰 순서."""
    progress = progress or filesearch.Progress()
    stop = progress.stop
    skipped = tuple(os.path.normcase(os.path.abspath(s)) for s in skip)
    sizes: dict[int, list[dict]] = {}
    for name, folder, size, mtime, attrs in filesearch.walk(folders, progress=progress):
        ext = os.path.splitext(name)[1].lower()
        if size < max(1, min_size) or ext in PROGRAM_EXTS or (exts and ext not in exts):
            continue
        here = os.path.normcase(folder)
        if any(here == s or here.startswith(s + os.sep) for s in skipped):
            continue
        if attrs & filesearch.CLOUD_ONLY:       # 읽으면 원드라이브 등이 파일을 내려받기 시작한다
            progress.cloud += 1
            continue
        sizes.setdefault(size, []).append({"path": os.path.join(folder, name), "name": name, "folder": folder, "size": size, "mtime": mtime})
    same_size = [g for g in sizes.values() if len(g) > 1]
    total, done, found = sum(map(len, same_size)), 0, []
    for group in same_size:
        for heads in _split(_distinct(group), lambda f: _hash(f["path"], stop, HEAD)):
            if stop.is_set():
                return []
            whole = [heads] if heads[0]["size"] <= HEAD else _split(heads, lambda f: _hash(f["path"], stop))
            found += [sorted(g, key=_rank) for g in whole]
        done += len(group)
        note("내용을 견주는 중", done, total)
        if stop.is_set():
            return []
    return sorted(found, key=lambda g: (-g[0]["size"] * (len(g) - 1), g[0]["path"]))


def same_content(a: str, b: str) -> bool:
    """두 파일이 바이트까지 같은지 (지우기 직전 확인)."""
    with open(a, "rb") as x, open(b, "rb") as y:
        while True:
            p, q = x.read(CHUNK), y.read(CHUNK)
            if p != q:
                return False
            if not p:
                return True


# ---------------------------------------------------------------- 휴지통

def _bin_count(drive: str) -> int:
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]
        if ctypes.sizeof(ctypes.c_void_p) == 4:
            _pack_ = 1
            _layout_ = "ms"

    info = Info(cbSize=ctypes.sizeof(Info))
    return info.i64NumItems if ctypes.windll.shell32.SHQueryRecycleBinW(drive + "\\", ctypes.byref(info)) == 0 else -1


def _bin_off(drive: str) -> bool:
    """휴지통을 쓰지 않게 해 둔 PC 인지 (휴지통 속성의 '바로 제거', 회사 정책). 이때 지우면 되돌릴 수 없다."""
    import ctypes
    import winreg

    def read(root, key: str, name: str) -> int:
        try:
            with winreg.OpenKey(root, key) as k:
                return int(winreg.QueryValueEx(k, name)[0])
        except (OSError, ValueError, TypeError):
            return 0

    policy = r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
    if any(read(root, policy, "NoRecycleFiles") for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)):
        return True
    name = ctypes.create_unicode_buffer(64)
    if not ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(drive + "\\", name, 64):
        return False
    volume = name.value[name.value.find("{"):name.value.find("}") + 1]
    return bool(read(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume" + "\\" + volume, "NukeOnDelete"))


_checked: set[str] = set()                      # 휴지통으로 들어가는 것을 확인한 드라이브


def recycle(path: str) -> None:
    """파일을 Windows 휴지통으로. 되돌릴 수 없는 곳이면 지우지 않고 OSError."""
    if sys.platform != "win32":
        raise OSError("휴지통으로 옮기기는 Windows 에서만 됩니다")
    import ctypes
    from ctypes import wintypes

    path = os.path.abspath(path)
    drive = os.path.splitdrive(path)[0]
    if ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") != 3:      # DRIVE_FIXED: 네트워크·USB 메모리에는 휴지통이 없어 바로 지워진다
        raise OSError("휴지통이 없는 드라이브(네트워크·USB)라 그대로 두었습니다")
    if len(path) >= 260:
        raise OSError("경로가 너무 길어 휴지통으로 옮길 수 없습니다")

    if _bin_off(drive):
        raise OSError("이 PC 는 휴지통을 쓰지 않도록 설정되어 있어 그대로 두었습니다")

    class Operation(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p),
                    ("fFlags", wintypes.WORD), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", ctypes.c_void_p)]
        if ctypes.sizeof(ctypes.c_void_p) == 4:
            _pack_ = 1
            _layout_ = "ms"

    before = -1 if drive in _checked else _bin_count(drive)
    source = ctypes.create_unicode_buffer(path + "\0")               # 목록의 끝은 널 두 개
    # FO_DELETE, FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_WANTNUKEWARNING(휴지통에 못 넣고 아주 지워질 때는 Windows 가 묻는다)
    op = Operation(None, 3, ctypes.addressof(source), None, 0x40 | 0x10 | 0x4000, False, None, None)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code or op.fAnyOperationsAborted or os.path.exists(path):
        raise OSError("옮기지 못했습니다. 다른 프로그램에서 열려 있는지 확인해 주세요")
    if drive not in _checked:
        if before >= 0 and _bin_count(drive) <= before:
            raise PermanentDelete("이 PC 는 휴지통을 쓰지 않도록 설정되어 있어 파일이 바로 지워집니다. 나머지는 그대로 두었습니다")
        _checked.add(drive)


class PermanentDelete(OSError):
    """휴지통을 거치지 않고 지워졌다. 더 하면 안 된다."""


# ---------------------------------------------------------------- 화면이 맡기는 일

class Finder:
    """한 번에 하나만 돈다. 지울 수 있는 것은 마지막으로 찾은 묶음 안의 파일뿐이다."""

    def __init__(self, trash: Callable[[str], None] = recycle):
        self.trash = trash                      # 시험할 때 바꿔 끼운다
        self.job: dict | None = None
        self.groups: list[list[dict]] = []
        self.lock = threading.Lock()

    def _start(self, kind: str, work: Callable[[dict], None]) -> dict:
        with self.lock:
            if self.job and not self.job["done"]:
                raise ValueError("중복 파일을 찾거나 옮기는 중입니다. 끝난 뒤 다시 해 주세요.")
            job = self.job = {"id": secrets.token_hex(6), "kind": kind, "done": False, "progress": filesearch.Progress(), "phase": "", "at": 0, "of": 0,
                              "error": "", "result": None}

        def run() -> None:
            try:
                work(job)
            except Exception as e:              # noqa: BLE001 — 뜻밖의 문제도 화면이 끝난 줄 알아야 한다
                job["error"] = f"끝내지 못했습니다. ({type(e).__name__}: {e})"
            finally:
                job["done"] = True

        threading.Thread(target=run, daemon=True).start()
        return {"job": job["id"]}

    def scan(self, folders, exts: tuple[str, ...] = (), min_size: int = 1, skip: tuple[str, ...] = ()) -> dict:
        def work(job: dict) -> None:
            def note(phase: str, at: int, of: int) -> None:
                job.update(phase=phase, at=at, of=of)

            job["phase"] = "폴더를 훑는 중"
            self.groups = []
            groups = find(folders, exts, min_size, skip, job["progress"], note)
            self.groups = groups
            job["result"] = {"groups": groups[:MAX_GROUPS], "total": len(groups), "extra": sum(len(g) - 1 for g in groups),
                             "bytes": sum(g[0]["size"] * (len(g) - 1) for g in groups)}

        return self._start("scan", work)

    def clean(self, paths: list[str]) -> dict:
        """paths 를 휴지통으로. 묶음마다 고르지 않은 파일이 하나는 있어야 한다."""
        chosen = {p for p in paths if isinstance(p, str)}
        plan = []
        for group in self.groups:
            remove = [f for f in group if f["path"] in chosen]
            if remove and len(remove) == len(group):
                raise ValueError(f"‘{group[0]['name']}’ 묶음은 모두 골랐습니다. 한 개는 남겨 주세요.")
            if remove:
                plan.append((remove, [f for f in group if f["path"] not in chosen]))
        if not plan or sum(len(r) for r, _ in plan) != len(chosen):
            raise ValueError("찾은 목록에 없는 파일이 있습니다. 다시 찾은 뒤 골라 주세요.")

        def work(job: dict) -> None:
            moved, failed, size = [], [], 0
            job.update(phase="휴지통으로 옮기는 중", of=len(chosen))
            job["result"] = {"moved": moved, "failed": failed, "bytes": 0}
            for remove, keep in plan:
                for f in remove:
                    if job["progress"].stop.is_set():
                        break
                    try:
                        self._check(f["path"], [k["path"] for k in keep])
                        self.trash(f["path"])
                    except OSError as e:
                        failed.append({"path": f["path"], "name": f["name"], "why": str(e.strerror or e)})
                        if isinstance(e, PermanentDelete):
                            job["progress"].stop.set()
                    if not os.path.exists(f["path"]):
                        moved.append(f["path"])
                        size += f["size"]
                    job["at"] += 1
                    job["result"]["bytes"] = size
            gone = set(moved)
            self.groups = [g for g in ([f for f in g if f["path"] not in gone] for g in self.groups) if len(g) > 1]

        return self._start("clean", work)

    @staticmethod
    def _check(path: str, keep: list[str]) -> None:
        """남길 파일 가운데 하나가 지금도 있고 내용이 같은지. 아니면 OSError."""
        if not os.path.exists(path):
            raise OSError("이미 없는 파일입니다")
        for other in keep:
            try:
                if not os.path.samefile(path, other) and same_content(path, other):
                    return
            except OSError:
                continue
        raise OSError("찾은 뒤에 내용이 바뀌었거나 남길 파일이 없어져 그대로 두었습니다")

    def poll(self, job_id: str) -> dict:
        job = self.job
        if not job or job["id"] != job_id:
            return {"done": True, "stale": True}
        done, p = job["done"], job["progress"]
        return {"done": done, "kind": job["kind"], "phase": job["phase"], "at": job["at"], "of": job["of"], "scanned": p.scanned, "cloud": p.cloud,
                "stopped": p.stop.is_set(), "error": job["error"], "result": job["result"] if done else None}

    def stop(self) -> None:
        if self.job:
            self.job["progress"].stop.set()

    def busy(self) -> bool:
        return bool(self.job and not self.job["done"])
