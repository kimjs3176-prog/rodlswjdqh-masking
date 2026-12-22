# SPDX-License-Identifier: AGPL-3.0-or-later
"""찾은 파일을 다른 폴더로 옮긴다. 바로 옮기거나, 탐색기의 '잘라내기'처럼 클립보드에 올려 아무 폴더에나 붙여 넣게 한다."""

from __future__ import annotations

import errno
import json
import os
import re
import secrets
import shutil
import stat
import struct
import subprocess
import sys
import time


class NameTaken(OSError):
    """옮길 폴더에 같은 이름이 있다."""


def _free(folder: str, name: str) -> str:
    stem, ext = os.path.splitext(name)
    n = 2
    while os.path.lexists(os.path.join(folder, f"{stem} ({n}){ext}")):
        n += 1
    return os.path.join(folder, f"{stem} ({n}){ext}")


def move_file(path: str, folder: str, number: bool = False) -> str:
    """파일을 folder 로 옮기고 새 경로를 돌려준다. 있는 파일은 절대 덮어쓰지 않는다 (number 면 '이름 (2)')."""
    path, folder = os.path.abspath(path), os.path.abspath(folder)
    if not os.path.isdir(folder):
        raise OSError("옮길 폴더를 찾을 수 없습니다")
    if os.path.samefile(os.path.dirname(path), folder):
        raise OSError("이미 그 폴더에 있는 파일입니다")
    dest = os.path.join(folder, os.path.basename(path))
    if os.path.lexists(dest):
        if not number:
            raise NameTaken("옮길 폴더에 같은 이름의 파일이 있습니다")
        dest = _free(folder, os.path.basename(path))
    try:
        try:
            os.rename(path, dest)               # 윈도의 rename 은 있는 파일을 덮어쓰지 않는다
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            _across(path, dest)                 # 다른 드라이브
    except FileExistsError:
        raise NameTaken("옮길 폴더에 같은 이름의 파일이 있습니다") from None
    except PermissionError:
        raise OSError("옮기지 못했습니다. 파일이 다른 프로그램에서 열려 있거나 그 폴더에 쓸 권한이 없습니다") from None
    return dest


_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_KEPT = re.compile(r"(?i)^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$")        # 윈도우가 장치 이름으로 쓰는 말


def rename_file(path: str, name: str) -> str:
    """같은 폴더 안에서 이름만 바꾼다. 있는 파일은 덮어쓰지 않는다."""
    path, name = os.path.abspath(path), name.strip()
    if not name or name in (".", "..") or name.endswith("."):
        raise OSError("쓸 수 없는 이름입니다")
    if _BAD.search(name):
        raise OSError('이름에 \\ / : * ? " < > | 는 쓸 수 없습니다')
    if _KEPT.match(name):
        raise OSError("윈도우가 따로 쓰는 이름이라 붙일 수 없습니다")
    dest = os.path.join(os.path.dirname(path), name)
    if dest == path:
        return path
    same = os.path.lexists(dest) and os.path.samefile(path, dest)            # 큰 글자·작은 글자만 바꾼 것
    if os.path.lexists(dest) and not same:
        raise NameTaken("같은 이름의 파일이 있습니다")
    try:
        os.rename(path, dest)
    except FileExistsError:
        raise NameTaken("같은 이름의 파일이 있습니다") from None
    except PermissionError:
        raise OSError("이름을 바꾸지 못했습니다. 파일이 다른 프로그램에서 열려 있거나 권한이 없습니다") from None
    except OSError as e:
        raise OSError("이름이 너무 길거나 쓸 수 없는 글자가 있습니다" if e.errno in (errno.ENAMETOOLONG, errno.EINVAL) else str(e.strerror or e)) from None
    return dest


def _remove(path: str) -> None:
    """지운다. 윈도우는 읽기 전용 파일을 지우지 못하므로 그 표시를 먼저 푼다."""
    mode = os.stat(path).st_mode
    if not mode & stat.S_IWRITE:
        os.chmod(path, mode | stat.S_IWRITE)
    try:
        os.remove(path)
    except OSError:
        os.chmod(path, mode)
        raise


def _across(path: str, dest: str) -> None:
    """복사가 온전히 끝난 뒤에만 원래 파일을 지운다. 지우지 못하면 사본을 거두어 둘로 늘지 않게 한다."""
    part = os.path.join(os.path.dirname(dest), f".{secrets.token_hex(6)}.part")
    try:
        shutil.copy2(path, part)
        if os.path.getsize(part) != os.path.getsize(path):
            raise OSError("복사가 끝까지 되지 않아 옮기지 않았습니다")
        os.rename(part, dest)
        try:
            _remove(path)
        except OSError:
            _remove(dest)
            raise
    finally:
        if os.path.exists(part):
            os.remove(part)


def drop_files(paths: list[str]) -> bytes:
    """클립보드 형식 CF_HDROP: 머리(DROPFILES) 뒤에 널로 끝나는 경로들."""
    return struct.pack("<IiiII", 20, 0, 0, 0, 1) + ("\0".join(paths) + "\0\0").encode("utf-16-le")


def cut(paths: list[str], copy: bool = False) -> None:
    """탐색기의 '잘라내기'(copy 면 '복사')와 같게 클립보드에 올린다. 붙여 넣기 전까지 파일은 그대로 있다."""
    if sys.platform != "win32":
        raise OSError("잘라내기는 Windows 에서만 됩니다")
    import ctypes
    from ctypes import wintypes

    user, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    user.CreateWindowExW.restype = wintypes.HWND
    user.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user.DestroyWindow.argtypes = user.OpenClipboard.argtypes = [wintypes.HWND]
    user.SetClipboardData.restype, user.SetClipboardData.argtypes = wintypes.HANDLE, [wintypes.UINT, wintypes.HANDLE]
    user.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    kernel.GlobalAlloc.restype, kernel.GlobalAlloc.argtypes = wintypes.HGLOBAL, [wintypes.UINT, ctypes.c_size_t]
    kernel.GlobalLock.restype, kernel.GlobalLock.argtypes = wintypes.LPVOID, [wintypes.HGLOBAL]
    kernel.GlobalUnlock.argtypes = kernel.GlobalFree.argtypes = [wintypes.HGLOBAL]

    def put(kind: int, data: bytes) -> None:
        block = kernel.GlobalAlloc(0x0002, len(data))                    # GMEM_MOVEABLE
        if not block:
            raise OSError("클립보드에 올릴 자리를 얻지 못했습니다")
        ctypes.memmove(kernel.GlobalLock(block), data, len(data))
        kernel.GlobalUnlock(block)
        if not user.SetClipboardData(kind, block):                       # 성공하면 이 자리는 Windows 가 맡는다
            kernel.GlobalFree(block)
            raise OSError("클립보드에 올리지 못했습니다")

    owner = user.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, wintypes.HWND(-3), None, None, None)      # 주인 창이 있어야 올릴 수 있다 (HWND_MESSAGE)
    try:
        for _ in range(10):                     # 다른 프로그램이 잠깐 잡고 있을 수 있다
            if user.OpenClipboard(owner):
                break
            time.sleep(0.05)
        else:
            raise OSError("다른 프로그램이 클립보드를 쓰고 있습니다. 잠시 뒤 다시 눌러 주세요")
        try:
            user.EmptyClipboard()
            put(user.RegisterClipboardFormatW("Preferred DropEffect"), struct.pack("<I", 5 if copy else 2))        # 2 = 옮기기, 5 = 복사·연결
            put(15, drop_files([os.path.abspath(p) for p in paths]))                 # CF_HDROP
        except OSError:
            user.EmptyClipboard()               # 반쯤 올라간 것이 '복사'로 붙지 않게
            raise
        finally:
            user.CloseClipboard()
    finally:
        if owner:
            user.DestroyWindow(owner)


# ---------------------------------------------------------------- 열려 있는 탐색기 창

_LIST = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
         "$r=@(foreach($w in (New-Object -ComObject Shell.Application).Windows()){try{$p=$w.Document.Folder.Self.Path;"
         "if($p -and (Test-Path -LiteralPath $p -PathType Container)){@{hwnd=[int64]$w.HWND;path=$p}}}catch{}});"
         "ConvertTo-Json -Compress @{folders=$r;desktop=[Environment]::GetFolderPath('Desktop')}")


EXPLORER = ("CabinetWClass", "ExploreWClass", "Progman", "WorkerW")      # 폴더 창 둘과 바탕 화면


def open_folders() -> dict:
    """{folders: [{hwnd, path}], desktop}. 탐색기 창 하나에 탭이 여럿이면 같은 hwnd 로 여러 줄이다."""
    if sys.platform != "win32":
        return {"folders": [], "desktop": ""}
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _LIST], capture_output=True, timeout=20, creationflags=0x08000000)      # 창을 띄우지 않는다
        got = json.loads(done.stdout.decode("utf-8-sig", "replace"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"folders": [], "desktop": ""}
    folders = got.get("folders") or []
    return {"folders": [folders] if isinstance(folders, dict) else folders, "desktop": got.get("desktop") or ""}


def window_at_cursor() -> tuple[int, str, str]:
    """마우스가 놓인 창 (hwnd, 종류, 제목). 놓자마자 불러야 한다."""
    if sys.platform != "win32":
        return 0, "", ""
    import ctypes
    from ctypes import wintypes

    user = ctypes.WinDLL("user32")
    user.WindowFromPoint.argtypes, user.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user.GetAncestor.argtypes, user.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    user.GetClassNameW.argtypes = user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    point = wintypes.POINT()
    user.GetCursorPos(ctypes.byref(point))
    hwnd = user.GetAncestor(user.WindowFromPoint(point), 2)              # GA_ROOT
    kind, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(512)
    user.GetClassNameW(hwnd, kind, 256)
    user.GetWindowTextW(hwnd, title, 512)
    return int(hwnd or 0), kind.value, title.value


def folders_under(window: tuple[int, str, str], opened: dict) -> list[str]:
    """그 창이 보여 주는 폴더. 탭이 여럿이면 제목에 이름이 있는 것(보고 있는 탭)을 앞에 둔다."""
    hwnd, kind, title = window
    if kind in ("Progman", "WorkerW"):
        return [opened["desktop"]] if opened["desktop"] else []
    paths = list(dict.fromkeys(f["path"] for f in opened["folders"] if f["hwnd"] == hwnd and hwnd))
    return sorted(paths, key=lambda p: (os.path.basename(p.rstrip("\\/")) or p) not in title)
