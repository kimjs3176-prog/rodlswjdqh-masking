# SPDX-License-Identifier: AGPL-3.0-or-later
"""켜져 있는 한글에 연결해 한글이 제공하는 기능(자동화)을 실행한다: 표 계산·셀 정리·문단 다듬기, 문서 전체 바꾸기, 표 만들기.

한글은 켜질 때 윈도우의 '실행 중인 개체' 목록에 !HwpObject.… 로 자기를 올린다. 그것을 찾아 쓴다. 따로 까는 것 없이 ctypes 로 한다.
파일을 열거나 저장하는 기능은 쓰지 않는다. 한 일은 한글에서 Ctrl+Z 로 되돌릴 수 있다.
"""

from __future__ import annotations

import ctypes
import re
import sys
from contextlib import contextmanager

from . import hangul
from .hangul import HangulError

# 화면에서 부를 수 있는 기능. 여기 없는 것은 실행하지 않는다. 이름은 한글 자동화 문서의 액션 이름
ACTIONS = {
    "sum": ["TableFormulaSumAuto"], "sum_across": ["TableFormulaSumHor"], "sum_down": ["TableFormulaSumVer"], "average": ["TableFormulaAvgAuto"],
    "comma": ["TableInsertComma"], "uncomma": ["TableDeleteComma"], "numbers": ["TableInsertComma", "ParagraphShapeAlignRight"],
    "even": ["TableDistributeCellWidth", "TableDistributeCellHeight"], "even_width": ["TableDistributeCellWidth"], "even_height": ["TableDistributeCellHeight"],
    "head": ["TableCellAlignCenterCenter", "CharShapeBold"], "center": ["TableCellAlignCenterCenter"], "merge": ["TableMergeCell"], "fill": ["TableAutoFill"],
    "row": ["TableAppendRow"], "split_table": ["TableSplitTable"], "join_table": ["TableMergeTable"],
    "hang": ["ParagraphShapeIndentAtCaret"], "one_line": ["ParagraphShapeSingleRow"], "with_next": ["ParagraphShapeWithNext"],
    "tight": ["CharShapeSpacingDecrease"], "loose": ["CharShapeSpacingIncrease"], "narrow": ["CharShapeWidthDecrease"], "wide": ["CharShapeWidthIncrease"],
    "line_less": ["ParagraphShapeDecreaseLineSpacing"], "line_more": ["ParagraphShapeIncreaseLineSpacing"],
    "pages": ["InsertCpTpNo"], "section": ["BreakSection"],
}
MAX_CELLS = 600


def run(names: list[str]) -> None:
    """ACTIONS 의 기능을 지금 커서·고른 자리에 차례로 실행한다."""
    if not names or any(name not in ACTIONS for name in names):
        raise HangulError("모르는 기능입니다.")
    with _hangul() as app:
        run_in(app, names)


def run_in(app, names: list[str]) -> None:
    for i, name in enumerate(names, 1):
        try:
            act(app, name)
        except HangulError as e:
            raise HangulError(f"{i}번째 기능에서 멈췄습니다. 앞의 {i - 1}가지는 실행했습니다. {e}" if i > 1 else str(e)) from None


def act(app, name: str) -> None:
    actions = app.get("HAction")
    for one in ACTIONS[name]:
        if actions.call("Run", one) is False:           # 결과를 알려 주지 않는 기능은 된 것으로 본다
            table = one.startswith("Table")
            raise HangulError("지금 자리에서는 할 수 없습니다. " + ("표 안에 커서를 두거나 셀을 끌어 고른 뒤 다시 눌러 주세요." if table else "한글에서 글을 고르거나 커서를 둔 뒤 다시 눌러 주세요."))


def link() -> dict:
    """연결을 확인한다: 어느 문서에, 어느 한글에 실행하게 되는지."""
    with _hangul(front=False) as app:
        version = str(app.get("Version") or "")
        return {"name": app.document, "version": version_name(version)}


def version_name(version: str) -> str:
    """'13, 0, 0, 2151' → '한글 2024 (13.0.0.2151)'"""
    parts = re.findall(r"\d+", version)
    year = {"10": " 2018", "11": " 2020", "12": " 2022", "13": " 2024"}.get(parts[0], "") if parts else ""
    return f"한글{year} ({'.'.join(parts)})" if parts else "한글"


def whole_text() -> dict:
    """열린 문서의 이름과 글 전체."""
    with _hangul(front=False) as app:
        name, text = app.document, app.call("GetTextFile", "UNICODE", "") or ""
    if len(text) > 2_000_000:
        raise HangulError("문서가 너무 길어 한 번에 살필 수 없습니다.")
    return {"name": name, "text": text.replace("\r\n", "\n").replace("\r", "\n")}


def replace(pairs: list, document: str) -> int:
    """문서 전체에서 [찾을 글, 바꿀 글] 을 차례로 바꾼다. 글자 모양은 그대로 둔다. 바꾼 짝의 수를 돌려준다. document: 살핀 문서. 그 사이 다른 문서로 옮겼으면 그만둔다."""
    with _hangul(only=document) as app:
        return replace_in(app, pairs)


def replace_in(app, pairs: list) -> int:
    return sum(_search(app, "AllReplace", old, new) for old, new in pairs)


def find(text: str, document: str) -> None:
    """살핀 문서에서 text 를 찾아 고른 채로 보여 준다. 다시 부르면 다음 것."""
    with _hangul(only=document) as app:
        if not _search(app, "RepeatFind", text):
            raise HangulError("문서에서 찾지 못했습니다. 그 사이 글이 바뀌었으면 다시 살펴 주세요.")


def _search(app, name: str, old: str, new: str | None = None) -> bool:
    p, action = app.get("HParameterSet").get("HFindReplace"), app.get("HAction")
    action.call("GetDefault", name, p.get("HSet"))
    for key, value in (("FindString", old), *((("ReplaceString", new), ("ReplaceMode", 1), ("IgnoreReplaceString", 0)) if new is not None else ()), ("Direction", app.call("FindDir", "AllDoc")),
                       ("IgnoreMessage", 1), ("MatchCase", 1), ("FindType", 1), ("AllWordForms", 0), ("SeveralWords", 0), ("UseWildCards", 0), ("WholeWordOnly", 0), ("AutoSpell", 0),
                       ("IgnoreFindString", 0), ("HanjaFromHangul", 0), ("FindJaso", 0), ("FindRegExp", 0)):
        p.put(key, value)
    return action.call("Execute", name, p.get("HSet")) is not False


def table(rows: list, right: list, head: bool) -> None:
    """커서 자리에 표를 만들고 채운다. right: 오른쪽으로 맞출 칸 번호, head: 첫 줄이 제목."""
    with _hangul() as app:
        table_in(app, rows, right, head)


def table_in(app, rows: list, right: list, head: bool) -> None:
    action, sets = app.get("HAction"), app.get("HParameterSet")
    make = sets.get("HTableCreation")
    action.call("GetDefault", "TableCreate", make.get("HSet"))
    for key, value in (("Rows", len(rows)), ("Cols", len(rows[0])), ("WidthType", 0), ("HeightType", 0)):       # 너비는 단에 맞춘다
        make.put(key, value)
    if action.call("Execute", "TableCreate", make.get("HSet")) is False:
        raise HangulError("커서 자리에 표를 만들지 못했습니다. 본문에 커서를 둔 뒤 다시 눌러 주세요.")
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            if r or c:
                action.call("Run", "TableRightCell")
            title = head and not r
            action.call("Run", "ParagraphShapeAlignCenter" if title else "ParagraphShapeAlignRight" if c in right else "ParagraphShapeAlignLeft")
            if cell:
                put = sets.get("HInsertText")
                action.call("GetDefault", "InsertText", put.get("HSet"))
                put.put("Text", cell)
                action.call("Execute", "InsertText", put.get("HSet"))


# ---------------------------------------------------------------- 연결
@contextmanager
def _hangul(front: bool = True, only: str = ""):
    """쓰던 한글. 바꾸는 일은 창을 앞으로 부른 뒤에 해서, 어디가 바뀌는지 사람이 보게 한다. only: 이 문서일 때만."""
    with hangul._turn():
        desk = hangul._Desk()
        window = desk.ready_window(hangul.PROGRAMS)
        name = hangul.doc_name(desk.title(window))
        if only and name != only:
            raise HangulError(f"살핀 문서는 ‘{only}’인데 지금 앞에 있는 문서는 ‘{name}’입니다. 고치지 않았습니다. 고칠 문서를 한 번 누른 뒤 다시 살펴 주세요.")
        with running("!HwpObject.") as found:
            if not found:
                raise HangulError("켜져 있는 한글에 연결하지 못했습니다. 한글을 관리자 권한으로 켰다면 보통으로 다시 켜 주세요. 이 기능을 쓸 수 없는 한글일 수도 있습니다.")
            app = found[0] if len(found) == 1 else next((one for one in found if _handle(one) == window), None)
            if app is None:                     # 엉뚱한 문서를 바꾸느니 그만둔다
                raise HangulError("한글이 여러 개 켜져 있어 어느 것인지 가려내지 못했습니다. 쓰지 않는 한글을 닫고 다시 눌러 주세요.")
            app.document = name
            if front:
                desk.front(window)
            yield app


def _handle(app):
    try:
        return app.get("XHwpWindows").get("Active_XHwpWindow").get("WindowHandle")
    except (HangulError, AttributeError):
        return None


class _Guid(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]


class _Value(ctypes.Union):
    _fields_ = [("i4", ctypes.c_int32), ("i8", ctypes.c_int64), ("r8", ctypes.c_double), ("b", ctypes.c_int16), ("p", ctypes.c_void_p), ("pair", ctypes.c_void_p * 2)]


class _Variant(ctypes.Structure):
    _anonymous_ = ("v",)
    _fields_ = [("vt", ctypes.c_uint16), ("r1", ctypes.c_uint16), ("r2", ctypes.c_uint16), ("r3", ctypes.c_uint16), ("v", _Value)]


class _Params(ctypes.Structure):
    _fields_ = [("args", ctypes.POINTER(_Variant)), ("named", ctypes.POINTER(ctypes.c_int32)), ("count", ctypes.c_uint32), ("named_count", ctypes.c_uint32)]


_DISPATCH = _Guid(0x00020400, 0, 0, (ctypes.c_ubyte * 8)(0xC0, 0, 0, 0, 0, 0, 0, 0x46))
_NONE = _Guid()
_BUSY = {0x80010001, 0x8001010A}                # 대화 상자가 열려 있어 부탁을 받지 못한다


def _method(pointer, index: int, *types):
    """COM 개체의 index 번째 함수."""
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, *types)(table[index])


def _release(pointer) -> None:
    if pointer:
        _method(pointer, 2)(pointer)


def _libs():
    ole, aut = ctypes.WinDLL("ole32"), ctypes.WinDLL("oleaut32")
    aut.SysAllocStringLen.argtypes, aut.SysAllocStringLen.restype = [ctypes.c_wchar_p, ctypes.c_uint32], ctypes.c_void_p
    aut.SysStringLen.argtypes, aut.SysStringLen.restype = [ctypes.c_void_p], ctypes.c_uint32
    aut.VariantClear.argtypes = [ctypes.POINTER(_Variant)]
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    return ole, aut


class Remote:
    """다른 프로그램의 자동화 개체. get 속성 읽기, put 속성 쓰기, call 함수 부르기."""

    def __init__(self, pointer, keep: list):
        self._p, self._keep = pointer, keep
        keep.append(pointer)                    # running() 이 끝날 때 한꺼번에 놓는다

    def get(self, name):
        return self._invoke(name, 2)

    def put(self, name, value):
        self._invoke(name, 4, value)

    def call(self, name, *args):
        return self._invoke(name, 1 | 2, *args)         # 값을 넘겨 읽는 속성(Item 같은)도 있어, VB 처럼 함수 또는 속성으로 부른다

    def _invoke(self, name, how, *args):
        _, aut = _libs()
        word, found = ctypes.c_wchar_p(name), ctypes.c_int32()
        code = _method(self._p, 5, ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_wchar_p), ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_int32))(
            self._p, ctypes.byref(_NONE), ctypes.byref(word), 1, 0x0400, ctypes.byref(found))
        if code < 0:
            raise self._error(name, code)
        values, out = (_Variant * max(1, len(args)))(), _Variant()
        for v, arg in zip(values, reversed(args), strict=False):       # 거꾸로 넣는 것이 COM 의 약속
            if isinstance(arg, Remote):
                v.vt, v.p = 9, arg._p
            elif isinstance(arg, str):
                v.vt, v.p = 8, aut.SysAllocStringLen(arg, len(arg.encode("utf-16-le")) // 2)
            elif isinstance(arg, bool):
                v.vt, v.b = 11, -1 if arg else 0
            else:
                v.vt, v.i4 = 3, int(arg)
        put = ctypes.c_int32(-3)
        params = _Params(ctypes.cast(values, ctypes.POINTER(_Variant)), ctypes.pointer(put) if how == 4 else None, len(args), 1 if how == 4 else 0)
        try:
            code = _method(self._p, 6, ctypes.c_int32, ctypes.POINTER(_Guid), ctypes.c_uint32, ctypes.c_uint16, ctypes.POINTER(_Params), ctypes.POINTER(_Variant), ctypes.c_void_p, ctypes.c_void_p)(
                self._p, found, ctypes.byref(_NONE), 0x0400, how, ctypes.byref(params), None if how == 4 else ctypes.byref(out), None, None)
        finally:
            for v in values:
                if v.vt == 8:                   # 빌려 준 개체(9)는 놓지 않는다
                    aut.VariantClear(ctypes.byref(v))
        if code < 0:
            raise self._error(name, code)
        if out.vt == 9:
            return Remote(out.p, self._keep) if out.p else None
        try:
            if out.vt == 8:
                return ctypes.wstring_at(out.p, aut.SysStringLen(out.p)) if out.p else ""
            return {2: lambda: out.b, 3: lambda: out.i4, 22: lambda: out.i4, 19: lambda: out.i4 & 0xFFFFFFFF, 20: lambda: out.i8, 21: lambda: out.i8, 5: lambda: out.r8, 11: lambda: bool(out.b)}.get(out.vt, lambda: None)()
        finally:
            aut.VariantClear(ctypes.byref(out))

    @staticmethod
    def _error(name, code):
        code &= 0xFFFFFFFF
        return HangulError("한글이 다른 일을 하고 있습니다. 열린 대화 상자를 닫고 다시 눌러 주세요." if code in _BUSY else f"이 한글에서는 이 기능을 쓸 수 없습니다. ({name}, {code:08X})")


@contextmanager
def running(prefix: str):
    """'실행 중인 개체' 가운데 이름이 prefix 로 시작하는 것들."""
    if sys.platform != "win32":
        raise HangulError("Windows 용 서무비서에서만 됩니다.")
    ole, _ = _libs()
    opened = ole.CoInitializeEx(None, 0) >= 0
    keep, found = [], []

    def out():
        return ctypes.c_void_p()

    try:
        rot, names, context = out(), out(), out()
        if ole.GetRunningObjectTable(0, ctypes.byref(rot)) < 0:
            raise HangulError("켜져 있는 프로그램의 목록을 읽지 못했습니다.")
        keep.append(rot.value)
        if ole.CreateBindCtx(0, ctypes.byref(context)) >= 0:
            keep.append(context.value)
        if _method(rot, 9, ctypes.c_void_p)(rot, ctypes.byref(names)) >= 0:
            keep.append(names.value)
            while True:
                name = out()
                if _method(names, 3, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)(names, 1, ctypes.byref(name), None) != 0:
                    break
                keep.append(name.value)
                text = out()
                if _method(name, 20, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(name, context, None, ctypes.byref(text)) < 0:
                    continue
                label = ctypes.wstring_at(text.value)
                ole.CoTaskMemFree(text)
                thing, dispatch = out(), out()
                if label.startswith(prefix) and _method(rot, 6, ctypes.c_void_p, ctypes.c_void_p)(rot, name, ctypes.byref(thing)) >= 0:
                    keep.append(thing.value)
                    if _method(thing, 0, ctypes.POINTER(_Guid), ctypes.c_void_p)(thing, ctypes.byref(_DISPATCH), ctypes.byref(dispatch)) >= 0:
                        found.append(Remote(dispatch.value, keep))
        yield found
    finally:
        for p in reversed(keep):
            _release(p)
        if opened:
            ole.CoUninitialize()
