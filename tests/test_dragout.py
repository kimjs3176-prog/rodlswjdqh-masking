# SPDX-License-Identifier: AGPL-3.0-or-later
"""윈도우의 진짜 끌기: Edge 창에서 끌기 시작해 탐색기 창에 놓으면 파일이 옮겨진다."""

import http.server
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from worknote import dragout, moving

EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"), os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.isfile(p)), "")
PAGE = b"""<!doctype html><title>dragtest</title><body style="margin:0"><div draggable="true" style="height:100vh;background:#cde">x</div><script>
document.querySelector('div').addEventListener('dragstart', (e) => { e.preventDefault(); fetch('/drag'); });
addEventListener('mousedown', () => fetch('/down')); fetch('/ready');</script>"""


def test_nothing_to_drag():
    assert dragout.drag_files([]) == "fail"
    if sys.platform != "win32":
        assert dragout.drag_files([__file__]) == "fail"


@pytest.mark.skipif(sys.platform != "win32" or not EDGE, reason="윈도우와 Edge")
def test_drags_from_edge_into_explorer(tmp_path):
    import ctypes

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
    user = ctypes.WinDLL("user32")
    user.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, *[ctypes.c_int] * 4, ctypes.c_uint]
    user.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    wide, high = user.GetSystemMetrics(0), user.GetSystemMetrics(1)

    def move(x, y):
        user.mouse_event(0x8001, x * 65535 // wide, y * 65535 // high, 0, 0)       # ABSOLUTE | MOVE
        time.sleep(0.03)

    def wait(ok, seconds=40):
        end = time.time() + seconds
        while time.time() < end and not ok():
            time.sleep(0.2)
        return ok()

    os.startfile(str(target))
    edge = subprocess.Popen([EDGE, f"--app=http://127.0.0.1:{server.server_port}/", f"--user-data-dir={tmp_path / 'edge'}", "--no-first-run", "--window-position=0,0", "--window-size=460,500"])
    shown = []
    try:
        assert wait(lambda: "/ready" in seen), seen
        find = lambda: shown.extend(f["hwnd"] for f in moving.open_folders()["folders"] if f["path"].endswith("받는곳")) or shown
        assert wait(find)
        user.SetWindowPos(shown[0], -1, 480, 0, 500, 500, 0x50)
        time.sleep(1.5)
        move(200, 300)
        user.mouse_event(2, 0, 0, 0, 0)
        time.sleep(0.3)
        for i in range(1, 12):
            move(200 + i * 4, 300)
        assert wait(lambda: "/drag" in seen, 5), (seen, moving.window_at_cursor())
        time.sleep(0.7)
        for i in range(1, 30):
            move(244 + i * 17, 300 + i * 3)
        time.sleep(1)
        user.mouse_event(4, 0, 0, 0, 0)
        assert wait(lambda: bool(result), 15), (seen, moving.window_at_cursor())
        wait(lambda: not files[0].exists(), 15)
        assert result == ["drop"] and sorted(p.name for p in target.iterdir()) == [f.name for f in files] and not any(f.exists() for f in files), (result, list(Path(tmp_path).rglob("*.txt")), moving.window_at_cursor())
    finally:
        user.mouse_event(4, 0, 0, 0, 0)
        for hwnd in shown[:1]:
            user.PostMessageW(hwnd, 0x0010, None, None)
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(edge.pid)], capture_output=True)
        server.shutdown()
