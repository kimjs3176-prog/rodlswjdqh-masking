# SPDX-License-Identifier: AGPL-3.0-or-later
"""윈도우의 진짜 끌기: Edge 창에서 끌기 시작해 탐색기 창에 놓으면 파일이 옮겨진다."""

import contextlib
import ctypes
import http.server
import json
import os
import subprocess
import sys
import threading
import time

import pytest

from worknote import dragout, moving
from worknote.server import make_server
from worknote.store import Store

EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"), os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.isfile(p)), "")
PAGE = b"""<!doctype html><title>dragtest</title><body style="margin:0"><div draggable="true" style="height:100vh;background:#cde">x</div><script>
document.querySelector('div').addEventListener('dragstart', (e) => { e.preventDefault(); fetch('/drag'); });
addEventListener('mousedown', () => fetch('/down')); fetch('/ready');</script>"""


def test_nothing_to_drag():
    assert dragout.drag_files([]) == "fail"
    if sys.platform != "win32":
        assert dragout.drag_files([__file__]) == "fail"


windows = pytest.mark.skipif(sys.platform != "win32" or not EDGE, reason="윈도우와 Edge")


def wait(ok, seconds=40):
    end = time.time() + seconds
    while time.time() < end and not ok():
        time.sleep(0.2)
    return ok()


class Mouse:
    def __init__(self):
        self.user = ctypes.WinDLL("user32")
        self.user.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, *[ctypes.c_int] * 4, ctypes.c_uint]
        self.user.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        self.wide, self.high = self.user.GetSystemMetrics(0), self.user.GetSystemMetrics(1)

    def move(self, x, y):
        self.user.mouse_event(0x8001, x * 65535 // self.wide, y * 65535 // self.high, 0, 0)       # ABSOLUTE | MOVE
        time.sleep(0.03)

    def button(self, down):
        self.user.mouse_event(2 if down else 4, 0, 0, 0, 0)

    def grab(self, x, y):
        """누른 채 오른쪽으로 조금 끈다."""
        self.move(x, y)
        self.button(True)
        time.sleep(0.3)
        for i in range(1, 12):
            self.move(x + i * 4, y)

    def drop(self, x, y):
        """탐색기 창까지 끌고 가 놓는다."""
        time.sleep(0.7)
        for i in range(1, 30):
            self.move(x + 44 + i * 17, y)
        time.sleep(1)
        self.button(False)


@contextlib.contextmanager
def desktop(url, target, profile, ready):
    """왼쪽에 Edge 앱 창, 오른쪽에 target 을 연 탐색기 창."""
    mouse, shown = Mouse(), []
    os.startfile(str(target))
    edge = subprocess.Popen([EDGE, f"--app={url}", f"--user-data-dir={profile}", "--no-first-run", "--window-position=0,0", "--window-size=460,700"])
    try:
        assert wait(ready)
        assert wait(lambda: shown.extend(f["hwnd"] for f in moving.open_folders()["folders"] if f["path"].endswith(target.name)) or shown)
        mouse.user.SetWindowPos(shown[0], -1, 480, 0, 500, 700, 0x50)
        time.sleep(1.5)
        yield mouse
    finally:
        mouse.button(False)
        for hwnd in shown[:1]:
            mouse.user.PostMessageW(hwnd, 0x0010, None, None)
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(edge.pid)], capture_output=True)


@windows
def test_drags_from_edge_into_explorer(tmp_path):
    source, target = tmp_path / "보내는곳", tmp_path / "받는곳"
    source.mkdir(), target.mkdir()
    files = [source / "가 보고서.txt", source / "나 보고서.txt"]
    for f in files:
        f.write_text("내용", encoding="utf-8")
    seen, result = [], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if self.path == "/drag":
                result.append(dragout.drag_files([str(f) for f in files]))
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(PAGE if self.path == "/" else b"")

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with desktop(f"http://127.0.0.1:{server.server_port}/", target, tmp_path / "edge", lambda: "/ready" in seen) as mouse:
            mouse.grab(200, 300)
            assert wait(lambda: "/drag" in seen, 5), (seen, moving.window_at_cursor())
            mouse.drop(200, 300)
            assert wait(lambda: bool(result), 15), (seen, moving.window_at_cursor())
            wait(lambda: not files[0].exists(), 15)
            assert result == ["drop"] and sorted(p.name for p in target.iterdir()) == [f.name for f in files] and not any(f.exists() for f in files), (result, list(tmp_path.rglob("*.txt")))
    finally:
        server.shutdown()


@windows
def test_app_list_drags_into_explorer(tmp_path, monkeypatch):
    """서무비서의 파일 찾기 목록에서 끌어 탐색기에 놓으면 옮겨지고, 고정 목록에서도 빠진다."""
    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path / "home"))
    source, target = tmp_path / "보내는곳", tmp_path / "끌어온곳"
    for d in (tmp_path / "home", source, target):
        d.mkdir()
    file = source / "가 보고서.txt"
    file.write_text("내용", encoding="utf-8")
    store = Store(tmp_path / "home" / "w.db")
    store.set_setting("file_folders", str(source))
    store.set_setting("file_pins", json.dumps([str(file)]))
    store.set_setting("update_auto", "0")
    server, api = make_server(store, token="dragtest")
    asked, results, found = [], [], []

    def dragger(paths):
        asked.append(paths)
        results.append(dragout.drag_files(paths))
        return results[-1]

    api.dragger = dragger
    real = api.do_find
    api.do_find = lambda body: found.append(1) or real(body)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    pins = lambda: json.loads(store.get_setting("file_pins"))
    try:
        with desktop(f"http://127.0.0.1:{server.server_port}/?t=dragtest#/files", target, tmp_path / "edge", lambda: bool(found)) as mouse:
            for y in range(200, 620, 22):                       # 줄이 있는 높이를 찾아 끈다
                mouse.grab(150, y)
                if wait(lambda: bool(asked), 1):
                    break
                mouse.button(False)
            assert asked == [[str(file)]]
            mouse.drop(150, y)
            assert wait(lambda: bool(results), 15)
            assert wait(lambda: not file.exists() and pins() == [], 20), (results, pins(), list(tmp_path.rglob("*.txt")))
            assert results == ["drop"] and [p.name for p in target.iterdir()] == [file.name]
    finally:
        server.shutdown()
        store.close()
