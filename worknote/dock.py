# SPDX-License-Identifier: AGPL-3.0-or-later
"""서무비서 창을 화면 한쪽에 패널처럼 붙이고, 비치게 한다. 브라우저는 자기 창을 이렇게 다룰 수 없어서 윈도우에 직접 부탁한다."""

from __future__ import annotations

import queue
import sys
import threading
import time

WIDTHS, OPACITY = (320, 1000), (40, 100)      # 너무 옅으면 창을 잃어버린다
DEFAULT = {"side": "", "width": 420, "reserve": True, "opacity": 100, "clear": True, "was": None}
TICK = 0.1
PREVIEW = 1.5           # 투명도를 고르는 동안은 마우스가 창 위에 있어도 고른 만큼 비쳐 보인다


def clean(options: dict) -> dict:
    """화면이나 저장된 설정에서 온 값을 쓸 수 있는 것만 남긴다."""
    out = dict(DEFAULT)
    if options.get("side") in ("left", "right"):
        out["side"] = options["side"]
    for key, (low, high) in (("width", WIDTHS), ("opacity", OPACITY)):
        if isinstance(options.get(key), (int, float)) and not isinstance(options.get(key), bool):
            out[key] = int(min(max(options[key], low), high))
    for key in ("reserve", "clear"):
        if isinstance(options.get(key), bool):
            out[key] = options[key]
    was = options.get("was")
    if isinstance(was, (list, tuple)) and len(was) == 4 and all(type(x) is int and abs(x) < 100000 for x in was) and was[2] - was[0] > 200 and was[3] - was[1] > 200:
        out["was"] = list(was)
    return out


def beside(area: tuple, side: str, width: int) -> tuple:
    """화면(area)의 한쪽에 그 너비로 붙은 자리."""
    left, top, right, bottom = area
    width = min(width, (right - left) * 6 // 10)
    return (left, top, left + width, bottom) if side == "left" else (right - width, top, right, bottom)


def side_of(rect: tuple, area: tuple) -> str:
    """끌어다 놓은 창이 화면의 어느 쪽에 더 가까운지."""
    return "left" if rect[0] + rect[2] < area[0] + area[2] else "right"


class Dock:
    """한 번에 창 하나만 맡는다. 붙어 있거나 비치는 동안만 스레드가 돈다."""

    def __init__(self, changed=lambda options: None):
        self.changed = changed                  # 창을 끌어 너비나 자리가 바뀌면 알린다
        self.options = dict(DEFAULT)
        self.asks: queue.Queue = queue.Queue()
        self.starting = threading.Lock()
        self.thread: threading.Thread | None = None

    def ready(self) -> bool:
        return sys.platform == "win32"

    def set(self, options: dict, mark: str, boot: bool = False) -> dict:
        """mark 로 끝나는 제목의 창을 options 대로 놓는다. boot: 막 켜진 창이 지난 설정을 되살리는 것이라, 이미 맡은 다른 창이 있으면 양보한다."""
        if not self.ready():
            raise ValueError("화면에 붙이기는 Windows 용 서무비서에서만 됩니다.")
        ask = (clean(options), mark, boot, queue.Queue())
        with self.starting:
            self.asks.put(ask)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()
        try:
            got = ask[3].get(timeout=8)
        except queue.Empty:
            raise ValueError("창을 옮기지 못했습니다. 다시 해 주세요.") from None
        if isinstance(got, Exception):
            raise ValueError(str(got)) from got
        return got

    def close(self) -> None:
        """비워 둔 자리를 돌려준다."""
        thread = self.thread
        if thread is not None and thread.is_alive():
            self.asks.put(None)
            thread.join(3)

    def _run(self) -> None:
        panel = None
        try:
            panel = _Panel(self)
            while True:
                try:
                    ask = self.asks.get(timeout=TICK)
                except queue.Empty:
                    ask = ()
                if ask is None:
                    return
                if ask:
                    try:
                        ask[3].put(panel.take(*ask[:3]))
                    except (ValueError, OSError) as e:
                        ask[3].put(e)
                panel.tick()
                with self.starting:
                    if not panel.busy() and self.asks.empty():
                        self.thread = None
                        return
        except OSError as e:                    # 창을 만들지 못했다: 기다리는 쪽에 알린다
            with self.starting:
                self.thread = None
                while not self.asks.empty():
                    ask = self.asks.get()
                    if ask:
                        ask[3].put(e)
        finally:
            if panel is not None:
                panel.end()


class _Panel:
    """윈도우에 부탁하는 일. 만든 스레드에서만 쓴다."""

    def __init__(self, dock: Dock):
        import ctypes
        from ctypes import POINTER, byref, c_int, c_void_p, wintypes

        self.dock, self.c, self.w, self.ref = dock, ctypes, wintypes, byref
        user = self.user = ctypes.WinDLL("user32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32")
        self.shell, self.dwm = ctypes.WinDLL("shell32"), ctypes.WinDLL("dwmapi")
        result, hwnd, rect = ctypes.c_ssize_t, wintypes.HWND, POINTER(wintypes.RECT)
        proc_type = ctypes.WINFUNCTYPE(result, hwnd, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class WindowClass(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("proc", proc_type), ("a", c_int), ("b", c_int), ("instance", wintypes.HINSTANCE), ("icon", wintypes.HICON),
                        ("cursor", wintypes.HANDLE), ("brush", wintypes.HBRUSH), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]

        class AppBar(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("window", hwnd), ("message", wintypes.UINT), ("edge", wintypes.UINT), ("rect", wintypes.RECT), ("param", wintypes.LPARAM)]

        class Monitor(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("whole", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

        self.AppBar, self.Monitor = AppBar, Monitor
        for name, args, back in (
            ("DefWindowProcW", [hwnd, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], result),
            ("CreateWindowExW", [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[c_int] * 4, hwnd, wintypes.HMENU, wintypes.HINSTANCE, c_void_p], hwnd),
            ("DestroyWindow", [hwnd], wintypes.BOOL), ("UnregisterClassW", [wintypes.LPCWSTR, wintypes.HINSTANCE], wintypes.BOOL),
            ("PeekMessageW", [POINTER(wintypes.MSG), hwnd, *[wintypes.UINT] * 3], wintypes.BOOL), ("DispatchMessageW", [POINTER(wintypes.MSG)], result),
            ("GetWindowRect", [hwnd, rect], wintypes.BOOL), ("IsWindow", [hwnd], wintypes.BOOL), ("IsIconic", [hwnd], wintypes.BOOL), ("IsZoomed", [hwnd], wintypes.BOOL),
            ("IsWindowVisible", [hwnd], wintypes.BOOL), ("ShowWindow", [hwnd, c_int], wintypes.BOOL), ("GetForegroundWindow", [], hwnd),
            ("GetWindowTextW", [hwnd, wintypes.LPWSTR, c_int], c_int), ("GetClassNameW", [hwnd, wintypes.LPWSTR, c_int], c_int),
            ("SetWindowPos", [hwnd, hwnd, *[c_int] * 4, wintypes.UINT], wintypes.BOOL), ("MonitorFromWindow", [hwnd, wintypes.DWORD], wintypes.HANDLE),
            ("MonitorFromRect", [rect, wintypes.DWORD], wintypes.HANDLE), ("GetMonitorInfoW", [wintypes.HANDLE, POINTER(Monitor)], wintypes.BOOL),
            ("GetWindowLongW", [hwnd, c_int], ctypes.c_long), ("SetWindowLongW", [hwnd, c_int, ctypes.c_long], ctypes.c_long),
            ("SetLayeredWindowAttributes", [hwnd, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD], wintypes.BOOL),
        ):
            call = getattr(user, name)
            call.argtypes, call.restype = args, back
        kernel.GetModuleHandleW.argtypes, kernel.GetModuleHandleW.restype = [wintypes.LPCWSTR], wintypes.HMODULE
        self.shell.SHAppBarMessage.argtypes, self.shell.SHAppBarMessage.restype = [wintypes.DWORD, POINTER(AppBar)], ctypes.c_size_t
        self.dwm.DwmGetWindowAttribute.argtypes = [hwnd, wintypes.DWORD, c_void_p, wintypes.DWORD]
        try:                                    # 화면 배율이 달라도 실제 점으로 센다
            user.SetThreadDpiAwarenessContext.argtypes, user.SetThreadDpiAwarenessContext.restype = [c_void_p], c_void_p
            user.SetThreadDpiAwarenessContext(c_void_p(-4))
            user.GetDpiForWindow.argtypes = [hwnd]
        except AttributeError:                  # Windows 10 초기판보다 앞
            pass

        self.options, self.window = dict(DEFAULT), None
        self.barred, self.bar = False, None     # 자리를 비워 달라고 등록했는지, 비워 받은 자리
        self.placed = self.last = None
        self.dirty = self.behind = False
        self.alpha, self.preview = 100, 0.0
        restarted = user.RegisterWindowMessageW("TaskbarCreated")

        @proc_type
        def on_message(window, msg, w, low):
            if msg == restarted:                # 탐색기가 다시 켜지면 비워 둔 자리를 잊는다
                self.barred, self.bar, self.dirty = False, None, True
            elif msg in (0x8002, 0x001A, 0x007E):              # 작업 표시줄·화면 설정이 바뀌었다
                self.dirty = True
            return user.DefWindowProcW(window, msg, w, low)

        self.proc = on_message                  # 창이 있는 동안 버려지지 않게
        self.here, self.name = kernel.GetModuleHandleW(None), f"WorkNoteDock{threading.get_ident()}"
        if not user.RegisterClassW(byref(WindowClass(proc=on_message, instance=self.here, name=self.name))):
            raise OSError("창을 붙일 준비를 하지 못했습니다.")
        self.own = user.CreateWindowExW(0x80, self.name, None, 0x80000000, 0, 0, 0, 0, None, None, self.here, None)      # 보이지 않는 창: 자리 등록과 소식 받기
        if not self.own:
            raise OSError("창을 붙일 준비를 하지 못했습니다.")

    # ------------------------------------------------------------ 재기

    def rect(self, window=None) -> tuple:
        r = self.w.RECT()
        self.user.GetWindowRect(window or self.window, self.ref(r))
        return r.left, r.top, r.right, r.bottom

    def seen(self) -> tuple:
        """눈에 보이는 테두리. 창에는 크기를 바꾸려고 잡는 보이지 않는 가장자리가 더 있다."""
        r = self.w.RECT()
        if self.dwm.DwmGetWindowAttribute(self.window, 9, self.ref(r), self.c.sizeof(r)) or r.right <= r.left:
            return self.rect()
        return r.left, r.top, r.right, r.bottom

    def screen(self, monitor=None) -> tuple[tuple, tuple]:
        """창이 있는 화면의 (전체, 작업 표시줄을 뺀 곳)."""
        info = self.Monitor(size=self.c.sizeof(self.Monitor))
        self.user.GetMonitorInfoW(monitor or self.user.MonitorFromWindow(self.window, 2), self.ref(info))
        return tuple((r.left, r.top, r.right, r.bottom) for r in (info.whole, info.work))

    def scale(self) -> float:
        return (self.user.GetDpiForWindow(self.window) or 96) / 96 if hasattr(self.user, "GetDpiForWindow") else 1.0

    def find(self, mark: str):
        """화면이 잠깐 제목 끝에 붙인 표시로 그 창을 찾는다."""
        found, tabs = [], []

        @self.c.WINFUNCTYPE(self.w.BOOL, self.w.HWND, self.w.LPARAM)
        def look(window, _):
            text = self.c.create_unicode_buffer(300)
            if self.user.IsWindowVisible(window):
                self.user.GetWindowTextW(window, text, 300)
                if text.value.endswith(mark):
                    found.append(window)
                elif mark in text.value:        # 제목 뒤에 브라우저 이름이 붙는다
                    tabs.append(window)
            return True

        end = time.monotonic() + 4
        while time.monotonic() < end:           # 제목이 창에 비치기까지 조금 걸린다
            self.user.EnumWindows(look, 0)
            if found:
                return found[0]
            self.pump()
            time.sleep(0.05)
        raise ValueError("브라우저의 탭으로 열려 있어 붙일 수 없습니다. 서무비서를 닫고 프로그램으로 다시 켜 주세요." if tabs else "서무비서 창을 찾지 못했습니다. 다시 해 주세요.")

    # ------------------------------------------------------------ 하기

    def take(self, options: dict, mark: str, boot: bool) -> dict:
        window = self.find(mark)
        if self.window and self.window != window and self.user.IsWindow(self.window):
            if boot:
                return {**self.options, "side": "", "opacity": 100, "other": True}
            self.let_go()
        if self.window != window:
            self.window, self.options, self.alpha = window, dict(DEFAULT), 100
        before, self.options = self.options, options
        if not boot or before["was"]:
            options["was"] = before["was"]
        if options["side"]:
            if not before["side"] and not options["was"] and not self.user.IsZoomed(window) and not self.user.IsIconic(window):
                options["was"] = list(self.rect())
            self.put()
        elif before["side"]:
            self.back()
        if options["opacity"] != before["opacity"] and not boot:
            self.preview = time.monotonic() + PREVIEW
        self.fade()
        self.dock.options = dict(self.options)
        return dict(self.options)

    def reserve(self, area: tuple | None) -> tuple | None:
        """화면 끝의 그 자리를 비워 받는다 (다른 창을 크게 해도 겹치지 않는다). None 이면 돌려준다."""
        data = self.AppBar(size=self.c.sizeof(self.AppBar), window=self.own, message=0x8002)
        if area is None:
            if self.barred:
                self.shell.SHAppBarMessage(1, self.ref(data))       # ABM_REMOVE
            self.barred, self.bar = False, None
            return None
        if not self.barred:
            self.barred = bool(self.shell.SHAppBarMessage(0, self.ref(data)))         # ABM_NEW
            if not self.barred:
                return None
        width, left = area[2] - area[0], self.options["side"] == "left"
        data.edge, data.rect = 0 if left else 2, self.w.RECT(*area)
        self.shell.SHAppBarMessage(2, self.ref(data))               # ABM_QUERYPOS: 작업 표시줄을 피한 자리를 알려 준다
        r = data.rect
        if left:
            r.right = r.left + width
        else:
            r.left = r.right - width
        got = (r.left, r.top, r.right, r.bottom)
        if got != self.bar:
            self.shell.SHAppBarMessage(3, self.ref(data))           # ABM_SETPOS
            r = data.rect
            got = self.bar = (r.left, r.top, r.right, r.bottom)
        return got

    def put(self) -> None:
        """고른 쪽에 붙인다. 창이 그보다 좁아지지 않으면 실제 너비에 맞춘다."""
        if self.user.IsZoomed(self.window) or self.user.IsIconic(self.window):
            self.user.ShowWindow(self.window, 9)
        whole, work = self.screen()
        width = round(self.options["width"] * self.scale())
        if not self.options["reserve"]:
            self.reserve(None)
            whole, work = self.screen()         # 비웠던 자리를 돌려준 뒤의 넓이
        for _ in range(3):
            to = (self.reserve(beside(whole, self.options["side"], width)) if self.options["reserve"] else None) or beside(work, self.options["side"], width)
            outer, inner = self.rect(), self.seen()
            edge = [i - o for i, o in zip(inner, outer)]
            self.user.SetWindowPos(self.window, self.w.HWND(-1), to[0] - edge[0], to[1] - edge[1],
                                   to[2] - to[0] + edge[0] - edge[2], to[3] - to[1] + edge[1] - edge[3], 0x10)       # 맨 위에, 켜지는 않고
            real = self.seen()
            if abs(real[2] - real[0] - (to[2] - to[0])) <= 2:
                break
            width = real[2] - real[0]
        self.placed = self.last = self.rect()
        self.dirty = self.behind = False

    def back(self) -> None:
        """떼어서 붙이기 전의 자리로 돌려놓는다."""
        self.reserve(None)
        was, (_, work) = self.options["was"], self.screen()
        if not was or not self.user.MonitorFromRect(self.ref(self.w.RECT(*was)), 0):
            wide, high = (min(round(n * self.scale()), m) for n, m in ((1240, work[2] - work[0]), (820, work[3] - work[1])))
            left, top = work[0] + (work[2] - work[0] - wide) // 2, work[1] + (work[3] - work[1] - high) // 2
            was = (left, top, left + wide, top + high)
        self.user.SetWindowPos(self.window, self.w.HWND(-2), was[0], was[1], was[2] - was[0], was[3] - was[1], 0x10)
        self.options["was"] = self.placed = None

    def show(self, alpha: int) -> None:
        if alpha == self.alpha:
            return
        style = self.user.GetWindowLongW(self.window, -20)
        if alpha < 100:
            if not style & 0x80000:
                self.user.SetWindowLongW(self.window, -20, style | 0x80000)          # WS_EX_LAYERED
            self.user.SetLayeredWindowAttributes(self.window, 0, round(alpha * 2.55), 2)
        else:
            self.user.SetLayeredWindowAttributes(self.window, 0, 255, 2)
            self.user.SetWindowLongW(self.window, -20, style & ~0x80000)
        self.alpha = alpha

    def fade(self) -> None:
        want = self.options["opacity"]
        if want < 100 and self.options["clear"] and time.monotonic() > self.preview:
            at, r = self.w.POINT(), self.rect()
            self.user.GetCursorPos(self.ref(at))
            if (r[0] <= at.x < r[2] and r[1] <= at.y < r[3]) or self.user.GetForegroundWindow() == self.window:
                want = 100
        self.show(want)

    def covered(self):
        """발표·동영상처럼 화면을 가득 채운 앞 창. 그 위를 가리지 않는다."""
        front = self.user.GetForegroundWindow()
        if not front or front == self.window or self.user.MonitorFromWindow(front, 2) != self.user.MonitorFromWindow(self.window, 2):
            return None
        kind = self.c.create_unicode_buffer(64)
        self.user.GetClassNameW(front, kind, 64)
        r, whole = self.rect(front), self.screen()[0]
        return front if kind.value not in ("Progman", "WorkerW", "Shell_TrayWnd") and r[0] <= whole[0] and r[1] <= whole[1] and r[2] >= whole[2] and r[3] >= whole[3] else None

    def pump(self) -> None:
        msg = self.w.MSG()
        while self.user.PeekMessageW(self.ref(msg), None, 0, 0, 1):
            self.user.DispatchMessageW(self.ref(msg))

    def tick(self) -> None:
        self.pump()
        if not self.window:
            return
        if not self.user.IsWindow(self.window):
            self.reserve(None)
            self.window = None
            return
        if self.user.IsIconic(self.window):     # 내려 둔 동안은 자리를 돌려준다
            self.reserve(None)
            self.placed = None
            return
        self.fade()
        if not self.options["side"]:
            return
        front = self.covered()
        if bool(front) != self.behind:
            self.behind = bool(front)
            self.user.SetWindowPos(self.window, front or self.w.HWND(-1), 0, 0, 0, 0, 0x13)
        now, before, self.last = self.rect(), self.last, self.rect()
        if front or now != before or self.user.GetAsyncKeyState(1) & 0x8000 or self.user.GetAsyncKeyState(2) & 0x8000:
            return                              # 아직 끄는 중이다
        if self.placed is None:                 # 내려 두었다가 다시 띄웠다
            self.put()
        elif now != self.placed:
            size = lambda r: (r[2] - r[0], r[3] - r[1])
            if self.user.IsZoomed(self.window):
                pass
            elif size(now) == size(self.placed):
                self.options["side"] = side_of(now, self.screen()[0])      # 반대쪽이나 다른 화면으로 끌었다
            else:
                seen = self.seen()
                self.options["width"] = clean({"width": round((seen[2] - seen[0]) / self.scale())})["width"]
            self.put()
            self.dock.options = dict(self.options)
            self.dock.changed(dict(self.options))
        elif self.dirty:
            self.put()

    def busy(self) -> bool:
        return bool(self.window and (self.options["side"] or self.options["opacity"] < 100))

    def let_go(self) -> None:
        """맡던 창을 보통 창으로 돌려놓는다."""
        if self.window and self.user.IsWindow(self.window):
            self.show(100)
            if self.options["side"]:
                self.back()
        self.reserve(None)
        self.window = None

    def end(self) -> None:
        self.reserve(None)
        self.user.DestroyWindow(self.own)
        self.user.UnregisterClassW(self.name, self.here)
