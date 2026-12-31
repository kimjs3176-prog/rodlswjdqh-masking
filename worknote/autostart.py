# SPDX-License-Identifier: AGPL-3.0-or-later
"""윈도우를 시작할 때 서무비서를 켜 둔다. 내 계정의 시작 프로그램(HKCU 의 Run)에 적으며 관리자 권한이 필요 없다.

켜졌는지는 따로 적어 두지 않고 윈도우에 적힌 것을 그대로 읽는다. 작업 관리자의 ‘시작 앱’에서 꺼도 화면에 맞게 나온다.
"""

from __future__ import annotations

import os
import sys

from .remind import RUN_KEY, _exe

NAME = "서무비서"
FLAG = "--startup"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"      # 작업 관리자에서 끄면 여기에 적힌다


def ready() -> bool:
    return sys.platform == "win32" and _exe() is not None


def command(exe) -> str:
    return f'"{exe}" {FLAG}'


def _read(path: str, name: str):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _remove(path: str, name: str) -> None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
    except FileNotFoundError:
        pass


def is_on(name: str = NAME) -> bool:
    mark = _read(APPROVED, name)
    stopped = isinstance(mark, bytes) and bool(mark) and mark[0] & 1        # 홀수면 작업 관리자에서 껐다
    return _read(RUN_KEY, name) is not None and not stopped


def turn(on: bool, exe=None, name: str = NAME) -> bool:
    """켜거나 끄고, 정말 그렇게 되었는지 돌려준다. 회사 정책으로 막혔으면 바뀌지 않는다."""
    import winreg

    try:
        if on:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command(exe or _exe()))
            _remove(APPROVED, name)
        else:
            _remove(RUN_KEY, name)
            _remove(APPROVED, name)
    except OSError:
        pass
    return is_on(name)


def refresh(name: str = NAME) -> None:
    """exe 를 옮겨 적어 둔 자리에 없으면 지금 자리로 고친다 (프로그램을 켤 때 부름). 작업 관리자에서 끈 것은 그대로 둔다."""
    if not ready():
        return
    saved = _read(RUN_KEY, name)
    if not isinstance(saved, str) or os.path.isfile(saved.split('"')[1] if saved.count('"') >= 2 else saved):
        return
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command(_exe()))
    except OSError:
        pass
