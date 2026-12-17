# SPDX-License-Identifier: AGPL-3.0-or-later
"""창(GUI) 프로그램. 파이썬 기본 tkinter 위에 둥근 카드형 화면을 직접 그린다."""

from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from . import __version__
from .masker import MaskOptions, MaskResult, default_output_path, is_supported, scan_file
from .patterns import CUSTOM_KIND, DEFAULT_OFF, KINDS, MANUAL_KIND, find_pii, kind_label, mask_text
from concurrent.futures.process import BrokenProcessPool

from . import workers
from .settings import append_ledger, export_ledger, load_settings, read_ledger, save_settings

# ---------------------------------------------------------------- 디자인 값

# 디자인 방향: 서류철. 왼쪽은 짙은 바인더 등, 오른쪽은 색인 탭이 달린 종이 한 장.
# 찾은 개인정보는 형광 노랑, 가린 결과는 검은 줄, 다 가린 문서에는 붉은 도장.
BG = "#DDE4E2"          # 책상 (종이 뒤 바탕)
SHEET = "#FFFFFF"       # 종이
SIDEBAR = "#1F3A3D"     # 바인더 등 (왼쪽 파일 목록)
SIDE_TEXT = "#E8EFEE"
SIDE_MUTED = "#A9BDBA"  # 바인더 위 보조 글자 (대비 6:1)
SIDE_SELECTED = "#2E5357"
SIDE_HOVER = "#284649"
WHITE = "#FFFFFF"
FIELD = "#F1F4F3"       # 입력 칸
SELECTED = "#E3E9E7"
HOVER = SIDE_HOVER
LINE = "#D3DCDA"
TEXT = "#1E2A2B"
SUB = "#435252"
MUTED = "#5E6D6C"       # 흰 종이에서 대비 4.5:1 이상
FAINT = "#ADB8B6"       # 비활성 테두리 등 글자가 아닌 곳에만
FOCUS = "#1D4ED8"       # 키보드 포커스 테두리
INK = TEXT              # 검은 줄
PRIMARY = "#1F6F68"     # 청록 잉크: 주된 동작
PRIMARY_HOVER = "#185A54"
PRIMARY_SOFT = "#E3EEEC"
PRIMARY_TEXT = "#1F6F68"  # 글자 링크
SELECT_FILL = "#F1F6F5"
DARK = TEXT
TAB_OFF = "#C9D3D1"     # 뒤에 있는 색인 탭
TAB_HOVER = "#D3DCDA"
MARK = "#FFE066"        # 형광펜: 찾은 개인정보
MARK_SOFT = "#FFF3BF"
MARK_TEXT = "#5C4400"
MARK_EDGE = "#D9A400"
SEAL = "#C7372F"        # 인주: 다 가린 문서의 도장
GREEN = "#0B7A4E"
RED = "#D92D20"
ORANGE = "#B45309"
# 바인더(어두운 바탕) 위에서 쓰는 상태 색
SIDE_STATE = {"#5C4400": MARK, "#0B7A4E": "#8FE3BD", "#D92D20": "#FF9C94", "#B45309": "#FFC27A"}

FILE_TYPES = {
    ".pdf": ("PDF", RED, "PDF 문서"),
    ".xlsx": ("XLS", GREEN, "엑셀 통합 문서"),
    ".xlsm": ("XLS", GREEN, "엑셀 매크로 통합 문서"),
    ".hwpx": ("HWP", "#1971C2", "한글 문서"),
    ".docx": ("DOC", "#2B5BB5", "워드 문서"),
    ".docm": ("DOC", "#2B5BB5", "워드 매크로 문서"),
    ".pptx": ("PPT", "#E8590C", "파워포인트 프레젠테이션"),
    ".pptm": ("PPT", "#E8590C", "파워포인트 매크로 프레젠테이션"),
}
CHIP_LABELS = {
    "rrn": "주민·외국인등록번호", "mobile": "휴대전화", "phone": "일반전화", "email": "이메일",
    "card": "신용카드", "driver": "운전면허", "passport": "여권", "account": "계좌",
    "name": "이름", "address": "주소", "birth": "생년월일", "car": "차량번호", "ip": "IP 주소",
    "biz": "사업자번호", "corp": "법인번호",
}
ICON_LABELS = {
    "rrn": "주", "mobile": "휴", "phone": "전", "email": "@", "card": "카",
    "driver": "면", "passport": "여", "account": "계", "name": "이", "address": "소", CUSTOM_KIND: "지",
    MANUAL_KIND: "직", "birth": "생", "car": "차", "ip": "IP", "biz": "사", "corp": "법",
}
SAMPLES = {
    "rrn": "900101-1234567", "mobile": "010-1234-5678", "phone": "02-123-4567",
    "email": "hong@example.com", "card": "1234-5678-9012-3456", "driver": "11-23-123456-78",
    "passport": "M12345678", "account": "110-123-456789",
    "name": "성명: 홍길동", "address": "서울특별시 종로구 세종대로 209",
    "birth": "생년월일: 1990.01.01", "car": "12가3456", "ip": "192.168.10.25",
    "biz": "220-81-62517", "corp": "법인등록번호 110111-1234567",
}
STAT_GROUPS = [
    ("주민등록번호", ["rrn"]),
    ("전화번호", ["mobile", "phone"]),
    ("이름·주소", ["name", "address", "birth", CUSTOM_KIND]),
    ("이메일·계좌 등", ["email", "account", "card", "driver", "passport", "car", "ip", "biz", "corp"]),
]
SIDEBAR_W = 220         # 왼쪽 파일 목록 폭
FONT_FAMILIES = ("Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", "Noto Sans CJK KR", "NanumGothic", "Noto Sans KR")

_SCALE = 1.0
F: dict[str, tkfont.Font] = {}


def px(n: float) -> int:
    """화면 배율(DPI)에 맞춘 픽셀 값."""
    return int(round(n * _SCALE))


def _setup_fonts(root: tk.Misc) -> None:
    available = set(tkfont.families(root))
    family = next((f for f in FONT_FAMILIES if f in available), tkfont.nametofont("TkDefaultFont").actual("family"))
    spec = {
        "app": (14, "bold"), "h1": (19, "bold"), "h2": (12, "bold"), "big": (18, "bold"),
        "body": (10, "normal"), "bold": (10, "bold"), "small": (9, "normal"), "small_bold": (9, "bold"),
        "button": (10, "bold"), "button_big": (11, "bold"), "badge": (11, "bold"), "badge_big": (15, "bold"),
    }
    for name, (size, weight) in spec.items():
        F[name] = tkfont.Font(root=root, family=family, size=size, weight=weight)
    for name in ("TkDefaultFont", "TkTextFont"):
        tkfont.nametofont(name).configure(family=family, size=10)


# ---------------------------------------------------------------- 그리기 도구

def round_rect(c: tk.Canvas, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, splinesteps=16, **kw)


def recolor(widget: tk.Misc, old: str, new: str) -> None:
    try:
        if str(widget.cget("bg")).lower() == old.lower():
            widget.configure(bg=new)
    except tk.TclError:
        pass
    for child in widget.winfo_children():
        recolor(child, old, new)


def bind_tree(widget: tk.Misc, event: str, fn) -> None:
    widget.bind(event, fn, add="+")
    for child in widget.winfo_children():
        bind_tree(child, event, fn)


def ellipsize(text: str, font: tkfont.Font, width: int) -> str:
    if font.measure(text) <= width:
        return text
    while text and font.measure(text + "…") > width:
        text = text[:-1]
    return text + "…"


def label(parent, text="", font="body", fg=TEXT, wrap=False, **kw) -> tk.Label:
    lab = tk.Label(parent, text=text, font=F[font], fg=fg, bg=parent["bg"], anchor="w", justify="left", **kw)
    if wrap:
        lab.bind("<Configure>", lambda e: lab.configure(wraplength=max(e.width - 2, 50)), add="+")
    return lab


class Card(tk.Frame):
    """둥근 모서리 카드. 내용은 .body 에 넣는다.

    바탕 캔버스에 둥근 사각형을 그리고 그 위에 내용 틀을 올린다. 크기는 내용에 맞춰 정해진다.
    """

    def __init__(self, parent, *, fill=WHITE, radius=8, pad=(20, 18), outline=LINE, width=0, fill_height=False, dash=None):
        super().__init__(parent, bg=parent["bg"])
        radius = min(radius, 8)   # 종이 위 칸은 살짝만 둥글게
        self.fill, self.radius, self.outline, self.line_width, self.dash = fill, px(radius), outline, width, dash
        self.canvas = tk.Canvas(self, bg=parent["bg"], highlightthickness=0, bd=0, width=1, height=1)
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.tk.call("lower", self.canvas._w)
        self.body = tk.Frame(self, bg=fill)
        self.body.pack(fill="both", expand=True, padx=px(pad[0]), pady=px(pad[1]))
        self.canvas.bind("<Configure>", self._draw, add="+")

    def _draw(self, _=None) -> None:
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        c.delete("shape")
        inset = self.line_width / 2 if self.line_width else 0
        extra = {"dash": self.dash} if self.dash else {}
        round_rect(c, inset, inset, w - inset - 1, h - inset - 1, self.radius, fill=self.fill,
                   outline=self.outline or self.fill, width=self.line_width or 1, tags="shape", **extra)

    def restyle(self, fill=None, outline=None, width=None) -> None:
        if fill and fill != self.fill:
            recolor(self.body, self.fill, fill)
            self.fill = fill
        if outline is not None:
            self.outline = outline
        if width is not None:
            self.line_width = width
        self._draw()


BUTTON_STYLES = {
    #          배경          글자          마우스 올림
    "primary": (PRIMARY, WHITE, PRIMARY_HOVER),
    "soft": (PRIMARY_SOFT, PRIMARY, "#D3E5E2"),
    "side": ("#2E5357", SIDE_TEXT, "#386267"),     # 바인더 위 버튼
    "white": (WHITE, TEXT, "#F4F5F7"),
    "gray": (FIELD, SUB, "#E2E5E9"),
    "dark": (DARK, WHITE, PRIMARY_HOVER),
    "ghost": (None, SUB, "#E2E5E9"),
    "chip_on": (WHITE, TEXT, "#F4F5F7"),           # 고른 항목: 먹색 테두리 (노랑은 '찾은 것'에만 쓴다)
    "chip_off": (WHITE, SUB, "#F4F5F7"),
    "tab_on": (None, TEXT, None),                  # 밑줄 탭
    "tab_off": (None, MUTED, None),
}


class Button(tk.Canvas):
    """둥근 버튼."""

    def __init__(self, parent, text, command=None, style="primary", height=36, width=None,
                 radius=None, font="button", outline=""):
        self.text, self.command, self.style, self.font = text, command, style, F[font]
        self.h = px(height)
        self.fixed_width = px(width) if width else None
        self.radius = min(px(radius) if radius is not None else self.h // 2, px(6))
        self.outline = outline
        self.enabled, self.hover = True, False
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=self.h,
                         width=self._natural_width(), cursor="hand2", takefocus=1)
        self.focused = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", self._click)
        # 키보드: Tab 으로 옮겨 와 Enter·Space 로 누른다
        self.bind("<FocusIn>", lambda e: self._set_focus(True))
        self.bind("<FocusOut>", lambda e: self._set_focus(False))
        self.bind("<Return>", lambda e: self._activate())
        self.bind("<space>", lambda e: self._activate())

    def _set_focus(self, value: bool) -> None:
        self.focused = value
        self._draw()

    def _activate(self) -> None:
        if self.enabled and self.command:
            self.command()

    def _natural_width(self) -> int:
        return self.fixed_width or self.font.measure(self.text) + px(32)

    def _set_hover(self, value: bool) -> None:
        self.hover = value
        self._draw()

    def _click(self, e) -> None:
        if self.enabled and self.command and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self.command()

    def _draw(self) -> None:
        self.delete("all")
        if self.style.startswith("tab"):
            # 서류철 색인 탭: 위쪽만 둥글고, 앞에 있는 탭은 종이와 이어진다
            w, h = max(self.winfo_width(), int(self["width"])), self.winfo_height()
            on = self.style == "tab_on"
            fill = SHEET if on else (TAB_HOVER if self.hover else TAB_OFF)
            r = px(7)
            round_rect(self, 0, px(0 if on else 4), w - 1, h + r, r, fill=fill, outline=fill)
            self.create_text(w / 2, h / 2 + px(1 if on else 3), text=self.text, fill=TEXT if on else SUB, font=self.font)
            if self.focused:
                self.create_rectangle(2, 2, w - 3, h - 2, outline=FOCUS, width=max(2, px(2)))
            return
        bg, fg, hover = BUTTON_STYLES[self.style]
        bg = bg or self["bg"]
        if not self.enabled:
            bg, fg = ("#B9BEC6", WHITE) if self.style == "primary" else (bg, FAINT)
        elif self.hover:
            bg = hover
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1:
            w = int(self["width"])
        round_rect(self, 0, 0, w - 1, h - 1, self.radius, fill=bg, outline=self.outline or bg)
        if self.focused:
            ring = max(2, px(2))
            round_rect(self, ring / 2, ring / 2, w - 1 - ring / 2, h - 1 - ring / 2, self.radius, fill="",
                       outline=FOCUS, width=ring)
        self.create_text(w / 2, h / 2, text=self.text, fill=fg, font=self.font)

    def config_button(self, text=None, style=None, enabled=None, command=None, outline=None) -> None:
        if text is not None:
            self.text = text
            if not self.fixed_width and self.winfo_manager() != "grid":
                self.configure(width=self._natural_width())
                if isinstance(self.master, Flow):
                    self.master._layout(self.master.winfo_width())  # 칩 글자가 바뀌면 줄을 다시 맞춘다
        if style is not None:
            self.style = style
        if outline is not None:
            self.outline = outline
        if enabled is not None:
            self.enabled = enabled
            self.configure(cursor="hand2" if enabled else "arrow")
        if command is not None:
            self.command = command
        self._draw()


class Check(tk.Frame):
    """체크 상자 + 글."""

    def __init__(self, parent, text, var: tk.BooleanVar, sub: str = ""):
        super().__init__(parent, bg=parent["bg"], cursor="hand2", takefocus=1)
        self.var = var
        self.focused = False
        size = px(20)
        self.box = tk.Canvas(self, width=size, height=size, bg=parent["bg"], highlightthickness=0, bd=0)
        self.box.pack(side="left", anchor="n", pady=px(1))
        texts = tk.Frame(self, bg=parent["bg"])
        texts.pack(side="left", fill="x", expand=True, padx=(px(10), 0))
        label(texts, text, "bold").pack(fill="x")
        if sub:
            label(texts, sub, "small", MUTED, wrap=True).pack(fill="x")
        self.enabled = True
        bind_tree(self, "<Button-1>", lambda e: self._toggle())
        self.bind("<space>", lambda e: self._toggle())
        self.bind("<Return>", lambda e: self._toggle())
        self.bind("<FocusIn>", lambda e: self._focus(True))
        self.bind("<FocusOut>", lambda e: self._focus(False))
        trace = var.trace_add("write", lambda *_: self._draw())
        # 창(예: 정보 창)이 닫혀 체크 상자가 사라지면 설정 값 감시도 끊는다
        self.bind("<Destroy>", lambda e: e.widget is self and var.trace_remove("write", trace), add="+")
        self._draw()

    def _toggle(self) -> None:
        if self.enabled:
            self.var.set(not self.var.get())

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow")
        self._draw()

    def _focus(self, value: bool) -> None:
        self.focused = value
        self._draw()

    def _draw(self) -> None:
        c, s = self.box, px(20)
        c.delete("all")
        c.configure(highlightthickness=max(2, px(2)) if self.focused else 0, highlightbackground=FOCUS,
                    highlightcolor=FOCUS)
        if self.var.get():
            color = PRIMARY if getattr(self, "enabled", True) else FAINT
            round_rect(c, 0, 0, s - 1, s - 1, px(6), fill=color, outline=color)
            c.create_line(s * 0.27, s * 0.52, s * 0.44, s * 0.68, s * 0.74, s * 0.34, fill=WHITE, width=max(2, px(2)),
                          capstyle="round", joinstyle="round")
        else:
            round_rect(c, 1, 1, s - 2, s - 2, px(6), fill=WHITE, outline="#C5CCD3", width=max(1, px(1.5)))


def badge(parent, text, color, size=44, radius=12, font="badge") -> tk.Canvas:
    s = px(size)
    c = tk.Canvas(parent, width=s, height=s, bg=parent["bg"], highlightthickness=0, bd=0)
    round_rect(c, 0, 0, s - 1, s - 1, px(radius), fill=color, outline=color)
    c.create_text(s / 2, s / 2, text=text, fill=MARK_TEXT if color == MARK_SOFT else
                  (WHITE if color not in (FIELD, SELECTED) else TEXT), font=F[font])
    return c


class Flow(tk.Frame):
    """폭에 맞춰 줄을 바꿔 가며 자식을 늘어놓는 틀 (칩 목록용)."""

    def __init__(self, parent, gap: int = 6):
        super().__init__(parent, bg=parent["bg"], height=1)
        self.gap, self.items = gap, []
        self.bind("<Configure>", lambda e: self._layout(e.width))

    def add(self, widget: tk.Widget) -> None:
        self.items.append(widget)
        self._layout(self.winfo_width())

    def _layout(self, width: int) -> None:
        if width <= 1:
            width = px(400)
        x = y = row_h = 0
        for w in self.items:
            w.update_idletasks()
            ww, wh = w.winfo_reqwidth(), w.winfo_reqheight()
            if x and x + ww > width:
                x, y = 0, y + row_h + self.gap
                row_h = 0
            w.place(x=x, y=y)
            x += ww + self.gap
            row_h = max(row_h, wh)
        height = y + row_h + self.gap
        if int(self["height"]) != height:
            self.configure(height=height)


def app_mark(parent, size=64) -> tk.Canvas:
    """프로그램 표시: 문서 줄 가운데 하나는 형광펜, 하나는 검은 줄로 가려진 모습."""
    s = px(size)
    c = tk.Canvas(parent, width=s, height=s, bg=parent["bg"], highlightthickness=0, bd=0)
    round_rect(c, 0, 0, s - 1, s - 1, px(16), fill=WHITE, outline=LINE, width=max(1, px(1)))
    x0, x1, h = s * 0.22, s * 0.78, max(3, s * 0.09)
    for i, (kind, end) in enumerate((("line", 0.78), ("mark", 0.66), ("bar", 0.72), ("line", 0.5))):
        y = s * (0.24 + i * 0.16)
        color = {"line": "#C9CED6", "mark": MARK, "bar": INK}[kind]
        c.create_rectangle(x0, y, s * end, y + h, fill=color, outline=color)
    return c


def seal(parent, text: str, size=64) -> tk.Canvas:
    """다 가린 문서에 찍는 붉은 도장."""
    s = px(size)
    c = tk.Canvas(parent, width=s, height=s, bg=parent["bg"], highlightthickness=0, bd=0)
    w = max(2, px(2.5))
    c.create_oval(w, w, s - w, s - w, outline=SEAL, width=w)
    c.create_oval(w * 3, w * 3, s - w * 3, s - w * 3, outline=SEAL, width=max(1, px(1)))
    c.create_text(s / 2, s / 2, text=text, fill=SEAL, font=F["small_bold"], angle=12, justify="center")
    return c


def redacted(parent, preview: str, font="body") -> tk.Frame:
    """'90************' 같은 미리보기를 '90' + 검은 줄로 보여 준다."""
    row = tk.Frame(parent, bg=parent["bg"])
    shown = preview.rstrip("*")
    hidden = len(preview) - len(shown)
    if shown:
        label(row, shown, font, SUB).pack(side="left")
    if hidden:
        f = F[font]
        w = min(f.measure("0") * hidden, px(160))
        h = f.metrics("linespace")
        bar = tk.Canvas(row, width=w, height=h, bg=parent["bg"], highlightthickness=0, bd=0)
        bar.create_rectangle(0, h * 0.18, w, h * 0.86, fill=INK, outline=INK)
        bar.pack(side="left", padx=(px(1), 0))
    return row


def meta_line(parent, parts: list[str], marked: str | None = None) -> tk.Frame:
    """'PDF 문서   1쪽   개인정보 5건' 처럼 간격으로만 나눈 설명 줄. marked 는 형광펜 표시."""
    row = tk.Frame(parent, bg=parent["bg"])
    for i, part in enumerate(parts):
        lab = label(row, part, "body", SUB)
        lab.pack(side="left", padx=(0 if i == 0 else px(14), 0))
    if marked:
        lab = tk.Label(row, text=f" {marked} ", font=F["bold"], fg=MARK_TEXT, bg=MARK)
        lab.pack(side="left", padx=(px(14), 0))
    return row


def wheel_to_scroll(event) -> None:
    """마우스 휠을 포인터 아래의 스크롤 영역으로 보낸다 (안쪽 줄·카드 위에서도 동작)."""
    w = event.widget.winfo_containing(event.x_root, event.y_root)
    while w is not None:
        if isinstance(w, tk.Text):
            return                     # 글 상자는 스스로 스크롤한다
        if isinstance(w, Scroll):
            if event.num == 4 or getattr(event, "delta", 0) > 0:
                w._scroll(-1)
            else:
                w._scroll(1)
            return
        w = w.master


class Scroll(tk.Frame):
    """세로로 스크롤되는 영역. 내용은 .inner 에 넣는다. 휠은 App 의 wheel_to_scroll 이 보낸다."""

    def __init__(self, parent, bg, bar_style="Thin.Vertical.TScrollbar"):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style=bar_style)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))

    def _on_scroll(self, first, last) -> None:
        self.bar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self.bar.grid_remove()
        else:
            self.bar.grid(row=0, column=1, sticky="ns", padx=(px(4), 0))

    def _scroll(self, step: int) -> None:
        first, last = self.canvas.yview()
        if not (first <= 0 and last >= 1):
            self.canvas.yview_scroll(step * 3, "units")

    def clear(self, keep_position: bool = False) -> None:
        for child in self.inner.winfo_children():
            child.destroy()
        if not keep_position:
            self.canvas.yview_moveto(0)

    def show(self, widget: tk.Widget) -> None:
        """widget 이 보이도록 필요한 만큼만 스크롤한다."""
        self.update_idletasks()
        total = max(self.inner.winfo_height(), 1)
        view = self.canvas.winfo_height()
        y0 = widget.winfo_rooty() - self.inner.winfo_rooty()
        y1 = y0 + widget.winfo_height()
        top = self.canvas.canvasy(0)
        if y0 < top:
            self.canvas.yview_moveto(y0 / total)
        elif y1 > top + view:
            self.canvas.yview_moveto((y1 - view) / total)


def _same_rect(a, b, tol: float = 0.6) -> bool:
    """두 사각형이 거의 같은 자리인지 (다시 검사해도 미세하게 달라질 수 있어서)."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    iy = max(0.0, min(ay1, by1) - max(ay0, by0))
    area = max((ax1 - ax0) * (ay1 - ay0), 1e-6)
    return ix * iy / area >= tol


def file_type(path: Path) -> tuple[str, str, str]:
    return FILE_TYPES.get(path.suffix.lower(), ("?", MUTED, "파일"))


# ---------------------------------------------------------------- 프로그램

class App(tk.Frame):
    def __init__(self, master: tk.Tk):
        global _SCALE
        _SCALE = max(1.0, min(3.0, master.winfo_fpixels("1i") / 96))
        _setup_fonts(master)
        super().__init__(master, bg=BG)
        self.master = master
        self.files: list[Path] = []
        self.info: dict[Path, dict] = {}
        self.selected: Path | None = None
        self.msgs: queue.Queue = queue.Queue()
        self.scan_jobs: queue.Queue = queue.Queue()
        self.scan_gen = 0
        self.busy = False
        self.last_out_dir: Path | None = None
        self.last_outputs: list[Path] = []
        self._rescan_after = None
        self._toast_after = None
        self.tab = "result"
        self._cancel = threading.Event()          # 창을 닫을 때 남은 마스킹을 멈춘다
        self._closing = False
        self._outputs: dict[Path, Path] = {}       # 이번 마스킹에서 정한 결과 파일
        self._outputs_before: dict[Path, int | None] = {}   # 시작 전 결과 파일의 수정 시각 (없으면 None)
        self._page_cache: dict[tuple, tuple] = {}  # 쪽 미리보기 그림 (파일, 쪽, 수정 시각) → (그림, 배율, 회전)
        self._result_for: Path | None = None       # 결과 칸에 지금 그려 둔 파일
        self._preview_dragging = False             # 미리보기에서 영역을 끄는 중
        self._result_pending = False               # 끄는 동안 미뤄 둔 다시 그리기

        master.title(f"개인정보 마스킹 v{__version__}")
        master.configure(bg=BG)
        self._fit_to_screen()
        self._style()
        self.pack(fill="both", expand=True)

        self.kind_vars = {k: tk.BooleanVar(value=k not in DEFAULT_OFF) for k in KINDS}
        self.keywords = tk.StringVar()
        self.partial = tk.BooleanVar(value=False)
        self.clear_meta = tk.BooleanVar(value=True)
        self.ocr = tk.BooleanVar(value=True)
        self.out_dir = tk.StringVar()
        self.exceptions = tk.StringVar()
        self.check_updates = tk.BooleanVar(value=False)   # 켤 때 새 버전 확인 (기본: 꺼짐, 인터넷 사용)
        self._load_settings()

        self.dnd = self._enable_drop()
        self._build()
        for var in [*self.kind_vars.values(), self.keywords, self.ocr]:
            var.trace_add("write", lambda *_: self._schedule_rescan())
        for var in [*self.kind_vars.values(), self.keywords, self.partial]:
            var.trace_add("write", lambda *_: self._render_preview())
        self.partial.trace_add("write", lambda *_: self._render_mode())
        self.exceptions.trace_add("write", lambda *_: self._schedule_rescan())
        self._save_after = None
        for var in [*self.kind_vars.values(), self.keywords, self.partial, self.clear_meta, self.ocr,
                    self.out_dir, self.exceptions]:
            var.trace_add("write", lambda *_: self._schedule_save())
        master.protocol("WM_DELETE_WINDOW", self._on_close)

        threading.Thread(target=self._scan_worker, daemon=True).start()
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            master.bind_all(seq, wheel_to_scroll, add="+")
        master.bind("<Up>", lambda e: self._select_step(-1))
        master.bind("<Down>", lambda e: self._select_step(1))
        master.bind("<Delete>", lambda e: self.remove_file(self.selected) if self.selected and not isinstance(e.widget, tk.Entry) else None)
        self.after(100, self._drain)
        self.refresh()
        self.check_updates.trace_add("write", lambda *_: self._schedule_save())
        if self.check_updates.get():
            self.after(1500, lambda: self.check_for_update(quiet=True))
        # 지난 업데이트에서 남은 이전 exe 정리
        # (방금 업데이트로 켜진 경우 이전 프로세스가 아직 닫히는 중일 수 있어 한 번 더 시도)
        for delay in (3000, 30000):
            self.after(delay, lambda: not self._updating and
                       threading.Thread(target=self._cleanup_old_exe, daemon=True).start())

    def _fit_to_screen(self) -> None:
        """처음 창 크기. 작은 화면(예: 1366×768)에서는 화면에 맞게 줄여 '마스킹하기' 단추가 보이게 한다."""
        master = self.master
        sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
        w, h, min_w, min_h, too_small = workers.fit_window(px(1180), px(780), px(980), px(660), sw, sh)
        master.minsize(min_w, min_h)
        if not too_small:
            master.geometry(f"{w}x{h}")
            return
        master.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+0")
        try:
            if sys.platform == "win32":
                master.state("zoomed")         # 작업 표시줄을 뺀 화면 전체
            else:
                master.attributes("-zoomed", True)
        except tk.TclError:
            pass

    def _style(self) -> None:
        style = ttk.Style(self.master)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.layout("Thin.Vertical.TScrollbar", [
            ("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
                ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure("Thin.Vertical.TScrollbar", troughcolor=BG, background="#CDD2D8", bordercolor=BG,
                        lightcolor="#CDD2D8", darkcolor="#CDD2D8", arrowsize=px(7), gripcount=0, relief="flat")
        style.map("Thin.Vertical.TScrollbar", background=[("active", "#B0B8C1")])
        style.layout("Side.Vertical.TScrollbar", style.layout("Thin.Vertical.TScrollbar"))
        style.configure("Side.Vertical.TScrollbar", troughcolor=SIDEBAR, background="#4C6B6E", bordercolor=SIDEBAR,
                        lightcolor="#4C6B6E", darkcolor="#4C6B6E", arrowsize=px(7), gripcount=0, relief="flat")
        style.map("Side.Vertical.TScrollbar", background=[("active", "#6A8A8D")])

    # ---------------------------------------------------------------- 화면 구성

    def _build(self) -> None:
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        # 왼쪽: 파일 목록
        side = tk.Frame(self, bg=SIDEBAR, width=px(SIDEBAR_W))
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        side.pack_propagate(False)
        top = tk.Frame(side, bg=SIDEBAR)
        top.pack(fill="x", padx=px(18), pady=(px(26), px(4)))
        app_mark(top, 30).pack(side="left")
        label(top, "개인정보 마스킹", "bold", SIDE_TEXT).pack(side="left", padx=(px(10), 0))
        count_row = tk.Frame(side, bg=SIDEBAR)
        count_row.pack(fill="x", padx=px(18), pady=(px(22), px(8)))
        self.count_label = label(count_row, "", "small", SIDE_MUTED)
        self.count_label.pack(side="left")
        self.btn_clear = label(count_row, "비우기", "small", SIDE_MUTED, cursor="hand2")
        self.btn_clear.pack(side="right")
        self.btn_clear.bind("<Button-1>", lambda e: self.clear_files())

        bottom = tk.Frame(side, bg=SIDEBAR)
        bottom.pack(side="bottom", fill="x", padx=px(12), pady=(px(8), px(16)))
        self._lock_buttons = []
        self._lock_entries = []
        self._lock_checks = []
        self.btn_add = Button(bottom, "파일 추가", self.add_files, "side", height=40)
        self.btn_add.pack(fill="x")
        self._lock_buttons.append(self.btn_add)
        links = tk.Frame(bottom, bg=SIDEBAR)
        links.pack(fill="x", pady=(px(12), 0))
        folder = label(links, "폴더 넣기", "small", SIDE_MUTED, cursor="hand2")
        folder.pack(side="left", padx=(px(4), 0))
        folder.bind("<Button-1>", lambda e: self.add_folder())
        self.update_note = label(bottom, "", "small_bold", MARK, cursor="hand2", wrap=True)
        self.update_note.bind("<Button-1>", lambda e: self._update_clicked())
        self._updating = False
        self._release = None
        about = label(links, "정보·라이선스", "small", SIDE_MUTED, cursor="hand2")
        about.pack(side="right", padx=(0, px(4)))
        about.bind("<Button-1>", lambda e: self.show_about())

        self.file_list = Scroll(side, SIDEBAR, "Side.Vertical.TScrollbar")
        self.file_list.pack(fill="both", expand=True, padx=(px(12), px(4)))

        # 오른쪽
        main = tk.Frame(self, bg=BG)
        main.grid(row=0, column=1, sticky="nsew")
        self.main = main
        inner = tk.Frame(main, bg=BG)
        inner.pack(fill="both", expand=True, padx=(px(28), px(28)), pady=(px(22), px(22)))

        tabs = tk.Frame(inner, bg=BG)
        tabs.pack(fill="x", padx=(px(14), 0))
        self.tab_buttons = {}
        for key, text in (("result", "검사 결과"), ("mask", "마스킹하기"), ("log", "처리 기록")):
            b = Button(tabs, text, lambda k=key: self.show_tab(k), "tab_off", height=40, font="bold",
                       width=None)
            b.configure(width=F["bold"].measure(text) + px(48))
            b.pack(side="left", padx=(0, px(3)), anchor="s")
            self.tab_buttons[key] = b

        sheet = tk.Frame(inner, bg=SHEET)
        sheet.pack(fill="both", expand=True)
        self.header = tk.Frame(sheet, bg=SHEET)
        self.header.pack(fill="x", padx=px(28), pady=(px(22), px(14)))
        tk.Frame(sheet, bg=LINE, height=1).pack(fill="x", padx=px(28))

        self.body = tk.Frame(sheet, bg=SHEET)
        self.body.pack(fill="both", expand=True, padx=(px(28), px(20)), pady=(px(18), px(18)))
        self.tabs = {
            "result": self._build_result_tab(),
            "mask": self._build_mask_tab(),
            "log": self._build_log_tab(),
        }
        self.show_tab("result")

        self.toast = tk.Canvas(main, bg=BG, highlightthickness=0, bd=0)

    def _build_result_tab(self) -> tk.Frame:
        self.result_scroll = Scroll(self.body, SHEET)
        return self.result_scroll

    def _build_mask_tab(self) -> tk.Frame:
        frame = tk.Frame(self.body, bg=SHEET)
        frame.columnconfigure(0, weight=5, uniform="mask")
        frame.columnconfigure(1, weight=6, uniform="mask")
        frame.rowconfigure(0, weight=1)

        left = Scroll(frame, SHEET)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(16)))
        col = left.inner

        label(col, "어떻게 가릴까요?", "h2").pack(fill="x", pady=(0, px(12)))
        self.mode_cards = {}
        for value, title, sub in (
            (False, "전체 가리기", "찾은 개인정보를 모두 가려요"),
            (True, "일부만 가리기", "주민번호 뒷자리, 전화번호 가운데만 가려요"),
        ):
            card = Card(col, pad=(22, 16), radius=16)
            card.pack(fill="x", pady=(0, px(10)), padx=(0, px(4)))
            label(card.body, title, "bold").pack(fill="x")
            label(card.body, sub, "small", MUTED, wrap=True).pack(fill="x", pady=(px(4), 0))
            card.configure(cursor="hand2", takefocus=1)
            bind_tree(card, "<Button-1>", lambda e, v=value: self._choose_mode(v))
            for key in ("<space>", "<Return>"):
                card.bind(key, lambda e, v=value: self._choose_mode(v))
            card.bind("<FocusIn>", lambda e: self._render_mode())
            card.bind("<FocusOut>", lambda e: self._render_mode())
            self.mode_cards[value] = card

        form = Card(col, pad=(22, 20))
        form.pack(fill="x", pady=(px(2), px(12)), padx=(0, px(4)))
        b = form.body
        label(b, "가릴 항목", "small_bold", SUB).pack(fill="x", pady=(0, px(8)))
        self.chips = {}
        groups = [
            ("개인 정보", [k for k in CHIP_LABELS if k not in DEFAULT_OFF]),
            ("회사 정보 (개인사업자 문서에서 켜세요)", [k for k in CHIP_LABELS if k in DEFAULT_OFF]),
        ]
        for n, (title, kinds) in enumerate(groups):
            if n:
                label(b, title, "small", MUTED).pack(fill="x", pady=(px(6), px(6)))
            flow = Flow(b, gap=px(6))
            flow.pack(fill="x")
            for kind in kinds:
                chip = Button(flow, CHIP_LABELS[kind], lambda k=kind: None if self.busy else
                              self.kind_vars[k].set(not self.kind_vars[k].get()),
                              "chip_on", height=32, font="small_bold")
                flow.add(chip)
                self.chips[kind] = chip
                self.kind_vars[kind].trace_add("write", lambda *_, k=kind: self._draw_chip(k))
                self._draw_chip(kind)
        quick = tk.Frame(b, bg=WHITE)
        quick.pack(fill="x", pady=(px(4), 0))
        for text, on in (("개인 정보 모두 켜기", True), ("모두 끄기", False)):
            link = label(quick, text, "small_bold", PRIMARY_TEXT, cursor="hand2")
            link.pack(side="left", padx=(0, px(14)))
            link.bind("<Button-1>", lambda e, on=on: self._set_all_kinds(on))

        label(b, "추가로 가릴 단어", "small_bold", SUB).pack(fill="x", pady=(px(14), px(8)))
        self._field(b, self.keywords, placeholder="예: 홍길동, 익산시 평동로").pack(fill="x")
        label(b, "쉼표로 구분해요. 이름표 없는 이름, 회사명처럼 형식이 없는 정보를 넣으세요.", "small", MUTED).pack(fill="x", pady=(px(6), 0))

        label(b, "가리지 않을 값 (예외)", "small_bold", SUB).pack(fill="x", pady=(px(14), px(8)))
        self._field(b, self.exceptions, placeholder="예: 063-919-1234, 기관 주소, 공용 메일").pack(fill="x")
        label(b, "쉼표로 구분해요. 기관 대표번호처럼 가리면 안 되는 값을 넣으세요.", "small", MUTED).pack(fill="x", pady=(px(6), 0))

        label(b, "저장 위치", "small_bold", SUB).pack(fill="x", pady=(px(16), px(8)))
        row = tk.Frame(b, bg=WHITE)
        row.pack(fill="x")
        find = Button(row, "찾기", self.pick_out_dir, "gray", height=40, radius=10)
        find.pack(side="right", padx=(px(8), 0))
        self._lock_buttons.append(find)
        self._field(row, self.out_dir, placeholder="원본과 같은 폴더").pack(side="left", fill="x", expand=True)
        label(b, "'파일명_마스킹'으로 새로 저장해요. 원본은 바뀌지 않아요.", "small", MUTED, wrap=True).pack(fill="x", pady=(px(6), 0))

        tk.Frame(b, bg=LINE, height=1).pack(fill="x", pady=px(16))
        ocr_check = Check(b, "스캔 문서는 글자 인식(OCR)으로 찾기", self.ocr, "그림으로 된 쪽을 읽어요. 쪽당 몇 초 걸려요.")
        ocr_check.pack(fill="x")
        meta_check = Check(b, "작성자 등 문서 정보 지우기", self.clear_meta)
        meta_check.pack(fill="x", pady=(px(12), 0))
        self._lock_checks += [ocr_check, meta_check]

        bottom = tk.Frame(frame, bg=SHEET)
        bottom.grid(row=1, column=0, sticky="ew", padx=(0, px(16)), pady=(px(12), 0))
        self.btn_run = Button(bottom, "마스킹하기", lambda: self.start(dry=False), "primary", height=50, radius=14,
                              font="button_big")
        self.btn_run.pack(fill="x")
        self.progress = tk.Canvas(bottom, bg=SHEET, height=px(6), highlightthickness=0, bd=0)
        self.lock_note = label(bottom, "가리는 동안에는 설정과 파일 목록을 바꿀 수 없어요. 끝나면 다시 풀려요.", "small", MUTED,
                               wrap=True)
        self.done_box = tk.Frame(bottom, bg=SHEET)
        self.done_box.pack(fill="x")

        self.preview = Card(frame, pad=(26, 24), fill_height=True)
        self.preview.grid(row=0, column=1, rowspan=2, sticky="nsew")
        self._render_mode()
        self._render_preview()
        return frame

    def _build_log_tab(self) -> tk.Frame:
        card = Card(self.body, pad=(22, 20), fill_height=True)
        head = tk.Frame(card.body, bg=WHITE)
        head.pack(fill="x", pady=(0, px(10)))
        label(head, "처리 기록", "h2").pack(side="left")
        Button(head, "처리 대장 엑셀로 저장", self.export_ledger, "soft", height=34, radius=10).pack(side="right")
        clear = label(head, "화면 지우기", "small", SUB, cursor="hand2")
        clear.pack(side="right", padx=(0, px(14)))
        clear.bind("<Button-1>", lambda e: self._clear_log())
        self.ledger_label = label(card.body, "", "small", MUTED)
        self.ledger_label.pack(fill="x", pady=(0, px(10)))
        self._update_ledger_label()
        self.log = tk.Text(card.body, wrap="word", state="disabled", bd=0, relief="flat", bg=WHITE, fg=SUB,
                           font=F["body"], highlightthickness=0, padx=0, spacing1=px(2), spacing3=px(2))
        bar = ttk.Scrollbar(card.body, command=self.log.yview, style="Thin.Vertical.TScrollbar")
        self.log.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)
        return card

    def _field(self, parent, var: tk.StringVar, placeholder: str = "") -> Card:
        card = Card(parent, fill=FIELD, radius=10, pad=(14, 10))
        entry = tk.Entry(card.body, textvariable=var, bd=0, relief="flat", bg=FIELD, fg=TEXT, font=F["body"],
                         disabledbackground=FIELD, disabledforeground=MUTED,
                         insertbackground=TEXT, highlightthickness=0)
        entry.pack(fill="x")
        self._lock_entries.append(entry)
        if placeholder:
            hint = tk.Label(card.body, text=placeholder, bg=FIELD, fg=MUTED, font=F["body"], anchor="w")

            def update(*_):
                if var.get():
                    hint.place_forget()
                else:
                    hint.place(x=0, rely=0.5, anchor="w")
            var.trace_add("write", update)
            hint.bind("<Button-1>", lambda e: entry.focus_set())
            update()
        return card

    def _draw_chip(self, kind: str) -> None:
        on = self.kind_vars[kind].get()
        self.chips[kind].config_button(text=("✓ " if on else "") + CHIP_LABELS[kind],
                                       style="chip_on" if on else "chip_off", outline="#7F9390" if on else LINE)

    def show_tab(self, key: str) -> None:
        self.tab = key
        for k, frame in getattr(self, "tabs", {}).items():
            frame.pack_forget()
        if hasattr(self, "tabs"):
            self.tabs[key].pack(fill="both", expand=True)
        for k, b in self.tab_buttons.items():
            b.config_button(style="tab_on" if k == key else "tab_off")

    # ---------------------------------------------------------------- 그리기

    def refresh(self, paths=None) -> None:
        """화면을 다시 그린다. paths 를 주면 그 파일들만 바뀐 것으로 보고, 고른 파일이 그 안에
        없으면 결과 칸(쪽 미리보기 포함)은 그대로 둔다 (보던 위치와 끌던 영역을 잃지 않게)."""
        self._render_sidebar()
        if paths is None or self.selected in paths or self.selected != self._result_for:
            self._render_header()
            self._render_result()
        self._render_run_button()

    def _status(self, path: Path) -> tuple[str, str]:
        info = self.info.get(path, {})
        state = info.get("state")
        if state == "scanning":
            return "개인정보를 찾는 중…", MUTED
        if state == "queued":
            return "검사 대기", MUTED
        if state == "awaiting_review":
            return "검사 시작 대기", MUTED
        if state == "idle":
            return "가릴 항목을 골라 주세요", MUTED
        if state == "error":
            return "열 수 없어요", RED
        if state == "masking":
            return "가리는 중…", TEXT
        if state == "mask_error":
            return "마스킹 실패", RED
        if state == "masked":
            res = info["mask"]
            if res.remaining:
                return f"확인 필요, {res.remaining}건 남음", ORANGE
            return f"{len(res.findings)}건 가림", GREEN
        res = info.get("scan")
        if res is not None:
            n = len(res.findings)
            return (f"개인정보 {n}건", MARK_TEXT) if n else ("개인정보 없음", MUTED)
        return "", MUTED

    def _render_sidebar(self) -> None:
        """파일 목록. 파일이 그대로면 줄을 다시 만들지 않고 상태 글자·선택 표시만 고친다.

        (파일이 수백 개일 때 검사 결과가 들어올 때마다 줄을 모두 다시 만들면 창이 몇 초씩 멈춘다.)
        """
        self.count_label.configure(text=f"파일 {len(self.files)}개" if self.files else "파일")
        if self.files and getattr(self, "_row_order", None) == self.files:
            for path in self.files:
                self._update_row(path)
            return
        self._row_order = list(self.files)
        self._row_parts: dict[Path, dict] = {}
        self.file_list.clear(keep_position=True)   # 다시 그려도 보던 위치 유지
        self._rows: list[tuple[Path, tk.Widget]] = []
        box = self.file_list.inner
        if not self.files:
            self._row_order = None
            card = Card(box, fill=SIDEBAR, outline="#4C6B6E", width=max(1, px(1.5)), dash=(4, 3), pad=(12, 22))
            card.pack(fill="x", pady=(px(4), 0), padx=(0, px(8)))
            title = label(card.body, "여기에 파일을 끌어다 놓으세요" if self.dnd else "파일을 추가해 주세요", "bold",
                          SIDE_TEXT, wrap=True)
            title.configure(anchor="center", justify="center")
            title.pack(fill="x")
            sub = label(card.body, "PDF, 엑셀, 한글(hwpx), 워드, 파워포인트", "small", SIDE_MUTED, wrap=True)
            sub.configure(anchor="center", justify="center")
            sub.pack(fill="x", pady=(px(4), 0))
            return
        name_width = px(SIDEBAR_W - 12 - 4 - 8 - 16 - 4 - 10 - 26)
        for path in self.files:
            card = Card(box, fill=SIDEBAR, radius=6, pad=(8, 9), outline="")
            card.pack(fill="x", pady=(0, px(2)), padx=(0, px(8)))
            tag, color, _ = file_type(path)
            # 파일 종류는 큰 사각형 대신 왼쪽의 가는 색 띠와 글자로
            tk.Frame(card.body, bg=color, width=px(4), height=px(36)).pack(side="left", fill="y")
            x = label(card.body, "×", "h2", SIDE_MUTED, cursor="hand2")   # 고른 줄에만 보인다
            texts = tk.Frame(card.body, bg=card.fill)
            texts.pack(side="left", fill="x", expand=True, padx=(px(10), 0))
            label(texts, ellipsize(path.name, F["bold"], name_width), "bold", SIDE_TEXT).pack(fill="x")
            line = tk.Frame(texts, bg=card.fill)
            line.pack(fill="x", pady=(px(2), 0))
            label(line, tag, "small", SIDE_MUTED).pack(side="left")
            status = label(line, "", "small", SIDE_MUTED)
            status.pack(side="left", padx=(px(8), 0))
            card.configure(cursor="hand2")
            self._rows.append((path, card))
            bind_tree(card, "<ButtonPress-1>", lambda e, p=path: self._drag_start(e, p))
            bind_tree(card, "<B1-Motion>", self._drag_move)
            bind_tree(card, "<ButtonRelease-1>", self._drag_end)
            for seq in ("<ButtonPress-1>", "<B1-Motion>", "<ButtonRelease-1>"):
                x.unbind(seq)
            x.bind("<Button-1>", lambda e, p=path: self.remove_file(p))
            self._hoverable(card, lambda p=path: SIDE_SELECTED if p == self.selected else SIDEBAR, SIDE_HOVER)
            self._row_parts[path] = {"card": card, "x": x, "status": status, "selected": None, "text": None}
            self._update_row(path)
        if len(self.files) > 1:
            hint = label(box, "끌어서 순서를 바꿀 수 있어요", "small", SIDE_MUTED)
            hint.pack(fill="x", padx=(px(4), 0), pady=(px(8), 0))

    def _update_row(self, path: Path) -> None:
        """한 줄의 선택 표시와 상태 글자만 바꾼다 (바뀐 것이 있을 때만)."""
        parts = self._row_parts.get(path)
        if not parts:
            return
        selected = path == self.selected
        if parts["selected"] != selected:
            parts["selected"] = selected
            parts["card"].restyle(fill=SIDE_SELECTED if selected else SIDEBAR)
            if selected:
                parts["x"].pack(side="right", padx=(0, px(4)))
            else:
                parts["x"].pack_forget()
        status, fg = self._status(path)
        if parts["text"] != (status, fg):
            parts["text"] = (status, fg)
            parts["status"].configure(text=status, fg=SIDE_STATE.get(fg, SIDE_MUTED))

    # ---------------------------------------------------------------- 목록 순서 바꾸기 (끌어 놓기)

    def _drag_start(self, e, path: Path) -> None:
        self._drag = {"path": path, "y": e.y_root, "active": False, "target": None, "line": None}

    def _drop_index(self, y_root: int) -> int:
        """포인터 높이에 해당하는 끼워 넣을 자리 (0 ~ 파일 수)."""
        for i, (_, row) in enumerate(self._rows):
            if y_root < row.winfo_rooty() + row.winfo_height() / 2:
                return i
        return len(self._rows)

    def _drag_move(self, e) -> None:
        drag = getattr(self, "_drag", None)
        if not drag or self.busy:
            return
        if not drag["active"]:
            if abs(e.y_root - drag["y"]) < px(6):
                return
            drag["active"] = True
            drag["line"] = tk.Frame(self.file_list.inner, bg=MARK, height=max(2, px(3)))
        # 목록 위·아래 끝에 가까우면 저절로 스크롤
        top = self.file_list.canvas.winfo_rooty()
        bottom = top + self.file_list.canvas.winfo_height()
        if e.y_root < top + px(24):
            self.file_list._scroll(-1)
        elif e.y_root > bottom - px(24):
            self.file_list._scroll(1)
        index = self._drop_index(e.y_root)
        drag["target"] = index
        inner_top = self.file_list.inner.winfo_rooty()
        if index < len(self._rows):
            y = self._rows[index][1].winfo_rooty() - inner_top - px(2)
        else:
            last = self._rows[-1][1]
            y = last.winfo_rooty() + last.winfo_height() - inner_top
        drag["line"].place(x=0, y=max(0, y), relwidth=1, width=-px(8))
        drag["line"].lift()

    def _drag_end(self, e) -> None:
        drag = getattr(self, "_drag", None)
        self._drag = None
        if not drag:
            return
        path = drag["path"]
        if not drag["active"]:
            self.select(path)                 # 끌지 않고 눌렀다 떼면 선택
            return
        if drag["line"] is not None:
            drag["line"].destroy()
        self.move_file(path, drag["target"])

    def move_file(self, path: Path, index: int | None) -> None:
        """path 를 목록의 index 자리(옮기기 전 기준)로 옮긴다."""
        if self.busy:
            return
        if index is None or path not in self.files:
            return
        old = self.files.index(path)
        if index > old:
            index -= 1                        # 자기 자리를 뺀 뒤의 위치
        if index == old:
            return
        self.files.pop(old)
        self.files.insert(index, path)
        self._render_sidebar()
        self.show_toast(f"{index + 1}번째로 옮겼어요")

    def _hoverable(self, card: "Card", normal, hover: str) -> None:
        """목록 줄에 마우스를 올리면 바탕색을 바꾼다 (안쪽 글자 위로 옮겨 가도 유지).

        normal 은 색 또는 지금의 기본색을 돌려주는 함수. 고른 줄(기본색이 다른 줄)은 바꾸지 않는다.
        """
        base = normal if callable(normal) else (lambda: normal)

        def inside() -> bool:
            w = card.winfo_containing(*card.winfo_pointerxy())
            while w is not None:
                if w is card:
                    return True
                w = w.master
            return False

        def enter(_=None):
            if base() == SIDEBAR and card.fill != hover:
                card.restyle(fill=hover)

        def leave(_=None):
            card.after(20, lambda: card.winfo_exists() and not inside() and card.fill != base()
                       and card.restyle(fill=base()))

        bind_tree(card, "<Enter>", enter)
        bind_tree(card, "<Leave>", leave)

    def _render_header(self) -> None:
        for child in self.header.winfo_children():
            child.destroy()
        path = self.selected
        texts_args: list[str] = []
        marked = None
        if path is None:
            title = "파일을 넣으면 바로 개인정보를 찾아 보여 드려요"
            texts_args = ["PDF·엑셀·한글(hwpx)·워드·파워포인트 파일이나 폴더를 이 창에 끌어다 놓거나, 왼쪽 아래 '파일 추가'를 누르세요."]
        else:
            tag, color, kind = file_type(path)
            title = path.name
            info = self.info.get(path, {})
            res = info.get("scan")
            texts_args = [kind]
            if res is not None:
                texts_args.append(f"{res.pages}{res.unit}")
                marked = f"개인정보 {len(res.findings)}건" if res.findings else None
                if not res.findings:
                    texts_args.append("개인정보 없음")
            else:
                status, _ = self._status(path)
                if status:
                    texts_args.append(status)
            masked = info.get("mask")
            if masked is not None and not masked.remaining:
                seal(self.header, "가림\n완료").pack(side="right", anchor="n")
        texts = tk.Frame(self.header, bg=SHEET)
        texts.pack(side="left", fill="x", expand=True, padx=(0, px(16)))
        label(texts, ellipsize(title, F["h1"], px(620)), "h1").pack(fill="x")
        if path is None:
            label(texts, texts_args[0], "body", SUB, wrap=True).pack(fill="x", pady=(px(4), 0))
        else:
            meta_line(texts, texts_args, marked).pack(anchor="w", pady=(px(6), 0))

    def _render_result(self) -> None:
        path = self.selected
        same = path is not None and path == self._result_for
        if same and self._preview_dragging:
            self._result_pending = True        # 영역을 다 끈 뒤에 다시 그린다
            return
        self._result_pending = False
        scroll = self.result_scroll
        top = scroll.canvas.canvasy(0) if same else 0
        scroll.clear(keep_position=same)
        self._result_for = path
        self._build_result(scroll.inner, path)
        if same and top > 0:
            # 같은 파일을 다시 그릴 때는 보던 위치를 지킨다
            scroll.update_idletasks()
            scroll.canvas.configure(scrollregion=scroll.canvas.bbox("all"))
            height = max(scroll.inner.winfo_reqheight(), 1)
            scroll.canvas.yview_moveto(top / height)

    def _build_result(self, box: tk.Frame, path: Path | None) -> None:
        pad = {"padx": (0, px(6))}
        if path is None:
            card = Card(box, pad=(0, 4), outline="")
            card.pack(fill="x", **pad)
            label(card.body, "주민등록번호, 전화번호, 이메일, 계좌번호, 이름, 주소 등을 찾고, '마스킹하기'에서 한 번에 가려요.",
                  "body", SUB, wrap=True).pack(fill="x")
            row = tk.Frame(card.body, bg=WHITE)
            row.pack(fill="x", pady=(px(18), 0))
            Button(row, "파일 추가", self.add_files, "primary", height=40, radius=12).pack(side="left")
            Button(row, "폴더 넣기", self.add_folder, "gray", height=40, radius=12).pack(side="left", padx=(px(8), 0))
            tk.Frame(card.body, bg=LINE, height=1).pack(fill="x", pady=(px(22), px(14)))
            for title, sub in (
                ("복구할 수 없게 지워요", "PDF는 글자를 덮기만 하지 않고 파일에서 삭제해요."),
                ("원본은 그대로 둬요", "'파일명_마스킹'으로 새 파일을 만들어요."),
                ("스캔 문서와 사진도 읽어요", "그림 속 글자를 인식(OCR)해서 찾아요."),
                ("문서를 밖으로 보내지 않아요", "모든 처리는 이 컴퓨터 안에서 끝나요. 새 버전 확인만 원할 때 인터넷을 써요."),
            ):
                line = tk.Frame(card.body, bg=WHITE)
                line.pack(fill="x", pady=(0, px(8)))
                bar = tk.Canvas(line, width=px(14), height=px(14), bg=WHITE, highlightthickness=0, bd=0)
                bar.create_rectangle(0, px(4), px(14), px(10), fill=INK, outline=INK)
                bar.pack(side="left", anchor="n", pady=(px(3), 0))
                label(line, title, "bold").pack(side="left", padx=(px(10), px(10)))
                label(line, sub, "body", SUB).pack(side="left")
            return

        info = self.info.get(path, {})
        state = info.get("state")
        res: MaskResult | None = info.get("scan")

        if info.get("mask") is not None or info.get("mask_error"):
            self._mask_card(box, path, info)

        if state == "awaiting_review":
            card = Card(box, pad=(26, 24))
            card.pack(fill="x", **pad)
            label(card.body, "파일을 추가했어요. 아직 검사하지 않았어요.", "h2").pack(fill="x")
            label(card.body, "파일을 확인한 뒤 검사를 시작하세요. 원본은 바뀌지 않아요.", "body", SUB, wrap=True).pack(fill="x", pady=(px(6), 0))
            Button(card.body, "개인정보 검사", lambda: self.start(dry=True), "primary", height=40, radius=10).pack(
                anchor="w", pady=(px(12), 0))
            return
        if res is None and state in ("masking", "masked", "mask_error"):
            if state == "masking":
                card = Card(box, pad=(26, 24))
                card.pack(fill="x", **pad)
                label(card.body, "가리는 중이에요…", "h2").pack(fill="x")
            return                              # 검사 전에 바로 가린 파일: 마스킹 결과만 보여 준다
        if state in ("queued", "scanning") or (res is None and state not in ("error", "idle")):
            card = Card(box, pad=(26, 24))
            card.pack(fill="x", pady=(0, px(12)), **pad)
            label(card.body, "개인정보를 찾고 있어요…", "h2").pack(fill="x")
            label(card.body, "스캔 문서는 글자를 읽느라 조금 더 걸려요.", "body", SUB).pack(fill="x", pady=(px(6), 0))
            return
        if state == "error":
            card = Card(box, pad=(26, 24))
            card.pack(fill="x", **pad)
            if info.get("locked"):
                label(card.body, "암호가 걸린 PDF예요", "h2", RED).pack(fill="x")
                text = ("넣은 암호가 맞지 않아요. 다시 넣어 주세요." if info.get("password")
                        else "암호를 넣으면 검사하고 가릴 수 있어요. 암호는 저장하지 않아요.")
                label(card.body, text, "body", SUB, wrap=True).pack(fill="x", pady=(px(6), 0))
                Button(card.body, "암호 넣기", lambda: self._ask_password(path), "primary", height=40,
                       radius=10).pack(anchor="w", pady=(px(12), 0))
                return
            label(card.body, "이 파일을 열 수 없어요", "h2", RED).pack(fill="x")
            label(card.body, info.get("error", ""), "body", SUB, wrap=True).pack(fill="x", pady=(px(6), 0))
            return
        if state == "idle" or res is None:
            card = Card(box, pad=(26, 24))
            card.pack(fill="x", **pad)
            label(card.body, "가릴 항목을 골라 주세요", "h2").pack(fill="x")
            label(card.body, "'마스킹하기'에서 가릴 항목을 하나 이상 켜거나 단어를 입력하면 다시 찾아요.", "body", SUB, wrap=True).pack(fill="x", pady=(px(6), 0))
            return

        n = len(res.findings)
        summary = Card(box, pad=(0, 4), outline="")
        summary.pack(fill="x", pady=(0, px(12)), **pad)
        top = tk.Frame(summary.body, bg=WHITE)
        top.pack(fill="x")
        if n:
            Button(top, "가리러 가기", lambda: self.show_tab("mask"), "primary", height=40, radius=10).pack(
                side="right", anchor="n")
        label(top, f"개인정보 {n}건을 찾았어요" if n else "개인정보를 찾지 못했어요", "big").pack(anchor="w")
        desc = ("지금 고른 항목으로 찾은 결과예요. 아래에서 위치를 확인하고, 가리러 가기를 누르세요." if n
                else "지금 고른 항목으로는 찾은 것이 없어요. 이름표 없는 이름이나 회사명은 '추가로 가릴 단어'에 넣어 주세요.")
        label(summary.body, desc, "body", SUB, wrap=True).pack(fill="x", pady=(px(6), 0))
        if n:
            counts: dict[str, int] = {}
            for f in res.findings:
                counts[kind_label(f.kind)] = counts.get(kind_label(f.kind), 0) + 1
            tags = Flow(summary.body, gap=px(6))
            tags.pack(fill="x", pady=(px(14), 0))
            for name, count in sorted(counts.items(), key=lambda kv: -kv[1]):
                short = name.split(" (")[0]
                tags.add(tk.Label(tags, text=f" {short}  {count} ", font=F["small_bold"], fg=MARK_TEXT, bg=MARK_SOFT,
                                  padx=px(6), pady=px(3)))

        if path.suffix.lower() == ".pdf" and res.pages:
            card = Card(box, pad=(24, 20))
            card.pack(fill="x", pady=(0, px(12)), **pad)
            self._fill_page_card(card.body, path, res)

        if n:
            card = Card(box, pad=(24, 20))
            card.pack(fill="x", pady=(0, px(12)), **pad)
            head = tk.Frame(card.body, bg=WHITE)
            head.pack(fill="x", pady=(0, px(6)))
            label(head, "찾은 위치", "h2").pack(side="left")
            label(head, "앞의 60건만 보여 드려요" if n > 60 else f"{n}건", "small_bold", MUTED).pack(side="right")
            for i, f in enumerate(res.findings[:60]):
                if i:
                    tk.Frame(card.body, bg="#F2F4F6", height=1).pack(fill="x")
                row = tk.Frame(card.body, bg=WHITE)
                row.pack(fill="x", pady=px(10))
                badge(row, ICON_LABELS.get(f.kind, "?"), MARK_SOFT, 40, 10, "bold").pack(side="left")
                texts = tk.Frame(row, bg=WHITE)
                texts.pack(side="left", fill="x", expand=True, padx=(px(14), 0))
                where = f.where or f"{f.page}쪽"
                label(texts, kind_label(f.kind), "bold").pack(fill="x")
                redacted(texts, f.preview, "small").pack(anchor="w", pady=(px(3), 0))
                label(row, where, "small", MUTED).pack(side="right")
                if f.rects and self._is_excluded(path, f):
                    label(row, "빼기로 함", "small_bold", ORANGE).pack(side="right", padx=(0, px(12)))
            if n > 60:
                label(card.body, f"외 {n - 60}건", "small", MUTED).pack(fill="x", pady=(px(8), 0))

        notes = list(res.notes)
        if res.ocr_pages:
            notes.append(f"{', '.join(map(str, res.ocr_pages))}쪽은 스캔 문서라 글자 인식(OCR)으로 찾았어요. 인식이 틀려 빠질 수 있어요.")
        if res.ocr_error:
            notes.append(f"글자 인식(OCR)에 실패했어요: {res.ocr_error}")
        if res.image_only_pages:
            notes.append(f"{', '.join(map(str, res.image_only_pages))}쪽은 그림만 있어 찾지 못했어요.")
        if notes:
            card = Card(box, fill="#FFF8E6", pad=(24, 18))
            card.pack(fill="x", pady=(0, px(12)), **pad)
            label(card.body, "직접 확인해 주세요", "bold", "#B26A00").pack(fill="x", pady=(0, px(6)))
            for note in notes:
                label(card.body, "· " + note, "body", SUB, wrap=True).pack(fill="x", pady=(px(2), 0))

    # ---------------------------------------------------------------- PDF 쪽 미리보기 (직접 고르기)

    def _overrides(self, path: Path) -> dict:
        return self.info.setdefault(path, {}).setdefault("overrides", {})

    def _is_excluded(self, path: Path, f) -> bool:
        excl = self._overrides(path).get(f.page - 1, {}).get("exclude", [])
        return any(_same_rect(r, e) for r in f.rects for e in excl)

    def _fill_page_card(self, body: tk.Frame, path: Path, res: MaskResult) -> None:
        for child in body.winfo_children():
            child.destroy()
        info = self.info[path]
        page_no = min(info.get("view_page", 0), res.pages - 1)
        overrides = self._overrides(path)

        head = tk.Frame(body, bg=WHITE)
        head.pack(fill="x")
        label(head, "쪽 미리보기", "h2").pack(side="left")
        nav = tk.Frame(head, bg=WHITE)
        nav.pack(side="right")

        def go(delta: int) -> None:
            info["view_page"] = max(0, min(res.pages - 1, page_no + delta))
            self._fill_page_card(body, path, res)

        Button(nav, "‹", lambda: go(-1), "gray", height=32, width=36, radius=10).pack(side="left")
        label(nav, f"{page_no + 1} / {res.pages}쪽", "small_bold", SUB).pack(side="left", padx=px(10))
        Button(nav, "›", lambda: go(1), "gray", height=32, width=36, radius=10).pack(side="left")
        label(body, "노란 상자를 누르면 가리지 않고 빼요 (다시 누르면 되돌려요). 빈 곳을 끌면 가릴 영역을 직접 추가하고, "
              "파란 상자를 누르면 지워요.", "small", MUTED, wrap=True).pack(fill="x", pady=(px(6), px(12)))

        try:
            image, zoom, rot, derot = self._page_image(path, page_no, info.get("password"))
        except Exception as exc:
            label(body, f"미리보기를 만들 수 없어요: {exc}", "small", RED).pack(fill="x")
            return

        holder = tk.Frame(body, bg=WHITE)
        holder.pack(fill="x")
        canvas = tk.Canvas(holder, width=image.width(), height=image.height(), bg=FIELD, highlightthickness=1,
                           highlightbackground=LINE, cursor="crosshair")
        canvas.pack()
        canvas.create_image(0, 0, image=image, anchor="nw")
        canvas.image = image  # 그림이 사라지지 않도록 붙잡아 둔다
        canvas.bind("<Destroy>", lambda e: setattr(self, "_preview_dragging", False), add="+")
        summary = label(body, "", "small_bold", SUB)
        summary.pack(fill="x", pady=(px(10), 0))
        page_override = overrides.setdefault(page_no, {"exclude": [], "add": []})
        findings = [f for f in res.findings if f.page == page_no + 1 and f.rects]

        def to_canvas(r):
            # 찾은 위치·직접 더한 영역은 돌리기 전 쪽 좌표로 저장돼 있다. 돌아간 쪽(/Rotate)은 돌려서 그린다.
            return workers.page_to_view(r, rot, zoom)

        def draw() -> None:
            canvas.delete("box")
            for i, f in enumerate(findings):
                off = self._is_excluded(path, f)
                for r in f.rects:
                    # 안쪽을 채우면 작은 글자가 안 보이므로 테두리만 그린다 (빈 안쪽도 누를 수 있게 투명 채움)
                    x0, y0, x1, y1 = to_canvas(r)
                    canvas.create_rectangle(x0 - 1, y0 - 1, x1 + 1, y1 + 1, outline=FAINT if off else MARK_EDGE,
                                            width=2, dash=(4, 3) if off else None, tags=("box", f"hit{i}"))
            for j, r in enumerate(page_override["add"]):
                canvas.create_rectangle(*to_canvas(r), outline=PRIMARY, width=2, fill=PRIMARY, stipple="gray25",
                                        tags=("box", f"add{j}"))
            n_off = sum(self._is_excluded(path, f) for f in findings)
            summary.configure(text=f"이 쪽에서 {len(findings)}곳을 찾았고, {n_off}곳은 빼고 {len(page_override['add'])}곳은 직접 더했어요")

        state = {"start": None, "item": None, "handled": False}

        def toggle(i: int) -> None:
            f = findings[i]
            excl = page_override["exclude"]
            if self._is_excluded(path, f):
                excl[:] = [e for e in excl if not any(_same_rect(r, e) for r in f.rects)]
            else:
                excl.extend(list(r) for r in f.rects)
            draw()

        def press(e) -> None:
            if self.busy:
                return
            def inside(r) -> bool:
                x0, y0, x1, y1 = to_canvas(r)
                return x0 - 3 <= e.x <= x1 + 3 and y0 - 3 <= e.y <= y1 + 3

            for j, r in enumerate(page_override["add"]):
                if inside(r):
                    del page_override["add"][j]
                    draw()
                    return
            for i, f in enumerate(findings):
                if any(inside(r) for r in f.rects):
                    toggle(i)
                    return
            state["start"] = (e.x, e.y)
            state["item"] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline=PRIMARY, width=2, dash=(4, 2))
            self._preview_dragging = True

        def motion(e) -> None:
            if state["start"]:
                canvas.coords(state["item"], *state["start"], e.x, e.y)

        def release(e) -> None:
            if not state["start"]:
                return
            x0, y0 = state["start"]
            canvas.delete(state["item"])
            state["start"] = None
            self._preview_dragging = False
            if abs(e.x - x0) > 4 and abs(e.y - y0) > 4:
                # 화면에 보이는 (돌아간) 좌표를 마스킹에 쓰는 돌리기 전 좌표로 바꿔 저장한다
                page_override["add"].append(workers.view_to_page(x0, y0, e.x, e.y, derot, zoom))
                draw()
            if self._result_pending:
                self.after_idle(self._render_result)

        canvas.bind("<ButtonPress-1>", press)
        canvas.bind("<B1-Motion>", motion)
        canvas.bind("<ButtonRelease-1>", release)
        draw()

    def _page_image(self, path: Path, page_no: int, password: str | None = None):
        """쪽 미리보기 그림과 배율·회전 행렬. 한 번 그린 쪽은 기억해 두고 다시 쓴다."""
        import base64

        import pymupdf as fitz

        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            stamp = None
        key = (path, page_no, px(620), px(680), stamp)
        hit = self._page_cache.pop(key, None)
        if hit is None:
            with fitz.open(path) as doc:
                if doc.needs_pass:
                    doc.authenticate(password or "")
                page = doc[page_no]
                zoom = min(px(620) / page.rect.width, px(680) / page.rect.height)
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
                rot, derot = tuple(page.rotation_matrix), tuple(page.derotation_matrix)
            image = tk.PhotoImage(data=base64.b64encode(pix.tobytes("png")))
            hit = (image, zoom, rot, derot)
        self._page_cache[key] = hit           # 가장 최근에 쓴 것을 뒤로
        while len(self._page_cache) > 12:
            self._page_cache.pop(next(iter(self._page_cache)))
        return hit

    def _feature_cards(self, box) -> None:
        row = tk.Frame(box, bg=BG)
        row.pack(fill="x", pady=(px(12), 0), padx=(0, px(6)))
        items = [
            ("복구할 수 없게", "글자를 덮기만 하지 않고 지워요"),
            ("원본은 그대로", "'파일명_마스킹'으로 새로 저장해요"),
            ("스캔 문서도", "글자 인식(OCR)으로 찾아요"),
            ("인터넷 없이", "모든 처리를 이 컴퓨터에서 해요"),
        ]
        for i, (title, sub) in enumerate(items):
            row.columnconfigure(i, weight=1, uniform="feature")
            card = Card(row, pad=(20, 18))
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else px(6), 0 if i == 3 else px(6)))
            label(card.body, title, "bold").pack(fill="x")
            label(card.body, sub, "small", MUTED, wrap=True).pack(fill="x", pady=(px(4), 0))

    def _mask_card(self, box, path: Path, info: dict) -> None:
        card = Card(box, fill="#EFFAF5" if info.get("mask") and not info["mask"].remaining else WHITE, pad=(26, 20))
        card.pack(fill="x", pady=(0, px(12)), padx=(0, px(6)))
        if info.get("mask_error"):
            label(card.body, "마스킹하지 못했어요", "h2", RED).pack(fill="x")
            label(card.body, info["mask_error"], "body", SUB, wrap=True).pack(fill="x", pady=(px(6), 0))
            return
        res: MaskResult = info["mask"]
        title = f"{len(res.findings)}건을 가려 저장했어요"
        if res.remaining:
            title += f". {res.remaining}건은 남아 있을 수 있어요"
        label(card.body, title, "h2", ORANGE if res.remaining else "#037A4B").pack(fill="x")
        label(card.body, str(res.output), "small", SUB, wrap=True).pack(fill="x", pady=(px(6), px(12)))
        row = tk.Frame(card.body, bg=card.fill)
        row.pack(fill="x")
        Button(row, "결과 파일 열기", lambda: self._open(res.output), "soft", height=36, radius=10).pack(side="left")
        Button(row, "폴더 열기", lambda: self._open(res.output.parent), "white", height=36, radius=10,
               outline=LINE).pack(side="left", padx=(px(8), 0))

    def _render_mode(self) -> None:
        focus = self.focus_get()
        for value, card in self.mode_cards.items():
            on = self.partial.get() == value
            focused = focus is card
            card.restyle(fill=SELECT_FILL if on else WHITE,
                         outline=FOCUS if focused else (PRIMARY if on else LINE),
                         width=px(2) if (on or focused) else 1)

    def _choose_mode(self, partial: bool) -> None:
        if not self.busy:
            self.partial.set(partial)

    def _set_locked(self, locked: bool) -> None:
        """마스킹하는 동안 설정과 파일 목록을 바꾸지 못하게 잠근다 (바꿔도 진행 중인 작업에는 반영되지 않으므로)."""
        for b in self._lock_buttons:
            b.config_button(enabled=not locked)
        for kind, chip in self.chips.items():
            chip.config_button(enabled=not locked)
        for entry in self._lock_entries:
            entry.configure(state="disabled" if locked else "normal")
        for check in self._lock_checks:
            check.set_enabled(not locked)
        for card in self.mode_cards.values():
            card.configure(cursor="arrow" if locked else "hand2")
        if locked:
            self.lock_note.pack(fill="x", pady=(px(8), 0), before=self.done_box)
        else:
            self.lock_note.pack_forget()

    def _set_all_kinds(self, on: bool) -> None:
        if self.busy:
            return
        for kind, var in self.kind_vars.items():
            var.set(on and kind not in DEFAULT_OFF)

    def _render_preview(self) -> None:
        body = self.preview.body
        for child in body.winfo_children():
            child.destroy()
        label(body, "미리보기", "h2").pack(fill="x")
        label(body, "노랗게 칠한 부분이 가려져요. PDF는 글자를 지우고 검은 상자로 덮고, 엑셀·한글·워드·파워포인트는 * 로 바꿔요.",
              "small", MUTED, wrap=True).pack(fill="x", pady=(px(4), px(8)))
        partial = self.partial.get()
        rows = []
        for kind, sample in SAMPLES.items():
            if self.kind_vars[kind].get():
                after = mask_text(sample, find_pii(sample, kinds=[kind]), partial)
                rows.append((CHIP_LABELS[kind], sample, after))
        for value in self._split(self.exceptions.get())[:3]:
            rows.append(("예외", value, value))
        for word in [w.strip() for w in self.keywords.get().split(",") if w.strip()][:5]:
            rows.append(("추가 단어", word, mask_text(word, find_pii(word, kinds=[], keywords=[word]))))
        if not rows:
            label(body, "가릴 항목이 없어요. 왼쪽에서 하나 이상 골라 주세요.", "body", SUB, wrap=True).pack(fill="x")
            return
        text = tk.Text(body, wrap="char", bd=0, relief="flat", bg=WHITE, fg=TEXT, font=F["body"], highlightthickness=0,
                       cursor="arrow", spacing1=px(1), spacing3=px(2))
        bar = ttk.Scrollbar(body, command=text.yview, style="Thin.Vertical.TScrollbar")
        text.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        text.tag_configure("name", font=F["small"], foreground=SUB, spacing1=px(12))
        text.tag_configure("before", foreground=SUB)
        text.tag_configure("mark", background=MARK, foreground=MARK_TEXT)
        text.tag_configure("bar", background=INK, foreground=INK)
        for name, before, after in rows:
            text.insert("end", name + "\n", "name")
            hidden = [i for i, (b, a) in enumerate(zip(before, after)) if a == "*" and b != "*"]
            for i, ch in enumerate(before):
                text.insert("end", ch, ("before", "mark") if i in hidden else "before")
            text.insert("end", "\n")
            for i, ch in enumerate(after):
                text.insert("end", ch, "bar" if i in hidden else ())
            if not hidden:
                text.insert("end", "  그대로 둬요", "name")
            text.insert("end", "\n")
        text.configure(state="disabled")

    def _render_run_button(self) -> None:
        if self.busy:
            return
        n = len(self.files)
        self.btn_run.config_button(text=f"파일 {n}개 마스킹하기" if n else "파일을 먼저 넣어 주세요", enabled=bool(n))

    def _render_done(self) -> None:
        for child in self.done_box.winfo_children():
            child.destroy()
        if not self.last_outputs:
            return
        card = Card(self.done_box, pad=(16, 12), fill=SELECT_FILL)
        card.pack(fill="x", pady=(px(10), 0))
        n = len(self.last_outputs)
        row = tk.Frame(card.body, bg=card.fill)
        row.pack(fill="x")
        Button(row, "폴더 열기", self.open_out_dir, "soft", height=32).pack(side="right")
        if n == 1:
            Button(row, "파일 열기", lambda: self._open(self.last_outputs[0]), "soft", height=32).pack(
                side="right", padx=(0, px(6)))
        label(row, "저장했어요" if n == 1 else f"파일 {n}개를 저장했어요", "bold", PRIMARY).pack(side="left")
        shown = self.last_outputs[0] if n == 1 else self.last_outputs[0].parent
        label(card.body, str(shown), "small", SUB, wrap=True).pack(fill="x", pady=(px(4), 0))

    def _draw_progress(self, done: int, total: int) -> None:
        c = self.progress
        if not c.winfo_ismapped():
            c.pack(fill="x", pady=(px(10), 0), before=self.done_box)
        c.update_idletasks()
        w, h = c.winfo_width(), int(c["height"])
        c.delete("all")
        round_rect(c, 0, 0, w - 1, h - 1, h / 2, fill=LINE, outline=LINE)
        if total and done:
            round_rect(c, 0, 0, max(h, (w - 1) * done / total), h - 1, h / 2, fill=PRIMARY, outline=PRIMARY)

    def show_toast(self, text: str) -> None:
        c = self.toast
        c.delete("all")
        w, h = F["bold"].measure(text) + px(48), px(44)
        c.configure(width=w, height=h, bg=BG)
        round_rect(c, 0, 0, w - 1, h - 1, h / 2, fill=INK, outline=INK)
        c.create_text(w / 2, h / 2, text=text, fill=WHITE, font=F["bold"])
        c.place(relx=0.5, rely=1.0, y=-px(28), anchor="s")
        c.tk.call("raise", c._w)
        if self._toast_after:
            self.after_cancel(self._toast_after)
        self._toast_after = self.after(2600, c.place_forget)

    # ---------------------------------------------------------------- 파일 목록

    def _enable_drop(self) -> bool:
        """창 어디에든 파일을 끌어다 놓을 수 있게 한다. 지원되지 않는 환경이면 False."""
        try:
            from tkinterdnd2 import DND_FILES

            self.master.drop_target_register(DND_FILES)
            self.master.dnd_bind("<<Drop>>", self.on_drop)
            return True
        except Exception:
            return False

    def on_drop(self, event) -> None:
        if self.busy:
            self.show_toast("가리는 동안에는 파일을 넣을 수 없어요")
            return
        self.add_paths(self.tk.splitlist(event.data))

    def add_paths(self, paths) -> None:
        """파일·폴더가 섞인 목록을 추가한다. 폴더는 안의 지원 파일을 모두 넣는다."""
        before, skipped = len(self.files), 0
        for p in map(Path, paths):
            if p.is_dir():
                self._add(sorted(f for f in p.rglob("*") if is_supported(f) and "_마스킹" not in f.stem))
            elif is_supported(p):
                self._add([p])
            else:
                skipped += 1
        added = len(self.files) - before
        if skipped:
            self._write(f"{added}개 추가, 지원하지 않는 형식 {skipped}개는 제외했습니다 (PDF·엑셀·한글 hwpx·워드·파워포인트만 가능. 옛 형식 .hwp/.doc/.ppt 는 새 형식으로 다시 저장하세요).")
            self.show_toast(f"지원하지 않는 파일 {skipped}개는 뺐어요")

    def _add(self, paths, *, scan=True) -> None:
        new = []
        for p in map(Path, paths):
            if is_supported(p) and p not in self.files:
                self.files.append(p)
                new.append(p)
        if not new:
            return
        if scan:
            opts = self.options()
            for p in new:
                self._queue_scan(p, opts)
        else:
            for p in new:
                self.info[p] = {"state": "awaiting_review"}
        if self.selected is None:
            self.selected = new[0]
        self.refresh()

    def add_files(self) -> None:
        if self.busy:
            self.show_toast("가리는 동안에는 파일을 넣을 수 없어요")
            return
        self._add(filedialog.askopenfilenames(
            title="파일 선택",
            filetypes=[
                ("지원하는 모든 파일", "*.pdf *.xlsx *.xlsm *.hwpx *.docx *.docm *.pptx *.pptm"),
                ("PDF", "*.pdf"),
                ("엑셀", "*.xlsx *.xlsm"),
                ("한글", "*.hwpx"),
                ("워드", "*.docx *.docm"),
                ("파워포인트", "*.pptx *.pptm"),
            ],
        ))

    def add_folder(self) -> None:
        if self.busy:
            self.show_toast("가리는 동안에는 파일을 넣을 수 없어요")
            return
        folder = filedialog.askdirectory(title="폴더 선택")
        if folder:
            self.add_paths([folder])

    def _select_step(self, step: int) -> None:
        if not self.files or isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        i = self.files.index(self.selected) if self.selected in self.files else -1
        self.select(self.files[max(0, min(len(self.files) - 1, i + step))])

    def select(self, path: Path) -> None:
        self.selected = path
        self.refresh()
        if self.tab == "log":
            self.show_tab("result")
        row = next((r for p_, r in getattr(self, "_rows", []) if p_ == path), None)
        if row is not None:
            self.file_list.show(row)      # 목록이 길어도 고른 파일이 보이게

    def remove_file(self, path: Path | None) -> None:
        if self.busy:
            self.show_toast("가리는 동안에는 목록을 바꿀 수 없어요")
            return
        if path is None or path not in self.files:
            return
        i = self.files.index(path)
        self.files.remove(path)
        self.info.pop(path, None)
        if self.selected == path:
            self.selected = self.files[min(i, len(self.files) - 1)] if self.files else None
        self.refresh()

    def remove_selected(self) -> None:
        self.remove_file(self.selected)

    def clear_files(self) -> None:
        if self.busy:
            self.show_toast("가리는 동안에는 목록을 바꿀 수 없어요")
            return
        self.files.clear()
        self.info.clear()
        self.selected = None
        self.scan_gen += 1
        self.refresh()

    def pick_out_dir(self) -> None:
        if self.busy:
            return
        folder = filedialog.askdirectory(title="저장 폴더 선택")
        if folder:
            self.out_dir.set(folder)

    def show_about(self) -> None:
        """프로그램 정보와 라이선스 고지 (AGPL 이 요구하는 '적절한 법적 고지')."""
        from .about import NOTICE, license_text

        win = tk.Toplevel(self.master, bg=BG)
        win.title("정보·라이선스")
        win.geometry(f"{px(680)}x{px(580)}")
        frame = tk.Frame(win, bg=BG)
        frame.pack(fill="both", expand=True, padx=px(20), pady=px(20))
        buttons = tk.Frame(frame, bg=BG)
        buttons.pack(side="bottom", fill="x", pady=(px(14), 0))
        card = Card(frame, pad=(22, 20), fill_height=True)
        card.pack(fill="both", expand=True)
        text = tk.Text(card.body, wrap="word", bd=0, relief="flat", bg=WHITE, fg=SUB, font=F["body"],
                       highlightthickness=0, spacing1=px(1), spacing3=px(1))
        scroll = ttk.Scrollbar(card.body, command=text.yview, style="Thin.Vertical.TScrollbar")
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)

        def show(content: str) -> None:
            text.configure(state="normal")
            text.delete("1.0", "end")
            text.insert("1.0", content)
            text.configure(state="disabled")

        upd = tk.Frame(frame, bg=BG)
        upd.pack(side="bottom", fill="x", pady=(px(14), 0), before=card)   # 글 상자보다 먼저 자리를 잡는다
        Button(upd, "새 버전 확인", lambda: self.check_for_update(quiet=False), "primary", height=36).pack(side="left")
        self.about_version = label(upd, f"지금 버전 v{__version__}", "small", SUB)
        self.about_version.pack(side="left", padx=(px(12), 0))
        auto = Check(upd, "켤 때 자동으로 확인 (GitHub 에 버전 번호만 물어봐요)", self.check_updates)
        auto.pack(side="right")
        self.about_full = Button(buttons, "라이선스 전문 보기", lambda: show(license_text()), "soft", height=40, radius=12)
        self.about_full.pack(side="left")
        Button(buttons, "닫기", win.destroy, "white", height=40, radius=12, outline=LINE).pack(side="right")
        show(NOTICE)
        self.about_window = win

    # ---------------------------------------------------------------- 새 버전 확인

    def check_for_update(self, quiet: bool = False) -> None:
        """GitHub 의 최신 릴리스 번호를 확인한다 (창이 멈추지 않도록 따로 돌린다)."""
        from . import updates

        if not quiet:
            self.show_toast("새 버전을 확인하고 있어요")
        threading.Thread(target=lambda: self.msgs.put(("update", quiet, *updates.check())), daemon=True).start()

    def _on_update_result(self, quiet: bool, status: str, release, reason: str) -> None:
        if status == "new":
            from . import updates

            self._release = release
            action = "눌러서 업데이트" if (release.can_self_update and updates.current_exe()) else "눌러서 받기"
            self.update_note.configure(text=f"새 버전 v{release.version}이 나왔어요. {action}")
            self.update_note.pack(fill="x", pady=(0, px(10)), before=self.btn_add)
            if not quiet:
                self.show_toast(f"새 버전 v{release.version}이 있어요")
        elif status == "latest":
            if not quiet:
                self.show_toast(f"지금이 최신 버전이에요 (v{__version__})")
        elif not quiet:
            self.show_toast("새 버전을 확인하지 못했어요. 인터넷 연결을 확인해 주세요")
            self._write(f"새 버전 확인 실패: {reason}")
        if getattr(self, "about_version", None) is not None and self.about_version.winfo_exists():
            text = {"new": f"지금 버전 v{__version__}, 새 버전 v{release.version if release else ''}",
                    "latest": f"지금 버전 v{__version__}, 최신이에요",
                    "error": f"지금 버전 v{__version__}, 확인하지 못했어요"}[status]
            self.about_version.configure(text=text)

    def _cleanup_old_exe(self) -> None:
        from . import updates

        if updates.cleanup_old():
            self.msgs.put(("upd_note", "지난 업데이트에서 남은 이전 파일을 정리했어요."))

    def _update_clicked(self) -> None:
        """새 버전 알림을 눌렀을 때: exe 로 실행 중이면 프로그램 안에서 업데이트, 아니면 릴리스 페이지."""
        from . import updates

        release, exe = self._release, updates.current_exe()
        if release is None or self._updating:
            return
        if not (release.can_self_update and exe):
            self._open_release()
            return
        if self.busy:
            self.show_toast("가리는 동안에는 업데이트할 수 없어요")
            return
        if not messagebox.askyesno(
                "업데이트",
                f"v{__version__}에서 v{release.version}으로 업데이트할까요?\n\n"
                "새 버전을 내려받아 원본과 같은지(체크섬) 확인한 뒤 프로그램을 다시 시작해요. "
                "넣어 둔 파일 목록은 다시 넣어야 해요.", parent=self.master):
            return
        self._updating = True
        self.update_note.configure(text="업데이트를 내려받는 중… 0%")

        def work():
            try:
                path = updates.download(release, exe.parent,
                                        progress=lambda f: self.msgs.put(("upd_progress", f)))
                self.msgs.put(("upd_ready", path))
            except updates.UpdateError as exc:
                self.msgs.put(("upd_failed", str(exc)))
            except Exception as exc:
                self.msgs.put(("upd_failed", f"내려받지 못했어요 ({exc})"))

        threading.Thread(target=work, daemon=True).start()

    def _install_update(self, path) -> None:
        from . import updates

        save_settings(self._settings())
        workers.shutdown()
        try:
            updates.install(path, updates.current_exe())
        except updates.UpdateError as exc:
            self._update_failed(str(exc))
            return
        self.master.destroy()          # 새 버전이 이미 실행됨

    def _update_failed(self, message: str) -> None:
        self._updating = False
        self._write(f"업데이트 실패: {message}")
        self.show_toast("업데이트하지 못했어요. 처리 기록을 확인해 주세요")
        if self._release is not None:
            self.update_note.configure(text=f"새 버전 v{self._release.version}을 직접 받으려면 누르세요")
            self._release.assets = {}      # 다음에 누르면 릴리스 페이지를 연다

    def _open_release(self) -> None:
        if self._release is None:
            return
        import webbrowser

        webbrowser.open(self._release.url)

    def _open(self, path: Path) -> None:
        try:
            if hasattr(os, "startfile"):
                os.startfile(str(path))  # Windows
            else:
                import subprocess

                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
        except OSError as exc:
            self.show_toast(f"열 수 없어요: {exc}")

    def open_out_dir(self) -> None:
        if self.last_out_dir:
            self._open(self.last_out_dir)

    # ---------------------------------------------------------------- 검사

    @staticmethod
    def _split(text: str) -> list[str]:
        return [w.strip() for w in text.replace("\n", ",").split(",") if w.strip()]

    # ---------------------------------------------------------------- 설정·처리 대장

    def _load_settings(self) -> None:
        data = load_settings()
        kinds = data.get("kinds")
        if isinstance(kinds, dict):
            for kind, var in self.kind_vars.items():
                if kind in kinds:
                    var.set(bool(kinds[kind]))
        for name in ("keywords", "exceptions", "out_dir"):
            if isinstance(data.get(name), str):
                getattr(self, name).set(data[name])
        for name in ("partial", "clear_meta", "ocr", "check_updates"):
            if isinstance(data.get(name), bool):
                getattr(self, name).set(data[name])

    def _settings(self) -> dict:
        return {
            "kinds": {k: v.get() for k, v in self.kind_vars.items()},
            "keywords": self.keywords.get(), "exceptions": self.exceptions.get(), "out_dir": self.out_dir.get(),
            "partial": self.partial.get(), "clear_meta": self.clear_meta.get(), "ocr": self.ocr.get(),
            "check_updates": self.check_updates.get(),
        }

    def _schedule_save(self) -> None:
        if self._save_after:
            self.after_cancel(self._save_after)
        self._save_after = self.after(800, lambda: save_settings(self._settings()))

    def _on_close(self) -> None:
        was_busy = self.busy
        if was_busy and not messagebox.askyesno(
                "가리는 중",
                "아직 파일을 가리는 중이에요.\n\n지금 닫으면 작업을 멈추고, 다 만들지 못한 결과 파일은 지워요. "
                "닫을까요?", icon="warning", default="no", parent=self.master):
            return
        self._closing = True
        self._cancel.set()
        save_settings(self._settings())
        workers.terminate()                    # 돌고 있는 검사·마스킹 프로세스도 멈춘다
        if was_busy:
            self._drain_pending()              # 이미 끝난 파일의 결과는 대장에 남긴다
            self._remove_partial_outputs()
        self.master.destroy()

    def _drain_pending(self) -> None:
        while True:
            try:
                msg = self.msgs.get_nowait()
            except queue.Empty:
                return
            try:
                self._handle_msg(msg)
            except Exception:
                traceback.print_exc()

    def _remove_partial_outputs(self) -> list[Path]:
        """마스킹을 끝내지 못한 파일의 결과 파일을 지운다. 이번 작업이 건드리지 않은 예전 결과는 남긴다."""
        removed = []
        for src, dst in self._outputs.items():
            if self.info.get(src, {}).get("state") == "masked":
                continue
            try:
                now = dst.stat().st_mtime_ns
            except OSError:
                continue
            if now == self._outputs_before.get(dst):
                continue
            try:
                dst.unlink()
                removed.append(dst)
            except OSError:
                pass
        return removed

    def _update_ledger_label(self) -> None:
        n = len(read_ledger())
        self.ledger_label.configure(text=f"처리 대장에 {n}건이 기록돼 있어요. 파일 이름과 건수만 남기고 개인정보 원문은 남기지 않아요."
                                    if n else "마스킹하면 처리 대장에 파일 이름과 건수가 자동으로 기록돼요")

    def export_ledger(self) -> None:
        if not read_ledger():
            self.show_toast("아직 기록이 없어요")
            return
        from datetime import date

        path = filedialog.asksaveasfilename(
            title="처리 대장 저장", defaultextension=".xlsx", filetypes=[("엑셀", "*.xlsx")],
            initialfile=f"개인정보_마스킹_처리대장_{date.today():%Y%m%d}.xlsx")
        if not path:
            return
        try:
            n = export_ledger(path)
        except PermissionError:
            messagebox.showerror("처리 대장 저장", "파일을 저장하지 못했어요. 엑셀에서 파일을 닫고 다시 시도하세요.",
                                 parent=self.master)
            return
        except Exception as exc:
            messagebox.showerror("처리 대장 저장", f"파일을 저장하지 못했어요.\n\n{exc}", parent=self.master)
            return
        self.show_toast(f"처리 대장 {n}건을 저장했어요")

    def options(self) -> MaskOptions:
        return MaskOptions(
            kinds=[k for k, v in self.kind_vars.items() if v.get()],
            keywords=self._split(self.keywords.get()),
            exceptions=self._split(self.exceptions.get()),
            partial=self.partial.get(),
            clear_metadata=self.clear_meta.get(),
            ocr=self.ocr.get(),
        )

    def _queue_scan(self, path: Path, opts: MaskOptions) -> None:
        info = self.info.setdefault(path, {})
        info.pop("scan", None)
        old = info.pop("future", None)
        if old is not None:
            old.cancel()                      # 옵션이 바뀌어 필요 없어진 검사는 취소
        if not list(opts.kinds) and not opts.keywords:
            info["state"] = "idle"
            return
        info["state"] = "queued"
        password = info.get("password")
        pool = workers.get_pool()
        if pool is None:
            self.scan_jobs.put((self.scan_gen, path, opts, password))
            return
        gen = self.scan_gen
        try:
            future = pool.submit(scan_file, path, opts, password)
        except Exception:
            workers.reset_pool()
            self.scan_jobs.put((gen, path, opts, password))
            return
        info["future"] = future
        info["state"] = "scanning"

        def done(f, gen=gen, path=path):
            if f.cancelled():
                return
            try:
                self.msgs.put(("scan", gen, path, f.result(), None))
            except BrokenProcessPool:
                workers.reset_pool()
                self.scan_jobs.put((gen, path, opts, password))     # 한 스레드 처리로 다시
            except Exception as exc:
                self.msgs.put(("scan", gen, path, None, str(exc) or type(exc).__name__))

        future.add_done_callback(done)

    def _schedule_rescan(self) -> None:
        if self.busy:
            return
        if self._rescan_after:
            self.after_cancel(self._rescan_after)
        self._rescan_after = self.after(700, self.rescan)

    def rescan(self, *, include_pending=False) -> None:
        self._rescan_after = None
        self.scan_gen += 1
        opts = self.options()
        for path in self.files:
            state = self.info.get(path, {}).get("state")
            if state == "masking" or (state == "awaiting_review" and not include_pending):
                continue
            self._queue_scan(path, opts)
        self.refresh()

    def _scan_worker(self) -> None:
        while True:
            gen, path, opts, password = self.scan_jobs.get()
            if gen != self.scan_gen:
                continue
            self.msgs.put(("scan_start", gen, path, None, None))
            try:
                self.msgs.put(("scan", gen, path, scan_file(path, opts, password), None))
            except Exception as exc:  # 한 파일이 실패해도 나머지는 계속
                self.msgs.put(("scan", gen, path, None, str(exc) or type(exc).__name__))

    def _ask_password(self, path: Path) -> None:
        """암호가 걸린 PDF 의 암호를 받아 다시 검사한다. 암호는 이 창을 닫으면 잊는다."""
        from tkinter import simpledialog

        if self.busy or path not in self.files:
            return
        password = simpledialog.askstring("암호 넣기", f"{path.name}\n\n이 PDF를 여는 암호를 넣어 주세요.",
                                          show="*", parent=self.master)
        if not password:
            return
        self.info.setdefault(path, {})["password"] = password
        self._page_cache.clear()
        self._queue_scan(path, self.options())
        self.refresh([path])

    def _cancel_scans(self) -> None:
        """아직 시작하지 않은 검사는 취소한다 (마스킹이 검사 뒤에 줄 서서 기다리지 않게)."""
        if self._rescan_after:
            self.after_cancel(self._rescan_after)
            self._rescan_after = None
        for path in self.files:
            future = self.info.get(path, {}).get("future")
            if future is not None and future.cancel():
                self.info[path].pop("future", None)
        while True:
            try:
                self.scan_jobs.get_nowait()
            except queue.Empty:
                break

    # ---------------------------------------------------------------- 마스킹

    def start(self, dry: bool = False) -> None:
        if dry:
            self.rescan(include_pending=True)
            return
        if self.busy:
            return
        if not self.files:
            self.show_toast("먼저 파일을 넣어 주세요")
            return
        opts = self.options()
        if not list(opts.kinds) and not opts.keywords:
            self.show_toast("가릴 항목을 하나 이상 골라 주세요")
            return
        files = list(self.files)
        out_dir = self.out_dir.get().strip() or None
        # 결과 파일 이름을 먼저 모두 정한다. 다른 폴더의 같은 이름 파일이 서로 덮어쓰지 않게 번호를 붙인다.
        outputs = workers.plan_outputs(files, out_dir)
        self._cancel_scans()
        self._cancel = threading.Event()
        self._outputs = outputs
        self._outputs_before = {}
        for dst in outputs.values():
            try:
                self._outputs_before[dst] = dst.stat().st_mtime_ns
            except OSError:
                self._outputs_before[dst] = None
        overrides = {f: self.info.get(f, {}).get("overrides") for f in files}
        passwords = {f: self.info.get(f, {}).get("password") for f in files}
        self.busy = True
        self._set_locked(True)
        self.last_outputs = []
        self._render_done()
        self.btn_run.config_button(text=f"가리는 중… 0/{len(files)}", enabled=False)
        self._draw_progress(0, len(files))
        self._write("─" * 40 + "\n[마스킹 실행]")
        for src, dst in outputs.items():
            if dst != default_output_path(src, out_dir):
                self._write(f"{src.name}: 같은 이름의 결과 파일과 겹쳐 '{dst.name}'(으)로 저장해요")
        threading.Thread(target=self._mask_worker, args=(files, opts, outputs, overrides, passwords, self._cancel),
                         daemon=True).start()

    def _mask_worker(self, files, opts, outputs, overrides, passwords, cancel) -> None:
        total = 0
        try:
            total = workers.mask_files(files, outputs, opts, overrides=overrides, passwords=passwords,
                                       report=lambda kind, src, value: self.msgs.put((kind, src, value)),
                                       cancel=cancel, pool=workers.get_pool())
        except Exception as exc:          # 예상하지 못한 오류여도 창이 '가리는 중'에 멈춰 있지 않게
            self.msgs.put(("upd_note", f"마스킹 중 오류: {exc or type(exc).__name__}"))
        finally:
            if not cancel.is_set():
                self.msgs.put(("done", total, len(files)))

    def _drain(self) -> None:
        """작업 스레드·프로세스가 보낸 소식을 화면에 반영한다. 한 소식에서 오류가 나도 계속 돈다."""
        changed: set = set()
        try:
            for _ in range(1000):          # 한 번에 너무 오래 붙잡지 않게
                try:
                    msg = self.msgs.get_nowait()
                except queue.Empty:
                    break
                try:
                    changed |= self._handle_msg(msg)
                except Exception:
                    traceback.print_exc()
                    try:
                        self._write(f"화면을 고치다 오류가 났어요 ({msg[0]}). 작업은 계속해요.")
                    except Exception:
                        pass
            if changed and not self._closing:
                self.refresh(changed)
        except Exception:
            traceback.print_exc()
        finally:
            if not self._closing:
                self.after(100, self._drain)

    def _handle_msg(self, msg) -> set:
        """소식 하나를 처리하고, 다시 그려야 할 파일들을 돌려준다."""
        changed: set = set()
        kind = msg[0]
        if kind in ("scan_start", "scan"):
            _, gen, path, result, error = msg
            if gen != self.scan_gen or path not in self.info:
                return changed
            info = self.info[path]
            if info.get("state") in ("masking", "masked", "mask_error"):
                # 마스킹을 시작한 뒤 늦게 온 검사 결과: 마스킹 상태는 그대로 두고 결과만 받아 둔다
                if kind == "scan" and not error:
                    info["scan"] = result
                    changed.add(path)
                return changed
            if kind == "scan_start":
                info["state"] = "scanning"
            elif error:
                info.update(state="error", error=error,
                            locked="암호" in error and workers.needs_password(path))
            else:
                info.update(state="scanned", scan=result, locked=False)
            changed.add(path)
        elif kind == "mask_start":
            if msg[1] in self.info:
                self.info[msg[1]]["state"] = "masking"
            changed.add(msg[1])
        elif kind == "masked":
            _, path, result = msg
            self.info.setdefault(path, {}).update(state="masked", mask=result, mask_error=None)
            self.last_outputs.append(result.output)
            self.last_out_dir = result.output.parent
            self._write(result.summary() + f"\n  → {result.output}")
            append_ledger(result)
            self._update_ledger_label()
            self._progress_step()
            changed.add(path)
        elif kind == "mask_error":
            _, path, error = msg
            self.info.setdefault(path, {}).update(state="mask_error", mask_error=error, mask=None)
            self._write(f"{Path(path).name}: 실패 — {error}")
            self._progress_step()
            changed.add(path)
        elif kind == "update":
            self._on_update_result(*msg[1:])
        elif kind == "upd_progress":
            self.update_note.configure(text=f"업데이트를 내려받는 중… {int(msg[1] * 100)}%")
        elif kind == "upd_ready":
            self.update_note.configure(text="확인 완료. 다시 시작하는 중…")
            self.after(200, lambda p=msg[1]: self._install_update(p))
        elif kind == "upd_failed":
            self._update_failed(msg[1])
        elif kind == "upd_note":
            self._write(msg[1])
        elif kind == "done":
            _, total, count = msg
            if self._closing:
                return changed
            self.busy = False
            self._set_locked(False)
            self.progress.pack_forget()
            self._write(f"완료: 총 {total}건 마스킹")
            self._write("※ 자동 탐지는 완벽하지 않습니다. 배포 전 결과 파일을 직접 확인하세요.")
            self._render_done()
            ok = len(self.last_outputs)
            self.show_toast(f"파일 {ok}개를 저장했어요" if ok == count else f"{count}개 중 {ok}개를 저장했어요")
            changed.add(self.selected)        # 잠금이 풀린 단추 등 (고른 파일 결과 칸도 한 번 맞춘다)
        return changed

    def _progress_step(self) -> None:
        done = sum(1 for p in self.files if self.info.get(p, {}).get("state") in ("masked", "mask_error"))
        self.btn_run.config_button(text=f"가리는 중… {done}/{len(self.files)}")
        self._draw_progress(done, len(self.files))

    def _write(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")


def make_root() -> tk.Tk:
    """끌어다 놓기를 쓸 수 있으면 그 기능이 들어간 창을, 아니면 기본 창을 만든다."""
    if sys.platform == "win32":
        try:  # 고해상도 화면에서 글자가 흐려지지 않도록
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    try:
        from tkinterdnd2 import TkinterDnD

        return TkinterDnD.Tk()
    except Exception:
        return tk.Tk()


def run(open_paths=None, *, open_error=False) -> None:
    root = make_root()
    app = App(root)
    if open_paths:
        app._add(open_paths, scan=False)
    elif open_error:
        root.after_idle(lambda: app.show_toast("선택한 파일을 가져오지 못했어요. 파일 추가로 다시 선택하세요."))
    root.mainloop()
    workers.terminate()


if __name__ == "__main__":
    run()
