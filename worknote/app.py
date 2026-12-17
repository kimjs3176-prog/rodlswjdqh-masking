# SPDX-License-Identifier: AGPL-3.0-or-later
"""업무수첩 실행: 안쪽 서버를 켜고, 주소창 없는 전용 창(Edge·Chrome 의 앱 창)으로 화면을 띄운다."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from .server import make_server
from .store import Store, data_dir

IDLE_LIMIT = 300        # 창에서 소식이 이만큼(초) 없으면 닫힌 것으로 본다
GONE_LIMIT = 45         # 창 프로세스가 끝난 뒤 소식이 이만큼(초) 없으면 닫힌 것으로 본다 (화면은 20초마다 소식을 보낸다)
BYE_GRACE = 4           # 창이 닫힌다고 알린 뒤 이만큼 기다린다 (새로 고침이면 곧 다시 소식이 온다)


def find_browser() -> str | None:
    """앱 창으로 띄울 수 있는 브라우저(Edge → Chrome). 없으면 None."""
    if sys.platform != "win32":
        return None
    roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData")]
    for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for root in roots:
            if root and os.path.isfile(os.path.join(root, rel)):
                return os.path.join(root, rel)
    return None


def open_window(url: str) -> subprocess.Popen | None:
    """전용 창을 띄운다. 띄운 창의 프로세스를 돌려준다 (기본 브라우저로 열었으면 None)."""
    browser = find_browser()
    if browser:
        profile = data_dir() / "window"        # 평소 쓰는 브라우저와 섞이지 않는 따로 된 창
        try:
            return subprocess.Popen([browser, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1240,820",
                                     "--no-first-run", "--no-default-browser-check", "--disable-sync",
                                     "--disable-features=Translate,msEdgeTranslate"])
        except OSError:
            pass
    webbrowser.open(url)
    return None


def _running_instance() -> str | None:
    """이미 켜져 있으면 그 주소를 돌려준다 (두 번 실행하면 창만 하나 더 연다)."""
    try:
        info = json.loads((data_dir() / "running.json").read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{int(info['port'])}"
        request = urllib.request.Request(f"{url}/api/ping", data=b"{}", headers={"X-Token": info["token"]})
        with urllib.request.urlopen(request, timeout=1.5) as response:
            if response.status == 200:
                return f"{url}/?t={info['token']}"
    except (OSError, ValueError, KeyError):
        pass
    return None


def run() -> int:
    existing = _running_instance()
    if existing:
        open_window(existing)
        return 0
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    store = Store()
    try:
        store.auto_backup()
    except (OSError, sqlite3.Error):
        pass                                    # 백업을 못 남겨도 프로그램은 켠다
    server, api = make_server(store)
    port = server.server_address[1]
    mark = folder / "running.json"
    mark.write_text(json.dumps({"port": port, "token": api.token, "pid": os.getpid()}), encoding="utf-8")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    window = open_window(f"http://127.0.0.1:{port}/?t={api.token}")
    try:
        last = time.monotonic()
        while True:
            time.sleep(0.5)
            now = time.monotonic()
            if now - last > 30:                 # PC 가 잠들었다 깨어났다 — 그동안의 침묵은 세지 않는다
                api.last_seen = now
            last = now
            if window is not None and window.poll() is not None and now - api.last_seen > GONE_LIMIT:
                break
            if api.bye_at is not None and now - api.bye_at > BYE_GRACE:
                break
            if now - api.last_seen > IDLE_LIMIT:
                break
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        with api.lock:
            store.purge_empty()
            store.close()
        try:
            mark.unlink()
        except OSError:
            pass
    return 0
