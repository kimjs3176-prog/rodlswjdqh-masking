# SPDX-License-Identifier: AGPL-3.0-or-later
"""기한 알림. 윈도우를 켤 때와 정한 시각에 서무비서가 잠깐 켜져, 기한이 된 할 일이 있으면 알림을 띄우고 끝난다.

늘 켜져 있지 않는다. 켤 때는 시작 프로그램(HKCU 의 Run)으로, 정한 시각에는 작업 스케줄러로 부르며 둘 다 관리자 권한이 필요 없다.
자료는 읽기만 하고, 알림은 하루에 한 번만 띄운다.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from .store import data_dir

NAME = "서무비서 기한 알림"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STAY = 1800             # 누르지 않은 알림의 아이콘을 이만큼(초) 남겨 둔다
_ISO = re.compile(r"\d{4}-\d\d-\d\d")


# ---------------------------------------------------------------- 무엇을 알릴지

def _uri(db: Path) -> str:
    """읽기만 하는 주소. 자료 폴더가 회사 서버(\\\\server\\share)에 있어도 열리게 서버 이름은 경로에 넣는다."""
    path = Path(db).as_posix()
    return f"file://{'' if path.startswith('/') else '/'}{urllib.parse.quote(path, safe='/:')}?mode=ro"


def pending(db: Path, today: date) -> dict[str, list[str]]:
    """기한이 지난 일, 오늘까지인 일, 다음 날까지인 일. 금요일과 토요일에는 월요일까지 본다."""
    soon = today + timedelta(days={4: 3, 5: 2}.get(today.weekday(), 1))
    out: dict[str, list[str]] = {"late": [], "today": [], "soon": []}
    link = sqlite3.connect(_uri(db), uri=True, timeout=5)
    try:
        for task, due in link.execute("SELECT task, due FROM actions WHERE done = 0 AND trim(task) <> '' ORDER BY due, id"):
            if _ISO.fullmatch(due or "") and due <= soon.isoformat():
                out["late" if due < today.isoformat() else "today" if due == today.isoformat() else "soon"].append(" ".join(task.split()))
    finally:
        link.close()
    return out


def message(found: dict[str, list[str]], today: date) -> tuple[str, str] | None:
    """알림의 제목과 글. 알릴 것이 없으면 None."""
    names = [("today", "오늘까지"), ("late", "기한 지남"), ("soon", "월요일까지" if today.weekday() in (4, 5) else "내일까지")]
    parts = [(label, found[key]) for key, label in names if found[key]]
    if not parts:
        return None
    title = "할 일: " + ", ".join(f"{label} {len(tasks)}건" for label, tasks in parts)
    lines = []
    for label, tasks in parts:
        first = tasks[0] if len(tasks[0]) <= 40 else tasks[0][:39] + "…"
        lines.append(f"{label}: {first}" + (f" 외 {len(tasks) - 1}건" if len(tasks) > 1 else ""))
    return title, "\n".join(lines)


def _state(folder: Path) -> dict:
    try:
        data = json.loads((folder / "remind.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(folder: Path, **values) -> None:
    (folder / "remind.json").write_text(json.dumps({**_state(folder), **values}, ensure_ascii=False), encoding="utf-8")


def _claim(folder: Path, today: date) -> bool:
    """오늘의 알림을 맡는다. 켤 때와 정한 시각의 것이 한꺼번에 불려도 하나만 맡게 파일을 새로 만드는 쪽이 이긴다."""
    mine = folder / f"reminded-{today.isoformat()}"
    try:
        mine.touch(exist_ok=False)
    except OSError:
        return False
    for old in folder.glob("reminded-*"):
        if old != mine:
            old.unlink(missing_ok=True)
    return True


def run(show=None, today: date | None = None) -> int:
    """`--remind` 로 켰을 때. 알림을 띄웠으면 1, 아니면 0."""
    folder, today = data_dir(), today or date.today()
    if (folder / f"reminded-{today.isoformat()}").exists() or not (folder / "worknote.db").is_file():
        return 0
    try:
        text = message(pending(folder / "worknote.db", today), today)
    except sqlite3.Error:
        return 0
    if text is None or not _claim(folder, today):
        return 0
    end = (show or notify)(*text)
    if end == "fail":                       # 띄우지 못했으면 다음 차례에 다시 해 본다
        (folder / f"reminded-{today.isoformat()}").unlink(missing_ok=True)
        return 0
    if end == "click":
        open_app()
    return 1


def open_app() -> None:
    """서무비서를 켠다. 이미 켜져 있으면 그쪽 창이 하나 더 열린다."""
    exe = _exe()
    if exe is None:
        return
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen([str(exe)], cwd=str(exe.parent), env=env, close_fds=True)


# ---------------------------------------------------------------- 윈도우 알림

def notify(title: str, text: str, stay: float = STAY) -> str:
    """알림을 띄우고 기다린다. 'click' 눌렀다, 'gone' 누르지 않고 지나갔다, 'fail' 띄우지 못했다."""
    if sys.platform != "win32":
        return "fail"
    import ctypes
    from ctypes import wintypes

    user, shell, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32"), ctypes.WinDLL("kernel32")
    result = ctypes.c_ssize_t
    proc_type = ctypes.WINFUNCTYPE(result, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class WindowClass(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("proc", proc_type), ("a", ctypes.c_int), ("b", ctypes.c_int), ("instance", wintypes.HINSTANCE), ("icon", wintypes.HICON),
                    ("cursor", wintypes.HANDLE), ("brush", wintypes.HBRUSH), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]

    class IconData(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("window", wintypes.HWND), ("id", wintypes.UINT), ("flags", wintypes.UINT), ("message", wintypes.UINT), ("icon", wintypes.HICON),
                    ("tip", wintypes.WCHAR * 128), ("state", wintypes.DWORD), ("mask", wintypes.DWORD), ("info", wintypes.WCHAR * 256), ("version", wintypes.UINT),
                    ("title", wintypes.WCHAR * 64), ("info_flags", wintypes.DWORD), ("guid", ctypes.c_byte * 16), ("balloon", wintypes.HICON)]

    user.DefWindowProcW.argtypes, user.DefWindowProcW.restype = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], result
    user.CreateWindowExW.restype = wintypes.HWND
    user.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
    user.DestroyWindow.argtypes = [wintypes.HWND]
    user.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user.LoadIconW.argtypes, user.LoadIconW.restype = [wintypes.HINSTANCE, ctypes.c_void_p], wintypes.HICON
    user.DestroyIcon.argtypes = [wintypes.HICON]
    user.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, *[wintypes.UINT] * 3]
    user.TranslateMessage.argtypes = user.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    kernel.GetModuleHandleW.argtypes, kernel.GetModuleHandleW.restype = [wintypes.LPCWSTR], wintypes.HMODULE
    shell.ExtractIconExW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.HICON), wintypes.UINT]
    shell.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(IconData)]

    called = []

    @proc_type
    def on_message(window, msg, w, low):
        if msg == 0x8001:                       # 우리 아이콘이 보낸 소식
            if low & 0xFFFF in (0x0405, 0x0202):       # 알림을 눌렀다, 아이콘을 눌렀다
                called.append("click")
            return 0
        return user.DefWindowProcW(window, msg, w, low)

    here, name = kernel.GetModuleHandleW(None), f"WorkNoteRemind{os.getpid()}_{threading.get_ident()}"
    if not user.RegisterClassW(ctypes.byref(WindowClass(proc=on_message, instance=here, name=name))):
        return "fail"
    window = user.CreateWindowExW(0, name, NAME, 0, 0, 0, 0, 0, None, None, here, None)
    icon = wintypes.HICON()
    shell.ExtractIconExW(sys.executable, 0, None, ctypes.byref(icon), 1)
    data = IconData(size=ctypes.sizeof(IconData), window=window, id=1, flags=0x1 | 0x2 | 0x4 | 0x10, message=0x8001, icon=icon.value or user.LoadIconW(None, 32516),
                    tip="서무비서: 눌러서 할 일 보기", info=text[:255], title=title[:63], info_flags=0x1)
    try:
        for _ in range(60):                     # 막 로그온했으면 작업 표시줄이 아직 없을 수 있다
            if window and shell.Shell_NotifyIconW(0, ctypes.byref(data)):
                break
            if stay < 60:
                return "fail"
            time.sleep(1)
        else:
            return "fail"
        end, msg = time.monotonic() + stay, wintypes.MSG()
        while time.monotonic() < end and not called:
            while user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user.TranslateMessage(ctypes.byref(msg))
                user.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.1)
        return called[0] if called else "gone"
    finally:
        shell.Shell_NotifyIconW(2, ctypes.byref(data))
        if window:
            user.DestroyWindow(window)
        user.UnregisterClassW(name, here)
        if icon.value:
            user.DestroyIcon(icon)


# ---------------------------------------------------------------- 켤 때와 정한 시각에 부르게 하기

def _exe() -> Path | None:
    from .updates import current_exe

    return current_exe()


def task_xml(exe: str, at: str) -> str:
    """날마다 정한 시각. 그때 꺼져 있었으면 켜진 뒤에 한다."""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>기한이 된 할 일이 있으면 알려 줍니다. 서무비서의 기한 알림에서 끌 수 있습니다.</Description></RegistrationInfo>
  <Triggers><CalendarTrigger><StartBoundary>2026-01-01T{at}:00</StartBoundary><Enabled>true</Enabled><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger></Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable><ExecutionTimeLimit>PT1H</ExecutionTimeLimit></Settings>
  <Actions Context="Author"><Exec><Command>{escape(exe)}</Command><Arguments>--remind</Arguments></Exec></Actions>
</Task>"""


def _schtasks(*args: str) -> bool:
    try:
        return subprocess.run(["schtasks", *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def register(exe: str, at: str, name: str = NAME) -> dict:
    """켤 때와 정한 시각에 부르게 한다. 회사 정책으로 막힌 것은 False."""
    import winreg

    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, f'"{exe}" --remind')
        logon = True
    except OSError:
        logon = False
    handle, path = tempfile.mkstemp(suffix=".xml")
    try:
        with os.fdopen(handle, "w", encoding="utf-16") as f:
            f.write(task_xml(exe, at))
        daily = _schtasks("/Create", "/TN", name, "/XML", path, "/F")
    finally:
        os.unlink(path)
    return {"logon": logon, "daily": daily}


def unregister(name: str = NAME) -> None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
    except OSError:
        pass
    _schtasks("/Delete", "/TN", name, "/F")


class Reminder:
    """화면에서 켜고 끄는 쪽. exe 로 켰을 때만 쓸 수 있다."""

    def ready(self) -> bool:
        return sys.platform == "win32" and _exe() is not None

    def turn(self, at: str) -> dict:
        """at 이 비었으면 끄고, 아니면 그 시각으로 켠다."""
        folder = data_dir()
        if not at:
            unregister()
            _keep(folder, at="", exe="")
            return {"logon": False, "daily": False}
        exe = str(_exe())
        got = register(exe, at)
        if got["logon"] or got["daily"]:
            _keep(folder, at=at, exe=exe)
        return got

    def refresh(self, at: str) -> None:
        """exe 를 옮겼거나 다른 PC 의 백업을 되돌렸으면 다시 맞춘다 (프로그램을 켤 때 부름)."""
        if not self.ready():
            return
        state = _state(data_dir())
        if (state.get("at", ""), state.get("exe", "")) != (at, str(_exe()) if at else ""):
            self.turn(at)

    def test(self, found: tuple[str, str] | None) -> None:
        """알림이 어떻게 나오는지 지금 띄워 본다."""
        threading.Thread(target=notify, args=(*(found or ("기한 알림 시험", "할 일의 기한이 되면 이렇게 알려 드립니다.")), 20), daemon=True).start()


def good_time(text: str) -> bool:
    try:
        return datetime.strptime(text, "%H:%M").strftime("%H:%M") == text
    except ValueError:
        return False
