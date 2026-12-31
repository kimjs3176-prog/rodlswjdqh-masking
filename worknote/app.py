# SPDX-License-Identifier: AGPL-3.0-or-later
"""서무비서 실행: 안쪽 서버를 켜고, 주소창 없는 전용 창(Edge·Chrome 의 앱 창)으로 화면을 띄운다."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__, autostart, updates
from .server import make_server
from .store import Store, data_dir

BACKUP_EVERY = 600      # 켜 둔 채 날이 바뀌어도 자동 백업이 남도록 이만큼(초)마다 살핀다

IDLE_LIMIT = 300        # (기본 브라우저 탭으로 열었을 때) 소식이 이만큼(초) 없으면 닫힌 것으로 본다
GONE_LIMIT = 150        # 창 프로세스가 끝난 뒤 소식이 이만큼(초) 없으면 닫힌 것으로 본다 (가려진 창은 1분에 한 번만 소식을 보낸다)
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
                                     "--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-background-mode",
                                     "--disable-features=Translate,msEdgeTranslate"])
        except OSError:
            pass
    webbrowser.open(url)
    return None


def _ask(url: str, token: str, what: str) -> dict | None:
    request = urllib.request.Request(f"{url}/api/{what}", data=b"{}", headers={"X-Token": token})
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))       # 회사 프록시로 돌아가지 않게
    with direct.open(request, timeout=1.5) as response:
        return json.loads(response.read()) if response.status == 200 else None


def show_hidden(address: str) -> bool:
    """켜져 있는 서무비서의 패널이 숨어 있으면 앞으로 부른다."""
    url, token = address.split("/?t=")
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)       # 방금 누른 것은 이쪽이라, 저쪽이 창을 앞으로 내도 된다고 허락한다
    try:
        return bool((_ask(url, token, "show") or {}).get("shown"))
    except (OSError, ValueError):               # 앞 버전이 켜져 있다
        return False


def _running_instance() -> str | None:
    """이미 켜져 있으면 그 주소를 돌려준다 (두 번 실행하면 창만 하나 더 연다)."""
    try:
        info = json.loads((data_dir() / "running.json").read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{int(info['port'])}"
        if _ask(url, info["token"], "ping") is not None:
            return f"{url}/?t={info['token']}"
    except (OSError, ValueError, KeyError):
        pass
    return None


def tell(message: str) -> None:
    """창을 띄우지 못할 때 알리는 말."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "서무비서", 0x40)
    elif sys.stderr:
        print(message, file=sys.stderr)


def acquire_lock(folder: Path):
    """한 번에 하나만 켜지도록 잠금 파일을 잡는다. 이미 다른 서무비서가 잡고 있으면 None.

    잠금은 프로세스가 끝나면(비정상 종료 포함) 운영체제가 풀어 준다.
    """
    handle = open(folder / "lock", "a+b")       # noqa: SIM115 — 프로그램이 끝날 때까지 열어 둔다
    try:
        handle.seek(0)
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def _is_broken(e: sqlite3.Error) -> bool:
    """자료 파일이 정말 망가졌는지. 디스크가 찼거나, 읽기 전용이거나, 다른 프로그램이 잡고 있는 것은 망가진 것이 아니다."""
    return (getattr(e, "sqlite_errorcode", 0) or 0) & 0xFF in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def open_store(folder: Path) -> tuple[Store, str]:
    """자료를 연다. 멀쩡한 파일을 열지 못하는 형편이면(디스크 가득 참 등) 손대지 않고 오류를 그대로 낸다. 파일이 망가졌으면 옆으로 치워 두고 가장 새 자동 백업으로 되돌린다. (자료, 화면에 알릴 말)"""
    path = folder / "worknote.db"
    store = None
    try:
        store = Store(path)
        if store.db.execute("PRAGMA quick_check").fetchone()[0] == "ok":
            return store, ""
    except sqlite3.DatabaseError as e:
        if not _is_broken(e):
            if store is not None:
                store.close()
            raise
    if store is not None:
        store.close()
    aside = folder / f"worknote_망가짐_{datetime.now():%Y%m%d_%H%M%S}.db"
    path.replace(aside)
    for tail in ("-journal", "-wal", "-shm"):   # 치워 둔 파일을 나중에 살려 볼 수 있게 딸린 파일도 함께 둔다
        if (folder / f"worknote.db{tail}").exists():
            (folder / f"worknote.db{tail}").replace(folder / f"{aside.name}{tail}")
    store = Store(path)
    for backup in store.backups():
        if not backup["auto"]:
            continue
        try:
            store.restore((store.backup_dir() / backup["name"]).read_bytes())
        except (ValueError, OSError):
            continue
        day = backup["name"][9:17]
        return store, (f"자료 파일이 망가져 {day[:4]}-{day[4:6]}-{day[6:]} 자동 백업으로 되돌렸습니다. "
                       f"망가진 파일은 {aside.name} 으로 남겨 두었습니다.")
    return store, f"자료 파일이 망가져 읽을 수 없어 새로 시작했습니다. 망가진 파일은 {aside.name} 으로 남겨 두었습니다."


def should_exit(now: float, last_seen: float, bye_at: float | None, window_open: bool | None) -> bool:
    """창이 닫혔다고 볼 때인지. window_open: 전용 창 프로세스가 살아 있는지 (기본 브라우저로 열었으면 None)."""
    if bye_at is not None and now - bye_at > BYE_GRACE:
        return True                             # 창이 닫힌다고 알린 뒤 다시 소식이 없다
    if window_open is None:
        return now - last_seen > IDLE_LIMIT
    return not window_open and now - last_seen > GONE_LIMIT


def run() -> int:
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    lock = acquire_lock(folder)
    if lock is None and "--after-update" in sys.argv:      # 업데이트한 앞 프로그램이 자료를 닫고 끝날 때까지 기다린다
        for _ in range(120):
            time.sleep(0.25)
            lock = acquire_lock(folder)
            if lock is not None:
                break
    if lock is None and autostart.FLAG in sys.argv:         # 윈도우와 함께 켜졌는데 이미 켜 두었다
        return 0
    if lock is None:                            # 이미 켜져 있다(또는 막 켜지는 중): 그쪽 창을 하나 더 연다
        for _ in range(40):
            existing = _running_instance()
            if existing:
                if not show_hidden(existing):
                    open_window(existing)
                return 0
            time.sleep(0.25)
        tell("서무비서가 이미 켜져 있는데 응답하지 않습니다.\n잠시 뒤 다시 실행해 주세요. 계속 그러면 PC 를 다시 시작해 주세요.")
        return 0
    try:
        store, notice = open_store(folder)
    except (sqlite3.Error, OSError) as e:
        tell("자료 파일을 열지 못해 켜지 않았습니다. 자료는 그대로 있습니다.\n디스크에 빈 자리가 있는지, 백업·동기화 프로그램이 파일을 쓰는 중인지 확인하고 다시 실행해 주세요.\n\n"
             f"{folder / 'worknote.db'}\n({e})")
        return 1
    if updates.cleanup_old() and not notice:                # 지난 업데이트에서 남은 옛 exe
        notice = f"서무비서 {__version__} 으로 업데이트했습니다."

    def auto_backup() -> None:
        try:
            store.auto_backup()
        except (OSError, sqlite3.Error):
            pass                                # 백업을 못 남겨도 프로그램은 쓴다

    auto_backup()
    server, api = make_server(store)
    api.notice = notice
    threading.Thread(target=api.mirror, daemon=True).start()
    threading.Thread(target=api.reminder.refresh, args=(store.get_setting("remind"),), daemon=True).start()
    threading.Thread(target=autostart.refresh, daemon=True).start()
    port = server.server_address[1]
    mark = folder / "running.json"
    mark.write_text(json.dumps({"port": port, "token": api.token, "pid": os.getpid()}), encoding="utf-8")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    window = open_window(f"http://127.0.0.1:{port}/?t={api.token}")
    try:
        last = backed_up = time.monotonic()
        while True:
            time.sleep(0.5)
            now = time.monotonic()
            if now - last > 30:                 # PC 가 잠들었다 깨어났다 — 그동안의 침묵은 세지 않는다
                api.woke(now)
            last = now
            if api.restart_to is not None:     # 업데이트를 마쳤다: 자료를 닫고 새 exe 를 켠다
                break
            if should_exit(now, api.last_seen, api.bye_at, None if window is None else window.poll() is None):
                break
            if now - backed_up > BACKUP_EVERY:
                backed_up = now
                with api.lock:
                    auto_backup()
                threading.Thread(target=api.mirror, daemon=True).start()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        api.jobs.close()
        api.dupes.stop()
        api.receipts.close()
        api.dock.close()
        with api.lock:
            store.purge_empty()
            store.close()
        try:
            mark.unlink()
        except OSError:
            pass
        lock.close()
    if api.restart_to is not None:
        if window is not None and window.poll() is None:
            window.terminate()                  # 옛 창을 닫는다 (새 exe 가 새 창을 연다)
        try:
            updates.launch(api.restart_to)
        except OSError:
            pass
    return 0
