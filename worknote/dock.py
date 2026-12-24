# SPDX-License-Identifier: AGPL-3.0-or-later
"""서무비서 창을 화면 한쪽에 패널처럼 붙이고, 비치게 한다. 브라우저는 자기 창을 이렇게 다룰 수 없어서 윈도우에 직접 부탁한다."""

from __future__ import annotations

import queue
import sys
import threading
import time

WIDTHS, OPACITY = (320, 1000), (40, 100)      # 너무 옅으면 창을 잃어버린다
DEFAULT = {"side": "", "width": 420, "reserve": True, "opacity": 100, "clear": True, "hide": False, "key": "", "snap": True, "was": None}
KEYS = ("S", "W", "Q")     # Ctrl+Alt 와 함께 누르는 글쇠
TICK, DRAG = 0.1, 0.03        # 살피는 틈. 마우스를 누르고 있는 동안은 더 자주
EDGE, PULL = 12, 80     # 화면 끝에 이만큼 가까이 놓으면 붙고, 붙은 패널은 옆으로 이만큼 넘게 끌어내면 떨어진다
SETTLE = 0.25           # 놓은 창이 이만큼 가만히 있으면 자리를 잡은 것이다 (윈도우도 끝에 놓은 창을 반쪽으로 맞춘다)
LINE = 5                # 숨었을 때 화면 끝에 남는 줄의 두께
DWELL, LINGER = 0.15, 0.5       # 줄에 이만큼 머물면 나오고, 창에서 벗어난 지 이만큼 지나면 숨는다
PREVIEW = 1.5           # 투명도를 고르는 동안은 마우스가 창 위에 있어도 고른 만큼 비쳐 보인다


def clean(options: dict) -> dict:
    """화면이나 저장된 설정에서 온 값을 쓸 수 있는 것만 남긴다."""
    out = dict(DEFAULT)
    if options.get("side") in ("left", "right"):
        out["side"] = options["side"]
    for key, (low, high) in (("width", WIDTHS), ("opacity", OPACITY)):
        if isinstance(options.get(key), (int, float)) and not isinstance(options.get(key), bool):
            out[key] = int(min(max(options[key], low), high))
    for key in ("reserve", "clear", "hide", "snap"):
        if isinstance(options.get(key), bool):
            out[key] = options[key]
    if options.get("key") in KEYS:
        out["key"] = options["key"]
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


def drop_side(at: tuple, seen: tuple, whole: tuple, work: tuple, gap: float) -> str:
    """끌던 창을 놓은 곳이 화면의 왼쪽·오른쪽 끝인지. 마우스가 화면 끝에 닿았거나(at), 창의 옆이 끝에 맞닿았으면(seen) 그쪽."""
    if at[0] < whole[0] + gap or at[0] >= whole[2] - gap:
        return "left" if at[0] < whole[0] + gap else "right"
    left, right = (abs(seen[k] - work[k]) <= gap for k in (0, 2))
    return "" if left == right else "left" if left else "right"         # 화면만큼 넓은 창은 어느 쪽도 아니다


def with_bar(work: tuple, bar: tuple | None, whole: tuple) -> tuple:
    """패널이 비워 둔 자리(bar)까지 넣은 작업 영역. 그 경계는 화면 끝이 아니다."""
    if not bar or bar[0] < whole[0] or bar[2] > whole[2]:
        return work
    return (min(work[0], bar[0]), work[1], max(work[2], bar[2]), work[3])


def pulled_out(size: tuple, held: tuple, at: tuple, work: tuple) -> tuple:
    """끌어낸 패널(held)이 원래 크기로 돌아갈 자리. 잡고 있던 곳이 마우스 밑에 남는다."""
    wide, high = min(size[0], work[2] - work[0]), min(size[1], work[3] - work[1])
    left = at[0] - round(wide * min(max((at[0] - held[0]) / max(held[2] - held[0], 1), 0), 1))
    left, top = min(max(left, work[0]), work[2] - wide), min(max(held[1], work[1]), work[3] - high)
    return left, top, left + wide, top + high


class Dock:
    """한 번에 창 하나만 맡는다. 붙어 있거나, 비치거나, 끌어다 붙이는지 지켜보는 동안만 스레드가 돈다."""

    def __init__(self, changed=lambda options: None):
        self.changed = changed                  # 창을 끌어 너비나 자리가 바뀌면 알린다
        self.options = dict(DEFAULT)
        self.asks: queue.Queue = queue.Queue()
        self.starting = threading.Lock()
        self.thread: threading.Thread | None = None
        self.hidden = False                     # 숨었거나 내려 두었다
        self.call = threading.Event()           # 앞으로 나오라는 부탁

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

    def live(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def show(self) -> bool:
        """숨어 있는 패널을 앞으로 부른다. 숨은 패널이 없으면 False."""
        if not self.hidden or self.thread is None or not self.thread.is_alive():
            return False
        self.call.set()
        return True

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
                    ask = self.asks.get(timeout=panel.pace())
                except queue.Empty:
                    ask = ()
                if ask is None:
                    return
                if ask:
                    try:
                        ask[3].put(panel.take(*ask[:3]))
                    except (ValueError, OSError) as e:
                        ask[3].put(e)
                    except Exception:           # 생각하지 못한 탈: 창을 비친 채, 맨 위에 둔 채 버려두지 않는다
                        panel.drop()
                        ask[3].put(ValueError("창을 옮기지 못했습니다. 다시 해 주세요."))
                try:
                    panel.tick()
                except Exception:
                    panel.drop()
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
            ("GetAncestor", [hwnd, wintypes.UINT], hwnd), ("SetForegroundWindow", [hwnd], wintypes.BOOL), ("GetShellWindow", [], hwnd),
            ("RegisterHotKey", [hwnd, c_int, wintypes.UINT, wintypes.UINT], wintypes.BOOL), ("UnregisterHotKey", [hwnd, c_int], wintypes.BOOL),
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

        if hasattr(user, "IsWindowArranged"):   # Windows 10 1903 부터
            user.IsWindowArranged.argtypes, user.IsWindowArranged.restype = [hwnd], wintypes.BOOL
        self.options, self.window = dict(DEFAULT), None
        self.barred, self.bar = False, None     # 자리를 비워 달라고 등록했는지, 비워 받은 자리
        self.placed = self.last = None
        self.dirty = self.behind = False
        self.look, self.preview = (100, False), 0.0         # (비치는 정도, 비칠 수 있는 창으로 바꿔 두었는지)
        self.strip = None                       # 숨었을 때 줄이 남을 자리
        self.tucked = self.poked = False
        self.used = self.hover = 0.0
        self.rest, self.big = None, False       # 끌기 전의 자리, 그때 화면 가득이었는지
        self.grab, self.used_it, self.freed = None, False, 0.0          # 마우스를 누른 곳, 그때 쓰던 창이 이 창인지, 마지막으로 눌려 있던 때
        self.moved, self.at, self.still = False, [], (None, 0.0)        # 제목 줄로 끌었는지, 놓기 직전과 놓은 때의 마우스, (놓인 자리, 그때)
        self.key, self.pressed, self.before = "", False, None       # 맡아 둔 단축키, 눌렸는지, 패널로 오기 전에 쓰던 창
        restarted = user.RegisterWindowMessageW("TaskbarCreated")

        @proc_type
        def on_message(window, msg, w, low):
            if msg == restarted:                # 탐색기가 다시 켜지면 비워 둔 자리를 잊는다
                self.barred, self.bar, self.dirty = False, None, True
            elif msg in (0x8002, 0x001A, 0x007E):              # 작업 표시줄·화면 설정이 바뀌었다
                self.dirty = True
            elif msg == 0x0201:                 # 남은 줄을 눌렀다
                self.poked = True
            elif msg == 0x0312:                 # 단축키
                self.pressed = True
            return user.DefWindowProcW(window, msg, w, low)

        self.proc = on_message                  # 창이 있는 동안 버려지지 않게
        self.here, self.name = kernel.GetModuleHandleW(None), f"WorkNoteDock{threading.get_ident()}"
        if not user.RegisterClassW(byref(WindowClass(proc=on_message, instance=self.here, name=self.name))):
            raise OSError("창을 붙일 준비를 하지 못했습니다.")
        self.own = user.CreateWindowExW(0x80, self.name, None, 0x80000000, 0, 0, 0, 0, None, None, self.here, None)      # 보이지 않는 창: 자리 등록과 소식 받기
        gdi = ctypes.WinDLL("gdi32")
        gdi.CreateSolidBrush.restype = wintypes.HBRUSH
        user.RegisterClassW(byref(WindowClass(proc=on_message, instance=self.here, name=self.name + "Line", brush=gdi.CreateSolidBrush(0x4AE1FF))))         # 노란 줄
        self.line = user.CreateWindowExW(0x08000088, self.name + "Line", None, 0x80000000, 0, 0, 0, 0, None, None, self.here, None)       # 눌러도 켜지지 않고 작업 표시줄에도 없다
        if not self.own or not self.line:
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
            if boot and (self.options["side"] or self.options["opacity"] < 100):
                return {**self.options, "side": "", "opacity": 100, "other": True}
            self.let_go()
        if self.window != window:
            self.window, self.options, self.look = window, dict(DEFAULT), (100, False)
        if not self.listen(options["key"] if options["side"] else "") and not boot:
            self.listen(self.options["key"] if self.options["side"] else "")
            raise ValueError(f"Ctrl+Alt+{options['key']} 는 다른 프로그램이 쓰고 있습니다. 다른 키를 골라 주세요.")
        before, self.options = self.options, options
        self.rest, self.grab, self.moved = None, None, False
        self.tucked, self.used = False, time.monotonic()    # 바꾼 모습을 먼저 보여 주고 숨는다
        if not boot or before["was"]:
            options["was"] = before["was"]
        if options["side"]:
            if not before["side"] and not options["was"] and not self.user.IsZoomed(window) and not self.user.IsIconic(window):
                options["was"] = list(self.rect())
            self.put()
        elif before["side"]:
            self.back()
        self.draw_line(False)
        if options["opacity"] != before["opacity"] and not boot:
            self.preview = time.monotonic() + PREVIEW
        self.fade()
        self.dock.options = dict(self.options)
        return dict(self.options)

    def listen(self, key: str) -> bool:
        """어느 프로그램을 쓰고 있든 Ctrl+Alt+key 를 받는다. 다른 프로그램이 먼저 맡았으면 False."""
        if key == self.key:
            return True
        if self.key:
            self.user.UnregisterHotKey(self.own, 1)
            self.key = ""
        if key:
            if not self.user.RegisterHotKey(self.own, 1, 0x4003, ord(key)):
                return False
            self.key = key
        return True

    def come(self) -> None:
        """패널을 앞으로 부르고 바로 쓸 수 있게 한다."""
        front = self.user.GetForegroundWindow()
        if front and front != self.window:
            self.before = front
        if self.user.IsIconic(self.window):
            self.user.ShowWindow(self.window, 9)
        self.user.SetForegroundWindow(self.window)
        self.poked = True

    def leave(self) -> None:
        """단축키를 다시 눌렀다: 숨기고 쓰던 창으로 돌아간다."""
        if self.options["hide"]:
            self.tucked, self.used = True, 0.0
            back = self.before if self.before and self.user.IsWindow(self.before) and not self.user.IsIconic(self.before) else self.user.GetShellWindow()
            self.user.SetForegroundWindow(back)
        else:
            self.user.ShowWindow(self.window, 6)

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

    def arranged(self) -> bool:
        """윈도우가 화면 끝에 놓은 창을 반쪽으로 배치해 두었는지. 풀지 않고 크기를 바꾸면 그 뒤로 창이 제대로 끌리지 않는다."""
        return bool(hasattr(self.user, "IsWindowArranged") and self.user.IsWindowArranged(self.window))

    def put(self) -> None:
        """고른 쪽에 붙인다. 창이 그보다 좁아지지 않으면 실제 너비에 맞춘다."""
        if self.user.IsZoomed(self.window) or self.user.IsIconic(self.window) or self.arranged():
            self.user.ShowWindow(self.window, 9)
        whole, work = self.screen()
        width, hide = round(self.options["width"] * self.scale()), self.options["hide"]
        if not self.options["reserve"]:
            self.reserve(None)
            whole, work = self.screen()         # 비웠던 자리를 돌려준 뒤의 넓이
        for _ in range(3):
            take = round(LINE * self.scale()) if hide else width            # 숨는 창은 줄만큼만 비운다
            to = (self.reserve(beside(whole, self.options["side"], take)) if self.options["reserve"] else None) or beside(work, self.options["side"], take)
            if hide:
                self.strip, wide = to, min(width, (whole[2] - whole[0]) * 6 // 10)
                to = (to[0], to[1], to[0] + wide, to[3]) if self.options["side"] == "left" else (to[2] - wide, to[1], to[2], to[3])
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

    def back(self, at: tuple | None = None) -> None:
        """떼어서 붙이기 전의 자리로 돌려놓는다. 끌어냈으면(at: 마우스) 놓은 자리에서 원래 크기로."""
        self.reserve(None)
        was, (_, work), held = self.options["was"], self.screen(), self.rect()
        if self.arranged():
            self.user.ShowWindow(self.window, 9)
        if at:
            size = (was[2] - was[0], was[3] - was[1]) if was else (round(1240 * self.scale()), round(820 * self.scale()))
            was = pulled_out(size, held, at, work)
        elif not was or not self.user.MonitorFromRect(self.ref(self.w.RECT(*was)), 0):
            wide, high = (min(round(n * self.scale()), m) for n, m in ((1240, work[2] - work[0]), (820, work[3] - work[1])))
            left, top = work[0] + (work[2] - work[0] - wide) // 2, work[1] + (work[3] - work[1] - high) // 2
            was = (left, top, left + wide, top + high)
        self.user.SetWindowPos(self.window, self.w.HWND(-2), was[0], was[1], was[2] - was[0], was[3] - was[1], 0x10)
        self.options["was"] = self.placed = None

    def show(self, alpha: int) -> None:
        glass = alpha < 100 or bool(self.options["side"] and self.options["hide"])
        if (alpha, glass) == self.look:
            return
        style = self.user.GetWindowLongW(self.window, -20) & ~0x80020
        if glass:                               # WS_EX_LAYERED. 숨으면 WS_EX_TRANSPARENT 도: 누르면 뒤의 창이 눌린다
            self.user.SetWindowLongW(self.window, -20, style | 0x80000 | (0 if alpha else 0x20))
            self.user.SetLayeredWindowAttributes(self.window, 0, round(alpha * 2.55), 2)
        else:
            self.user.SetLayeredWindowAttributes(self.window, 0, 255, 2)
            self.user.SetWindowLongW(self.window, -20, style)
        self.look = (alpha, glass)

    def fade(self) -> None:
        want = 0 if self.tucked else self.options["opacity"]
        if 0 < want < 100 and self.options["clear"] and time.monotonic() > self.preview and (self.over(self.rect()) or self.active()):
            want = 100
        self.show(want)

    def mouse(self) -> tuple:
        at = self.w.POINT()
        self.user.GetCursorPos(self.ref(at))
        return at.x, at.y

    def over(self, r: tuple) -> bool:
        """마우스가 그 자리에 있는지."""
        x, y = self.mouse()
        return r[0] <= x < r[2] and r[1] <= y < r[3]

    def held(self) -> bool:
        return bool((self.user.GetAsyncKeyState(1) | self.user.GetAsyncKeyState(2)) & 0x8000)

    def pace(self) -> float:
        return DRAG if self.moved or self.grab or (self.window and self.held()) else TICK

    def follow(self) -> bool:
        """제목 줄을 끌어 옮긴 창을 놓아 자리를 잡았으면 True."""
        now, clock = self.rect(), time.monotonic()
        # 가장자리를 끌어 크기를 바꾸면 왼쪽과 오른쪽 가운데 하나는 그대로다
        shifted = bool(self.rest) and now[0] != self.rest[0] and now[2] != self.rest[2]
        if self.held():
            at = self.mouse()
            if self.grab is None:
                self.grab, self.used_it = at, False
            self.used_it = self.used_it or self.active()
            self.moved = self.moved or shifted and self.used_it
            self.at, self.still, self.freed = [at], (None, 0.0), clock
            return False
        if self.grab and not self.moved and clock - self.freed < SETTLE:
            # 끄는 동안 테두리만 보이게 해 둔 PC 에서는 놓아야 창이 옮겨 간다. 단추를 눌러 자리가 바뀐 것은 마우스가 움직이지 않는다
            if not (shifted and self.used_it and max(abs(a - b) for a, b in zip(self.grab, self.at[0])) > EDGE * self.scale()):
                return False
            self.moved = True
        self.grab = None
        if not self.moved:
            self.rest, self.big = now, bool(self.user.IsZoomed(self.window))
            return False
        if len(self.at) < 2:
            self.at.append(self.mouse())
        if now != self.still[0]:
            self.still = (now, clock)
        elif clock - self.still[1] >= SETTLE:
            self.moved = False
            return True
        return False

    def dropped(self) -> None:
        """끌던 창을 놓았다: 화면 끝이면 붙이고, 붙은 패널을 끌어냈으면 뗀다."""
        before, gap, side = self.options["side"], EDGE * self.scale(), ""
        for at in self.at:
            monitor = self.user.MonitorFromRect(self.ref(self.w.RECT(at[0], at[1], at[0] + 1, at[1] + 1)), 2)
            whole, work = self.screen(monitor)
            side = drop_side(at, self.seen(), whole, with_bar(work, self.bar, whole), gap)
            if side:
                break
        now = self.rect()
        if before and not side:
            if not self.options["snap"]:
                side = side_of(now, self.screen()[0])
            elif self.placed and not self.user.IsZoomed(self.window) and abs(now[0] - self.placed[0]) < PULL * self.scale():
                side = before                   # 살짝 건드렸다
        if side:
            if not before:
                self.options["was"] = None if self.big else clean({"was": self.rest})["was"]
                self.listen(self.options["key"])            # 다른 프로그램이 맡은 키면 단축키 없이 붙는다
            self.options["side"] = side
            if self.screen()[0] != whole:       # 창의 대부분이 다른 화면에 걸쳐 있어도 마우스가 있던 화면에 붙인다
                self.user.SetWindowPos(self.window, None, whole[0] + 50, whole[1] + 50, 0, 0, 0x15)
            self.tucked, self.used = False, time.monotonic()
            self.put()
            if self.user.GetForegroundWindow() != self.window:       # 윈도우가 남은 반쪽에 띄운 '다른 창 고르기' 를 닫는다
                self.user.SetForegroundWindow(self.window)
        elif before:
            self.options["side"] = ""
            self.listen("")
            self.tucked = False
            self.draw_line(False)
            if self.user.IsZoomed(self.window):             # 위쪽 끝에 놓아 화면 가득이 되었다
                self.reserve(None)
                self.user.SetWindowPos(self.window, self.w.HWND(-2), 0, 0, 0, 0, 0x13)
                self.options["was"] = self.placed = None
            else:
                self.back(self.at[-1])
        else:
            return
        self.rest = None
        self.fade()
        self.dock.options = dict(self.options)
        self.dock.changed(dict(self.options))

    def active(self) -> bool:
        """쓰고 있는 창인지. 이 창이 띄운 파일 고르기 창도 친다."""
        front = self.user.GetForegroundWindow()
        return bool(front) and self.user.GetAncestor(front, 3) == self.window

    def tuck(self, front) -> None:
        """자동 숨김: 안 쓰는 동안 창을 감추고 화면 끝에 줄만 남긴다. 창을 옮기지 않고 투명하게 하므로 옆 모니터로 넘어가지 않는다."""
        now, was, poked, self.poked = time.monotonic(), self.tucked, self.poked, False
        if not self.options["hide"]:
            self.tucked = False
        elif front:
            self.tucked = True
        else:
            if was and self.over(self.strip):
                self.hover = self.hover or now
            else:
                self.hover = 0.0
            pressed = self.user.GetAsyncKeyState(1) & 0x8000
            if self.active() or now < self.preview or poked or (self.hover and now - self.hover >= DWELL) or (not was and (pressed or self.over(self.rect()))):
                self.tucked, self.used = False, now
            elif now - self.used > LINGER:
                self.tucked = True
        if was and not self.tucked:
            self.user.SetWindowPos(self.window, self.w.HWND(-1), 0, 0, 0, 0, 0x13)
        self.draw_line(self.tucked and not front)

    def draw_line(self, on: bool) -> None:
        if not on:
            self.user.ShowWindow(self.line, 0)
        elif self.strip:
            r = self.strip
            self.user.SetWindowPos(self.line, self.w.HWND(-1), r[0], r[1], r[2] - r[0], r[3] - r[1], 0x50)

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
        self.step()
        self.dock.hidden = bool(self.window and self.options["side"] and (self.tucked or self.user.IsIconic(self.window)))

    def step(self) -> None:
        pressed, self.pressed = self.pressed, False
        called = self.dock.call.is_set()
        self.dock.call.clear()
        if not self.window:
            return
        if not self.user.IsWindow(self.window):
            self.reserve(None)
            self.draw_line(False)
            self.window = None
            return
        if self.options["side"] and (pressed or called):
            if called or self.tucked or self.user.IsIconic(self.window) or not self.active():
                self.come()
            else:
                self.leave()
        if self.user.IsIconic(self.window):     # 내려 둔 동안은 자리를 돌려준다
            self.reserve(None)
            self.draw_line(False)
            self.placed, self.tucked, self.rest, self.grab, self.moved = None, False, None, None, False
            return
        if self.follow() and (self.options["side"] or self.options["snap"]):
            self.dropped()
            return
        if not self.options["side"]:
            self.fade()
            return
        front = self.covered()
        self.tuck(front)
        self.fade()
        if bool(front) != self.behind:
            self.behind = bool(front)
            self.user.SetWindowPos(self.window, front or self.w.HWND(-1), 0, 0, 0, 0, 0x13)
        now, before, self.last = self.rect(), self.last, self.rect()
        if front or now != before or self.moved or self.grab or self.held():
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
        return bool(self.window and (self.options["side"] or self.options["opacity"] < 100 or self.options["snap"]))

    def let_go(self) -> None:
        """맡던 창을 보통 창으로 돌려놓는다."""
        self.draw_line(False)
        self.listen("")
        self.tucked = self.dock.hidden = False
        if self.window and self.user.IsWindow(self.window):
            self.options = {**self.options, "hide": False}
            self.show(100)
            if self.options["side"]:
                self.back()
        self.reserve(None)
        self.window = None

    def drop(self) -> None:
        """탈이 났을 때: 할 수 있는 만큼 되돌리고 손을 뗀다."""
        try:
            self.let_go()
        except Exception:
            self.window = None
        self.dock.options = dict(DEFAULT)

    def end(self) -> None:
        self.drop()
        self.reserve(None)
        self.user.DestroyWindow(self.line)
        self.user.UnregisterClassW(self.name + "Line", self.here)
        self.user.DestroyWindow(self.own)
        self.user.UnregisterClassW(self.name, self.here)
