# SPDX-License-Identifier: AGPL-3.0-or-later
"""한글(워드프로세서) 창에 글을 넣고, 거기서 고른 글을 가져온다. 사람이 하듯 그 창을 앞으로 부르고 Ctrl+V·Ctrl+C 를 누른다.

글은 화면이 먼저 클립보드에 복사해 둔다. 그래서 창을 찾지 못하거나 누르기가 막혀도 사람이 Ctrl+V 로 이어서 넣을 수 있다.
"""

from __future__ import annotations

import re
import sys
import threading
import time

PROGRAMS = frozenset({"hwp.exe"})               # 보기 전용(HwpViewer)에는 넣을 수 없다
MAX_TEXT = 100_000
_one = threading.Lock()


class HangulError(Exception):
    """화면에 그대로 보여 줄 오류."""


def ready() -> bool:
    return sys.platform == "win32"


def doc_name(title: str) -> str:
    """'계획(안).hwpx [C:\\문서\\] - 한글' → '계획(안).hwpx'"""
    name = re.sub(r"[\s*]*(?:\[[^\[\]]*\])?\s*-\s*[^-\[\]]{1,12}$", "", title).strip(" *")          # * 는 저장하지 않은 문서의 표시
    return name or title.strip()


def same_text(a: str, b: str) -> bool:
    return a.replace("\r\n", "\n").replace("\r", "\n") == b.replace("\r\n", "\n").replace("\r", "\n")


def where(programs=PROGRAMS) -> str:
    """글이 들어갈 문서의 이름. 열린 한글이 없으면 빈 글."""
    if not ready():
        return ""
    desk = _Desk()
    window = desk.find(programs)
    return doc_name(desk.title(window)) if window else ""


def paste(text: str, programs=PROGRAMS) -> str:
    """클립보드에 있는 text 를 마지막에 쓴 한글 창의 커서 자리에 붙여 넣는다. 넣은 문서의 이름을 돌려준다."""
    with _turn():
        desk = _Desk()
        window = desk.ready_window(programs)
        if not same_text(desk.clipboard(), text):          # 그 사이 다른 것이 복사되었으면 엉뚱한 글이 들어간다
            raise HangulError("복사한 글이 바뀌어 넣지 않았습니다. 다시 눌러 주세요.")
        name = doc_name(desk.title(window))
        desk.front(window)
        desk.press(window, "V")
        return name


def take(programs=PROGRAMS) -> str:
    """한글에서 고른(블록으로 잡은) 글을 복사해 온다. 끝나면 쓰던 창으로 돌아온다."""
    with _turn():
        desk = _Desk()
        window, back = desk.ready_window(programs), desk.user.GetForegroundWindow()
        before = desk.user.GetClipboardSequenceNumber()
        desk.front(window)
        try:
            desk.press(window, "C")
            end = time.monotonic() + 2
            while desk.user.GetClipboardSequenceNumber() == before:
                if time.monotonic() > end:
                    raise HangulError("한글에서 고른 글이 없습니다. 다듬을 글을 마우스로 끌어 고른 뒤 다시 눌러 주세요.")
                time.sleep(0.03)
            text = desk.clipboard()
        finally:
            if back and back != window:
                desk.user.SetForegroundWindow(back)
    if not text.strip():
        raise HangulError("고른 곳에 글이 없습니다.")
    if len(text) > MAX_TEXT:
        raise HangulError("고른 글이 너무 깁니다. 나누어 골라 주세요.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


class _turn:
    """한 번에 하나씩. 두 번 누르면 두 번째는 그만둔다."""

    def __enter__(self):
        if not ready():
            raise HangulError("한글에 바로 넣기는 Windows 용 서무비서에서만 됩니다.")
        if not _one.acquire(blocking=False):
            raise HangulError("앞의 글을 넣는 중입니다.")

    def __exit__(self, *_):
        _one.release()


class _Desk:
    """윈도우에 부탁하는 일."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self.c, self.w = ctypes, wintypes
        user, kernel = self.user, self.kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        hwnd, uint = wintypes.HWND, wintypes.UINT
        for lib, name, args, back in (
            (user, "GetForegroundWindow", [], hwnd), (user, "SetForegroundWindow", [hwnd], wintypes.BOOL), (user, "BringWindowToTop", [hwnd], wintypes.BOOL),
            (user, "GetWindow", [hwnd, uint], hwnd), (user, "GetAncestor", [hwnd, uint], hwnd), (user, "IsWindowVisible", [hwnd], wintypes.BOOL),
            (user, "IsWindowEnabled", [hwnd], wintypes.BOOL), (user, "IsIconic", [hwnd], wintypes.BOOL), (user, "ShowWindow", [hwnd, ctypes.c_int], wintypes.BOOL),
            (user, "GetWindowTextW", [hwnd, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int), (user, "GetWindowThreadProcessId", [hwnd, ctypes.c_void_p], wintypes.DWORD),
            (user, "AttachThreadInput", [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL], wintypes.BOOL), (user, "GetAsyncKeyState", [ctypes.c_int], ctypes.c_short),
            (user, "keybd_event", [ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t], None), (user, "MapVirtualKeyW", [uint, uint], uint),
            (user, "OpenClipboard", [hwnd], wintypes.BOOL), (user, "CloseClipboard", [], wintypes.BOOL), (user, "GetClipboardData", [uint], wintypes.HANDLE),
            (user, "GetClipboardSequenceNumber", [], wintypes.DWORD),
            (kernel, "GlobalLock", [wintypes.HANDLE], ctypes.c_void_p), (kernel, "GlobalUnlock", [wintypes.HANDLE], wintypes.BOOL), (kernel, "GlobalSize", [wintypes.HANDLE], ctypes.c_size_t),
            (kernel, "OpenProcess", [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE), (kernel, "CloseHandle", [wintypes.HANDLE], wintypes.BOOL),
            (kernel, "GetCurrentThreadId", [], wintypes.DWORD),
            (kernel, "QueryFullProcessImageNameW", [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
        ):
            call = getattr(lib, name)
            call.argtypes, call.restype = args, back

    def title(self, window) -> str:
        text = self.c.create_unicode_buffer(400)
        self.user.GetWindowTextW(window, text, 400)
        return text.value

    def program(self, window) -> str:
        pid = self.w.DWORD()
        self.user.GetWindowThreadProcessId(window, self.c.byref(pid))
        process = self.kernel.OpenProcess(0x1000, False, pid)           # PROCESS_QUERY_LIMITED_INFORMATION
        if not process:
            return ""
        try:
            path, size = self.c.create_unicode_buffer(1024), self.w.DWORD(1024)
            return path.value.rpartition("\\")[2].lower() if self.kernel.QueryFullProcessImageNameW(process, 0, path, self.c.byref(size)) else ""
        finally:
            self.kernel.CloseHandle(process)

    def find(self, programs):
        """가장 앞에 있는(마지막에 쓴) 한글 문서 창. 내려 둔 창은 다른 것이 없을 때만."""
        up, down = [], []

        @self.c.WINFUNCTYPE(self.w.BOOL, self.w.HWND, self.w.LPARAM)
        def look(window, _):                    # 앞에 있는 창부터 온다. 딸린 창(대화 상자·도구 모음)은 주인이 있다
            if self.user.IsWindowVisible(window) and not self.user.GetWindow(window, 4) and self.title(window) and self.program(window) in programs:
                (down if self.user.IsIconic(window) else up).append(window)
            return not up

        self.user.EnumWindows(look, 0)
        return (up + down + [None])[0]

    def ready_window(self, programs):
        window = self.find(programs)
        if not window:
            raise HangulError("열려 있는 한글 문서가 없습니다. 한글에서 문서를 연 뒤 다시 눌러 주세요.")
        if not self.user.IsWindowEnabled(window):
            raise HangulError("한글에 열려 있는 대화 상자를 먼저 닫아 주세요.")
        return window

    def on(self, window) -> bool:
        front = self.user.GetForegroundWindow()
        return bool(front) and self.user.GetAncestor(front, 3) == window

    def front(self, window) -> None:
        """그 창을 앞으로 부른다. 윈도우는 방금 입력한 프로그램만 앞 창을 바꾸게 하므로, 뜻 없는 글쇠를 한 번 누른 뒤 부탁한다."""
        if self.user.IsIconic(window):
            self.user.ShowWindow(window, 9)
        for go in range(3):
            if self.on(window):
                break
            self.key(0xE8)
            self.key(0xE8, up=True)
            me, other = self.kernel.GetCurrentThreadId(), self.user.GetWindowThreadProcessId(self.user.GetForegroundWindow(), None)
            joined = bool(go and other and other != me and self.user.AttachThreadInput(me, other, True))
            try:
                self.user.BringWindowToTop(window)
                self.user.SetForegroundWindow(window)
            finally:
                if joined:
                    self.user.AttachThreadInput(me, other, False)
            end = time.monotonic() + 0.6
            while time.monotonic() < end and not self.on(window):
                time.sleep(0.02)
        else:
            if not self.on(window):
                raise HangulError("한글 창을 앞으로 부르지 못했습니다. 글은 복사해 두었으니 한글에서 Ctrl+V 를 눌러 주세요.")
        time.sleep(0.08)                        # 창이 앞에 온 뒤 커서가 살아나기까지

    def key(self, code: int, up: bool = False) -> None:
        self.user.keybd_event(code, self.user.MapVirtualKeyW(code, 0) & 0xFF, 2 if up else 0, 0)

    def press(self, window, letter: str) -> None:
        """Ctrl+글쇠. 사람이 Shift 같은 글쇠를 누르고 있으면 다른 명령이 되므로 뗄 때까지 기다린다."""
        end = time.monotonic() + 1.5
        while any(self.user.GetAsyncKeyState(k) & 0x8000 for k in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
            if time.monotonic() > end:
                raise HangulError("누르고 있는 글쇠(Shift·Ctrl·Alt)를 떼고 다시 눌러 주세요.")
            time.sleep(0.02)
        if not self.on(window):                 # 기다리는 사이 다른 창으로 옮겨 갔다
            raise HangulError("다른 창으로 바뀌어 넣지 않았습니다. 다시 눌러 주세요.")
        self.key(0x11)
        try:
            self.key(ord(letter))
            self.key(ord(letter), up=True)
        finally:
            self.key(0x11, up=True)

    def clipboard(self) -> str:
        """클립보드의 글. 다른 프로그램이 쓰는 중이면 잠깐 기다린다."""
        end = time.monotonic() + 1.5
        while not self.user.OpenClipboard(None):
            if time.monotonic() > end:
                raise HangulError("다른 프로그램이 클립보드를 쓰고 있습니다. 잠시 뒤 다시 눌러 주세요.")
            time.sleep(0.03)
        try:
            data = self.user.GetClipboardData(13)       # CF_UNICODETEXT
            at = self.kernel.GlobalLock(data) if data else None
            if not at:
                return ""
            try:
                return self.c.wstring_at(at, self.kernel.GlobalSize(data) // 2).split("\0", 1)[0]
            finally:
                self.kernel.GlobalUnlock(data)
        finally:
            self.user.CloseClipboard()
