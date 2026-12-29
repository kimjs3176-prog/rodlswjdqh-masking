# SPDX-License-Identifier: AGPL-3.0-or-later
"""화면 한쪽에 붙이기와 투명도. 윈도우에서는 진짜 Edge 창으로 서무비서를 띄워 확인한다."""

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import warnings

import pytest

from worknote import dock
from worknote.server import ApiError, make_server
from worknote.store import Store

EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"), os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.isfile(p)), "")


def test_options_are_checked():
    assert dock.clean({}) == dock.DEFAULT
    got = dock.clean({"side": "top", "width": 9999, "opacity": 3, "reserve": "x", "clear": False, "was": [1, 2, 3]})
    assert got == {"side": "", "width": 1000, "reserve": True, "opacity": 40, "clear": False, "hide": False, "key": "", "snap": True, "was": None}
    assert dock.clean({"side": "left", "width": True, "was": [0, 0, 900, 700]}) == {**dock.DEFAULT, "side": "left", "was": [0, 0, 900, 700]}


def test_lets_go_after_a_surprise(monkeypatch):
    """생각하지 못한 탈이 나면 창을 되돌리고, 다음 부탁은 다시 받는다."""
    log = []

    class Panel:
        def __init__(self, _): self.on = False
        def take(self, options, mark, boot):
            if options["width"] == 999: raise TypeError("탈")
            self.on = True
            return options
        def tick(self):
            if self.on and log[-1:] != ["tick"]: log.append("tick"); raise RuntimeError("탈")
        def drop(self): self.on = False; log.append("drop")
        def busy(self): return self.on
        def pace(self): return 0.01
        def end(self): log.append("end")

    monkeypatch.setattr(dock, "_Panel", Panel)
    d = dock.Dock()
    monkeypatch.setattr(d, "ready", lambda: True)
    with pytest.raises(ValueError, match="다시 해 주세요"):
        d.set({"side": "left", "width": 999}, " #abcdefgh")
    assert wait(lambda: d.thread is None, 5) and log == ["drop", "end"]
    assert d.set({"side": "left", "hide": True}, " #abcdefgh")["hide"] is True
    assert wait(lambda: d.thread is None, 5) and log == ["drop", "end", "tick", "drop", "end"]


def test_places():
    area = (1920, 0, 3840, 1040)
    assert dock.beside(area, "left", 400) == (1920, 0, 2320, 1040) and dock.beside(area, "right", 400) == (3440, 0, 3840, 1040)
    assert dock.beside(area, "left", 5000) == (1920, 0, 3072, 1040)      # 화면을 다 덮지는 않는다
    assert dock.side_of((1950, 10, 2350, 900), area) == "left" and dock.side_of((3000, 10, 3400, 900), area) == "right"


def test_where_it_was_dropped():
    whole, work = (0, 0, 1920, 1080), (0, 0, 1920, 1040)
    at = lambda x, seen: dock.drop_side((x, 20), seen, whole, work, 12)
    assert at(0, (-300, 10, 900, 800)) == "left" and at(1919, (1300, 10, 2500, 800)) == "right"        # 마우스가 화면 끝에 닿았다
    assert at(600, (5, 10, 1200, 800)) == "left" and at(1500, (900, 10, 1915, 800)) == "right"         # 창의 옆을 맞대었다
    assert at(600, (100, 10, 1300, 800)) == "" and at(600, (-200, 10, 1000, 800)) == ""                 # 가운데, 조금 넘친 것
    assert at(600, (0, 0, 1920, 1040)) == ""     # 화면만큼 넓은 창
    second = (1920, 0, 3840, 1080)
    assert dock.drop_side((1921, 20), (1700, 0, 2300, 800), second, second, 12) == "left"


@pytest.mark.parametrize("steps, dropped", [
    ([(5, "A", 0, 400), (5, "A", 1, 400), (5, "B", 1, 600), (20, "B", 0, 600)], 1),                           # 끄는 동안 창이 따라온다
    ([(5, "A", 0, 400), (5, "A", 1, 400), (5, "A", 1, 0), (1, "A", 0, 0), (20, "half", 0, 0)], 1),            # 테두리만 보이다가 놓을 때 옮겨 간다
    ([(5, "A", 0, 800), (5, "wider", 1, 900), (20, "wider", 0, 900)], 0),                                      # 가장자리를 끌어 넓혔다
    ([(5, "A", 0, 700), (3, "A", 1, 700), (20, "half", 0, 700)], 0),                                           # 제목 줄의 단추를 눌렀다
])
def test_notices_a_drag(steps, dropped, monkeypatch):
    rects = {"A": (100, 50, 800, 600), "B": (300, 90, 1000, 640), "half": (0, 0, 512, 700), "wider": (100, 50, 900, 600)}
    p, clock, state = object.__new__(dock._Panel), [0.0], {}
    monkeypatch.setattr(dock.time, "monotonic", lambda: clock[0])
    p.user, p.window, p.rest, p.grab, p.big, p.moved, p.used_it, p.freed, p.at, p.still = type("User", (), {"IsZoomed": lambda self, w: False})(), 1, None, None, False, False, False, 0.0, [], (None, 0.0)
    p.rect, p.held, p.mouse, p.active, p.scale = lambda: rects[state["rect"]], lambda: state["held"], lambda: (state["x"], 60), lambda: True, lambda: 1.0
    seen = []
    for times, rect, held, x in steps:
        state.update(rect=rect, held=held, x=x)
        for _ in range(times):
            if p.follow():
                seen.append(p.rest)             # 끌기 전의 자리를 기억하고 있어야 떼었을 때 돌아간다
            clock[0] += dock.DRAG
    assert seen == [rects["A"]] * dropped

def test_the_room_a_panel_keeps_is_not_the_edge():
    whole, work, bar = (0, 0, 1024, 768), (420, 0, 1024, 720), (0, 0, 420, 720)
    assert dock.with_bar(work, bar, whole) == (0, 0, 1024, 720) and dock.with_bar((0, 0, 604, 720), (604, 0, 1024, 720), whole) == (0, 0, 1024, 720)
    assert dock.drop_side((512, 100), (420, 0, 722, 360), whole, dock.with_bar(work, bar, whole), 12) == ""       # 끌어낸 창이 비워 둔 자리 옆에 놓였다
    assert dock.with_bar((1024, 0, 2048, 720), bar, (1024, 0, 2048, 768)) == (1024, 0, 2048, 720)                 # 다른 화면
    assert dock.with_bar(work, None, whole) == work


def test_pulled_out_window_stays_under_the_mouse():
    work = (0, 0, 1920, 1040)
    assert dock.pulled_out((1200, 800), (700, 50, 1120, 1090), (910, 60), work) == (310, 50, 1510, 850)
    assert dock.pulled_out((1200, 800), (100, 500, 520, 1540), (110, 510), work) == (81, 240, 1281, 1040)
    assert dock.pulled_out((3000, 2000), (700, 50, 1120, 1090), (910, 60), work) == work


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    store = Store(tmp_path / "home" / "w.db")
    store.set_setting("update_auto", "0")
    server, api = make_server(store, token="docktest")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    api.url = f"http://127.0.0.1:{server.server_address[1]}/?t=docktest"
    yield api
    api.dock.close()
    server.shutdown()


def test_api(api, monkeypatch):
    if sys.platform != "win32":
        with pytest.raises(ApiError, match="Windows"):
            api.do_dock({"options": {"side": "left"}, "mark": " #abcdefgh"})
    with pytest.raises(ApiError):
        api.do_dock({"options": [], "mark": " #abcdefgh"})
    monkeypatch.setattr(api.dock, "set", lambda o, m, b: {**dock.clean(o), "other": b})
    api.do_dock({"options": {"side": "left", "width": 500}, "mark": " #abcdefgh"})
    assert json.loads(api.store.get_setting("dock"))["width"] == 500
    api.do_dock({"options": {"side": ""}, "mark": " #abcdefgh", "boot": True})      # 두 번째 창은 설정을 바꾸지 않는다
    assert json.loads(api.store.get_setting("dock"))["side"] == "left"


def test_second_start_calls_the_hidden_panel(api):
    from worknote import app as launcher

    assert launcher.show_hidden(api.url) is False       # 숨은 패널이 없으면 창을 하나 더 연다
    api.dock.hidden, api.dock.thread = True, threading.current_thread()
    assert launcher.show_hidden(api.url) is True and api.dock.call.is_set()
    api.dock.hidden, api.dock.thread = False, None
    assert launcher.show_hidden("http://127.0.0.1:9/?t=x") is False


def wait(ok, seconds=20):
    end = time.time() + seconds
    while time.time() < end and not ok():
        time.sleep(0.1)
    return ok()


@pytest.mark.skipif(sys.platform != "win32" or not EDGE, reason="윈도우와 Edge")
def test_docks_a_real_window(api, tmp_path, monkeypatch):
    from ctypes import wintypes

    user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    user.SetThreadDpiAwarenessContext.argtypes, user.SetThreadDpiAwarenessContext.restype = [ctypes.c_void_p], ctypes.c_void_p
    user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    user.GetDC.restype, gdi.GetPixel.argtypes = wintypes.HDC, [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    dwm = ctypes.WinDLL("dwmapi")
    dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    wide, high = user.GetSystemMetrics(0), user.GetSystemMetrics(1)

    def work():
        r = wintypes.RECT()
        user.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
        return r.left, r.top, r.right, r.bottom

    def seen(hwnd):
        r = wintypes.RECT()
        dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), 16)
        return r.left, r.top, r.right, r.bottom

    def outer(hwnd):
        r = wintypes.RECT()
        user.GetWindowRect(hwnd, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def find(text):
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def look(hwnd, _):
            t = ctypes.create_unicode_buffer(300)
            user.GetWindowTextW(wintypes.HWND(hwnd), t, 300)
            if text in t.value and user.IsWindowVisible(wintypes.HWND(hwnd)):
                found.append(hwnd)
            return True
        user.EnumWindows(look, 0)
        return found

    def pixel():                                # 창의 넓은 빈 곳이 화면에 실제로 어떤 색으로 보이는지
        r, dc = seen(hwnd), user.GetDC(None)
        try:
            return [gdi.GetPixel(dc, (r[0] + r[2]) // 2, r[1] + (r[3] - r[1]) * k // 10) for k in range(4, 9)]
        finally:
            user.ReleaseDC(None, wintypes.HDC(dc))

    free = work()
    api.store.set_setting("dock", json.dumps({"side": "right", "width": 520}))      # 지난번에 붙여 두었다: 켜면 저절로 붙는다
    edge = subprocess.Popen([EDGE, f"--app={api.url}", f"--user-data-dir={tmp_path / 'edge'}", "--no-first-run", "--window-position=40,30", "--window-size=700,600", "--disable-features=msEdgeSidebarV2"])
    others = []
    try:
        assert wait(lambda: api.dock.options["side"] == "right", 60), find("서무비서")
        assert wait(lambda: any(t for t in find("서무비서")))
        hwnd = find("서무비서")[0]
        saved = lambda: json.loads(api.store.get_setting("dock"))
        time.sleep(1)
        r = seen(hwnd)
        report = {"screen": (wide, high), "free": free, "work": work(), "seen": r}
        assert abs(r[2] - wide) <= 2 and r[2] - r[0] < wide * 0.7 and abs(work()[2] - r[0]) <= 2 and work()[0] == 0, report
        assert user.GetWindowLongW(hwnd, -20) & 8, "항상 위"
        width = r[2] - r[0]

        # 반대쪽으로 끌어다 놓은 셈: 따라가 붙고 설정에 남는다
        o = outer(hwnd)
        user.SetWindowPos(hwnd, None, 60, 60, o[2] - o[0], o[3] - o[1], 0x14)
        assert wait(lambda: abs(seen(hwnd)[0]) <= 2 and saved()["side"] == "left"), (seen(hwnd), saved())
        assert wait(lambda: abs(work()[0] - width) <= 3 and work()[2] == free[2]), (work(), width)

        # 안쪽 가장자리를 끌어 넓힌 셈
        o = outer(hwnd)
        user.SetWindowPos(hwnd, None, o[0], o[1], o[2] - o[0] + 60, o[3] - o[1], 0x14)
        assert wait(lambda: abs(work()[0] - width - 60) <= 4), (work(), width, saved())
        assert wait(lambda: saved()["width"] > 520, 5), saved()      # 설정은 창을 옮긴 바로 뒤에 저장된다

        # 내려 두면 자리를 돌려주고, 다시 띄우면 붙는다
        user.ShowWindow(hwnd, 6)
        assert wait(lambda: work() == free), work()
        user.ShowWindow(hwnd, 9)
        assert wait(lambda: work()[0] > 300 and abs(seen(hwnd)[0]) <= 2), (work(), seen(hwnd))

        def ask(**change):                      # 화면이 하는 일: 제목 끝에 표시를 붙이고 부탁한다
            mark = " #testmark"
            user.SetWindowTextW(wintypes.HWND(hwnd), "서무비서" + mark)
            return api.do_dock({"options": {**saved(), **change}, "mark": mark})["dock"]

        # 비치기: 화면에 보이는 색이 정말 바뀌고, 100 이면 되돌아온다
        user.SetCursorPos(wide - 5, high // 2)
        time.sleep(1)
        solid = pixel()
        ask(opacity=40, clear=False)
        assert wait(lambda: all(a != b for a, b in zip(pixel(), solid)), 5), (solid, pixel())
        ask(opacity=100)
        assert wait(lambda: pixel() == solid, 5), (solid, pixel())
        assert not user.GetWindowLongW(hwnd, -20) & 0x80000

        # 좁게: 창이 그만큼 좁아지지 않더라도 비운 자리와 창은 딱 맞는다
        ask(width=360)
        time.sleep(0.5)
        r = seen(hwnd)
        warnings.warn(f"좁게(360): 실제 {r[2] - r[0]}, 화면 {wide}x{high}", stacklevel=1)
        assert r[2] - r[0] < width and abs(work()[0] - r[2]) <= 2 and abs(r[0]) <= 2, (r, work())

        # 다른 프로그램을 쓰는 동안: 비치다가 마우스를 올리면 또렷해진다
        user.WindowFromPoint.argtypes, user.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
        user.GetAncestor.argtypes, user.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
        red = 0x0000FF

        user.SetForegroundWindow.argtypes = [wintypes.HWND]
        user.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t]

        def stack():                            # 보이는 창을 앞에서부터: 이름, 항상 위인지, 자리
            out = []

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def look(w, _):
                if user.IsWindowVisible(wintypes.HWND(w)):
                    t = ctypes.create_unicode_buffer(300)
                    user.GetWindowTextW(wintypes.HWND(w), t, 300)
                    out.append((t.value[-24:], bool(user.GetWindowLongW(w, -20) & 8), outer(w)))
                return True
            user.EnumWindows(look, 0)
            return out[:12]

        def paper(geometry, full):              # 빨간 창을 띄워 그 프로그램을 쓰는 것처럼 한다
            code = f"import tkinter as t; r=t.Tk(); r.title('RedPaper'); r.configure(bg='#ff0000'); r.geometry('{geometry}'); r.attributes('-fullscreen', {full}); r.mainloop()"
            p = subprocess.Popen([sys.executable, "-c", code], creationflags=0x08000000)
            others.append(p)
            assert wait(lambda: find("RedPaper"))
            time.sleep(1)
            sheet = find("RedPaper")[0]
            user.SetCursorPos(wide - 200, high // 2)

            def use():
                user.SetWindowPos(sheet, -1, 0, 0, 0, 0, 0x13)              # 빌드 컴퓨터에 원래 떠 있는 창보다 앞에
                user.keybd_event(0x12, 0, 0, 0)                             # Alt 를 눌러야 다른 프로그램을 앞으로 부를 수 있다
                user.SetForegroundWindow(sheet)
                user.keybd_event(0x12, 0, 2, 0)
                time.sleep(0.2)
                return user.GetForegroundWindow() == sheet
            assert wait(use, 8), stack()
            if not full:
                user.SetWindowPos(sheet, hwnd, 0, 0, 0, 0, 0x13)            # 패널 바로 뒤에
            return p

        def under():                            # 패널 한가운데를 누르면 눌리는 창
            r = seen(hwnd)
            return user.GetAncestor(user.WindowFromPoint(wintypes.POINT((r[0] + r[2]) // 2, (r[1] + r[3]) // 2)), 2)

        def behind():                           # 실패했을 때 볼 것: 패널 자리에 보이는 창과 지금 쓰는 창
            names = []
            for w in (under(), user.GetForegroundWindow()):
                t = ctypes.create_unicode_buffer(300)
                user.GetWindowTextW(wintypes.HWND(w), t, 300)
                names.append(t.value)
            return pixel(), names, seen(hwnd), work(), stack()

        def clear():                            # 바탕색이 그대로 보인다. 너비가 바뀌면 몇 점은 글자나 메뉴 위에 놓인다
            return pixel().count(solid[0]) >= 3 and red not in pixel()

        assert len(set(solid)) == 1, solid
        ask(opacity=40, clear=True)
        first = paper(f"{wide}x{high - 150}+0+0", False)
        assert wait(lambda: solid[0] not in pixel() and red not in pixel(), 5), (solid, pixel())
        user.SetCursorPos(100, high // 2)
        assert wait(lambda: clear(), 5), (solid, pixel())
        ask(opacity=100)

        # 자동 숨김: 다른 창을 쓰면 줄만 남고 누르면 뒤의 창이 눌린다. 줄에 마우스를 대면 나온다
        free_now = work()
        ask(hide=True)
        user.SetCursorPos(wide - 200, high // 2)
        assert wait(lambda: pixel() == [red] * 5, 8), behind()
        assert under() != hwnd and 3 <= work()[0] <= 12 < free_now[0], (work(), free_now)
        dc = user.GetDC(None)
        assert gdi.GetPixel(dc, 2, high // 2) == 0x4AE1FF, hex(gdi.GetPixel(dc, 2, high // 2))
        user.SetCursorPos(1, high // 2)
        assert wait(lambda: clear() and under() == hwnd, 5), behind()
        user.SetCursorPos(150, high // 2)       # 나온 창 안에 있는 동안은 그대로
        time.sleep(1.2)
        assert clear(), behind()
        user.SetCursorPos(wide - 200, high // 2)
        assert wait(lambda: pixel() == [red] * 5, 5), behind()

        # 단축키와 다시 켜기: 숨은 패널을 불러 바로 쓰고, 다시 누르면 쓰던 창으로 돌아간다
        def press(letter):
            for k, up in ((0x11, 0), (0x12, 0), (ord(letter), 0), (ord(letter), 2), (0x12, 2), (0x11, 2)):
                user.keybd_event(k, 0, up, 0)

        sheet = find("RedPaper")[0]
        assert user.RegisterHotKey(None, 9, 0x4003, ord("Q"))               # 다른 프로그램이 맡은 키
        with pytest.raises(ApiError, match="다른 키"):
            ask(key="Q")
        user.UnregisterHotKey(None, 9)
        ask(key="S")
        assert wait(lambda: pixel() == [red] * 5, 8), behind()
        for _ in range(2):
            press("S")
            assert wait(lambda: clear() and user.GetForegroundWindow() == hwnd, 5), behind()
            time.sleep(1)
            assert clear(), behind()            # 마우스가 밖에 있어도 쓰는 동안은 숨지 않는다
            press("S")
            assert wait(lambda: pixel() == [red] * 5 and user.GetForegroundWindow() == sheet, 5), behind()
        assert wait(lambda: api.dock.hidden, 3)
        from worknote import app as launcher
        assert launcher.show_hidden(api.url) is True
        assert wait(lambda: clear() and not api.dock.hidden, 5), behind()
        press("S")
        assert wait(lambda: pixel() == [red] * 5, 5), behind()
        ask(hide=False, key="")
        assert wait(lambda: clear() and abs(work()[0] - free_now[0]) <= 2, 5), (behind(), free_now)
        first.kill()

        # 화면을 가득 채운 창(발표)은 가리지 않고, 끝나면 돌아온다
        show = paper(f"{wide}x{high}+0+0", True)
        assert wait(lambda: pixel() == [red] * 5, 5), behind()
        show.kill()
        assert wait(lambda: clear(), 8), behind()

        # 겹쳐 두기: 자리를 비우지 않는다. 떼면 보통 창이 된다
        ask(reserve=False)
        assert wait(lambda: work() == free) and abs(seen(hwnd)[0]) <= 2, (work(), seen(hwnd))
        got = ask(side="", reserve=True)
        assert got["side"] == "" and wait(lambda: work() == free)
        assert not user.GetWindowLongW(hwnd, -20) & 8 and seen(hwnd)[3] - seen(hwnd)[1] < free[3] - free[1], seen(hwnd)
        ask(snap=False)
        assert wait(lambda: api.dock.thread is None, 5), "할 일이 없으면 쉰다"

        # 제목 줄을 끌어 화면 끝에 놓으면 붙고, 끌어내면 원래 크기로 떨어진다
        user.mouse_event.argtypes = [wintypes.DWORD, ctypes.c_int, ctypes.c_int, wintypes.DWORD, ctypes.c_size_t]

        user.SendMessageW.argtypes, user.SendMessageW.restype = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], ctypes.c_ssize_t
        user.GetWindowThreadProcessId.argtypes, user.GetWindowThreadProcessId.restype = [wintypes.HWND, ctypes.c_void_p], wintypes.DWORD
        user.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.c_void_p]

        class GuiThread(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), *[(k, wintypes.HWND) for k in ("active", "focus", "capture", "menu", "move", "caret")], ("rect", wintypes.RECT)]
        trace, follow = [], dock._Panel.follow

        def watched(self):                      # 실패했을 때 볼 것: 끄는 동안 프로그램이 본 것 (바뀔 때만)
            done = follow(self)
            now = (self.options["side"], self.rect(), self.held(), self.active(), self.moved, bool(self.grab), done)
            if not trace or type(trace[-1]) is dict or trace[-1][:-1] != now:
                trace.append((*now, self.mouse()))
            return done
        monkeypatch.setattr(dock._Panel, "follow", watched)

        def drag(x, y):
            trace.clear()
            spots = {}

            def grip():                         # 제목 줄에서 정말 잡히는 곳(HTCAPTION). 크기가 막 바뀐 창은 단추 자리가 뒤늦게 정해진다
                r = seen(hwnd)
                spots.clear()
                for part in (50, 40, 60, 30, 70):
                    px, py = r[0] + (r[2] - r[0]) * part // 100, r[1] + 14
                    top = user.GetAncestor(user.WindowFromPoint(wintypes.POINT(px, py)), 2)
                    spots[px, py] = (user.SendMessageW(hwnd, 0x84, 0, py << 16 | px), top == hwnd)
                return next((at for at, got in spots.items() if got == (2, True)), None)
            assert wait(grip, 5), f"{spots} {stack()}"
            a = grip()
            user.SetCursorPos(*a)
            time.sleep(0.3)
            trace.append(dict(spots))
            user.mouse_event(2, 0, 0, 0, 0)
            nudge = iter(range(6, 60))

            def moving():                       # 느린 컴퓨터에서는 브라우저가 끌기를 늦게 시작한다. 그 전에 놓으면 창이 꿈쩍도 않는다
                user.SetCursorPos(a[0] + next(nudge, 60), a[1] + 6)
                info = GuiThread(cbSize=ctypes.sizeof(GuiThread))
                user.GetGUIThreadInfo(user.GetWindowThreadProcessId(hwnd, None), ctypes.byref(info))
                return info.flags & 2           # GUI_INMOVESIZE
            if not wait(moving, 5):
                user.mouse_event(4, 0, 0, 0, 0)
                raise AssertionError(f"끌기가 시작되지 않는다: {outer(hwnd)} {trace} {stack()}")
            for k in range(1, 16):
                user.SetCursorPos(a[0] + (x - a[0]) * k // 15, a[1] + (y - a[1]) * k // 15)
                time.sleep(0.03)
            time.sleep(0.1)
            user.mouse_event(4, 0, 0, 0, 0)

        ask(snap=True, width=420)
        user.SetWindowPos(hwnd, None, 160, 60, 700, 560, 0x14)
        time.sleep(0.5)
        start = outer(hwnd)
        drag(wide // 2 + 40, 200)               # 가운데에 놓으면 아무 일도 없다
        time.sleep(1)
        assert saved()["side"] == "" and work() == free and outer(hwnd) != start, (start, outer(hwnd), saved(), stack())
        start = outer(hwnd)
        full = ctypes.c_int()                   # '끄는 동안 창 내용 표시': 서버는 꺼져 있고 보통 PC 는 켜져 있다. 둘 다 본다
        user.SystemParametersInfoW(0x26, 0, ctypes.byref(full), 0)
        for x, side, show_window in ((0, "left", 0), (wide - 1, "right", 0), (0, "left", 1), (wide - 1, "right", 1)):
            user.SystemParametersInfoW(0x25, show_window, None, 0)
            drag(x, 300)
            assert wait(lambda: saved()["side"] == side, 8), f"{outer(hwnd)} {saved()} {trace} {stack()}"
            time.sleep(1)
            r = seen(hwnd)
            assert abs((r[0] if side == "left" else r[2] - wide)) <= 2 and r[2] - r[0] < wide * 0.6 and work() != free, (r, work())
            assert user.GetWindowLongW(hwnd, -20) & 8 and saved()["width"] == 420 and saved()["was"] == list(start), (saved(), start)
            drag(wide // 2, 100)
            assert wait(lambda: saved()["side"] == "" and work() == free, 8), f"{outer(hwnd)} {saved()} {work()} {trace} {stack()}"
            o = outer(hwnd)
            assert abs(o[2] - o[0] - (start[2] - start[0])) <= 2 and abs(o[3] - o[1] - (start[3] - start[1])) <= 2, (o, start)
            assert not user.GetWindowLongW(hwnd, -20) & 8
            time.sleep(0.5)
            start = outer(hwnd)
        user.SystemParametersInfoW(0x25, full.value, None, 0)

        # 붙인 채 닫으면 비워 둔 자리를 돌려준다
        ask(side="right")
        assert wait(lambda: work()[2] < free[2])
        user.PostMessageW(hwnd, 0x10, 0, 0)
        assert wait(lambda: work() == free and api.dock.thread is None), work()
    finally:
        for p in others:
            p.kill()
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(edge.pid)], capture_output=True)
