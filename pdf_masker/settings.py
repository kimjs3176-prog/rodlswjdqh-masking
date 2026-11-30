# SPDX-License-Identifier: AGPL-3.0-or-later
"""설정 기억과 처리 대장.

둘 다 이 컴퓨터의 사용자 폴더에만 저장한다 (Windows: %APPDATA%\\PDF-Masker).
처리 대장에는 원문 개인정보를 남기지 않고 파일 이름·건수만 적는다.
"""

from __future__ import annotations

import getpass
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from .patterns import CUSTOM_KIND, CUSTOM_LABEL, KINDS

LEDGER_COLUMNS = ["처리 일시", "처리자", "원본 파일", "결과 파일", "분량", "가린 건수", "항목별 건수", "남은 건수", "알림"]


def config_dir() -> Path:
    """설정 폴더. 시험할 때는 PDF_MASKER_HOME 으로 바꿀 수 있다."""
    if os.environ.get("PDF_MASKER_HOME"):
        return Path(os.environ["PDF_MASKER_HOME"])
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "PDF-Masker"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "pdf-masker"


def _settings_path() -> Path:
    return config_dir() / "settings.json"


def _ledger_path() -> Path:
    return config_dir() / "ledger.jsonl"


def load_settings() -> dict:
    try:
        data = json.loads(_settings_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data: dict) -> None:
    path = _settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass  # 설정을 못 남겨도 프로그램은 계속 쓴다


def _user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return ""


def append_ledger(result) -> None:
    """마스킹 결과 한 건을 처리 대장에 덧붙인다."""
    counts = {
        KINDS.get(kind, CUSTOM_LABEL if kind == CUSTOM_KIND else kind): n
        for kind, n in result.counts.items()
    }
    row = {
        "처리 일시": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "처리자": _user(),
        "원본 파일": str(result.source),
        "결과 파일": str(result.output or ""),
        "분량": f"{result.pages}{result.unit}",
        "가린 건수": len(result.findings),
        "항목별 건수": ", ".join(f"{k} {v}" for k, v in counts.items()),
        "남은 건수": result.remaining,
        "알림": " / ".join(result.notes),
    }
    path = _ledger_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def read_ledger() -> list[dict]:
    try:
        lines = _ledger_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def export_ledger(dst: str | Path) -> int:
    """처리 대장을 엑셀 파일로 저장하고 줄 수를 돌려준다."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    rows = read_ledger()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "처리 대장"
    ws.append(LEDGER_COLUMNS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E8F3FF")
    for row in rows:
        ws.append([row.get(c, "") for c in LEDGER_COLUMNS])
    for col, width in zip("ABCDEFGHI", (20, 12, 50, 50, 10, 10, 40, 10, 40)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    wb.save(dst)
    return len(rows)
