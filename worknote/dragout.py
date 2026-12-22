# SPDX-License-Identifier: AGPL-3.0-or-later
"""파일을 윈도우의 진짜 끌기로 내보낸다. 브라우저는 파일을 끌어 '옮기게' 할 수 없어서, 화면에서 끌기 시작하면 이 프로그램이 이어받는다."""

from __future__ import annotations

import os
import sys
import threading

_one = threading.Lock()


def drag_files(paths: list[str]) -> str:
    """마우스 단추를 누르고 있는 동안 파일을 끈다. 놓을 때까지 돌아오지 않는다.
    'drop' 놓았다(옮길지 복사할지는 받은 쪽이 정한다), 'cancel' 그만두었다, 'fail' 끌기를 시작하지 못했다."""
    if sys.platform != "win32" or not paths or not _one.acquire(blocking=False):
        return "fail"
    try:
        return _drag([os.path.abspath(p) for p in paths])
    except OSError:
        return "fail"
    finally:
        _one.release()


def _drag(paths: list[str]) -> str:
    import ctypes
    from ctypes import POINTER, byref, c_int, c_void_p, wintypes

    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    ole, shell = ctypes.OleDLL("ole32"), ctypes.OleDLL("shell32")
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, c_void_p]
    user.PeekMessageW.argtypes = [c_void_p, wintypes.HWND, *[wintypes.UINT] * 3]
    shell.SHParseDisplayName.argtypes = [wintypes.LPCWSTR, c_void_p, POINTER(c_void_p), wintypes.ULONG, c_void_p]
    shell.SHCreateShellItemArrayFromIDLists.argtypes = [wintypes.UINT, c_void_p, POINTER(c_void_p)]
    shell.SHDoDragDrop.argtypes = [wintypes.HWND, c_void_p, c_void_p, wintypes.DWORD, POINTER(wintypes.DWORD)]
    shell.ILFree.argtypes, shell.ILFree.restype = [c_void_p], None
    ole.OleInitialize.argtypes = [c_void_p]

    def guid(text: str):
        g = (ctypes.c_byte * 16)()
        ole.CLSIDFromString(ctypes.c_wchar_p(text), byref(g))
        return g

    def method(obj, index: int, *types):
        table = ctypes.cast(ctypes.cast(obj, POINTER(c_void_p))[0], POINTER(c_void_p))
        return ctypes.WINFUNCTYPE(ctypes.HRESULT if types else wintypes.ULONG, c_void_p, *types)(table[index])

    button = 2 if user.GetSystemMetrics(23) else 1                       # 왼손잡이 설정이면 단추가 바뀌어 있다
    held = lambda: bool(user.GetAsyncKeyState(button) & 0x8000)
    if not held():
        return "cancel"                         # 벌써 놓았다
    ole.OleInitialize(None)
    ids, array, data = (c_void_p * len(paths))(), c_void_p(), c_void_p()
    me = kernel.GetCurrentThreadId()
    other = user.GetWindowThreadProcessId(user.GetForegroundWindow(), None)
    joined = False
    try:
        for i, path in enumerate(paths):
            one = c_void_p()
            shell.SHParseDisplayName(path, None, byref(one), 0, None)
            ids[i] = one.value
        shell.SHCreateShellItemArrayFromIDLists(len(paths), ids, byref(array))
        method(array, 3, c_void_p, c_void_p, c_void_p, c_void_p)(array, None, guid("{B8C0BD9F-ED24-455C-83E6-D5390C4FE8C4}"), guid("{0000010E-0000-0000-C000-000000000046}"), byref(data))      # BindToHandler(BHID_DataObject)
        user.PeekMessageW(ctypes.create_string_buffer(64), None, 0, 0, 0)          # 이 스레드에 메시지 줄을 만든다
        joined = bool(other and other != me and user.AttachThreadInput(me, other, True))      # 브라우저가 받던 마우스를 이어받는다
        effect = wintypes.DWORD()
        done = shell.SHDoDragDrop(None, data, None, 3, byref(effect))              # 복사 1 + 옮기기 2
        if done == 0x00040100:                  # DRAGDROP_S_DROP
            return "drop"
        return "fail" if held() and not user.GetAsyncKeyState(0x1B) & 0x8000 else "cancel"
    finally:
        if joined:
            user.AttachThreadInput(me, other, False)
        for obj in (data, array):
            if obj:
                method(obj, 2)(obj)             # Release
        for one in ids:
            if one:
                shell.ILFree(one)
        ole.OleUninitialize()
