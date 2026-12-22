# SPDX-License-Identifier: AGPL-3.0-or-later
"""자동 백업을 다른 곳(네트워크 드라이브·USB 등 사용자가 고른 폴더)에도 남긴다. 이 PC 가 고장 나도 자료를 되살릴 수 있게."""
from __future__ import annotations

import platform
import re
import shutil
from pathlib import Path

KEEP = 7


def _mine(name: str | None = None) -> str:
    """이 PC 의 백업 이름 앞부분. 여러 PC 가 같은 폴더를 써도 서로의 것을 덮거나 지우지 않는다."""
    return "worknote_" + (re.sub(r"[^0-9A-Za-z가-힣-]", "-", name or platform.node()) or "PC")


def copy_out(backups: Path, folder: str | Path, keep: int = KEEP) -> Path | None:
    """backups 의 가장 새 자동 백업을 folder 에 옮겨 적고, 오래된 것은 keep 개만 둔다. 백업이 아직 없으면 None. 못 쓰면 OSError."""
    folder = Path(folder)
    if not folder.is_dir():
        raise OSError("폴더를 찾을 수 없습니다. 네트워크 드라이브나 USB 가 연결되어 있는지 확인해 주세요.")
    newest = max(backups.glob("worknote_????????.db"), default=None, key=lambda p: p.name)
    if newest is None:
        return None
    target = folder / f"{_mine()}_{newest.stem[-8:]}.db"
    part = target.with_suffix(".part")
    try:
        shutil.copyfile(newest, part)               # 쓰다 끊겨도 앞의 백업이 망가지지 않게
        if part.stat().st_size != newest.stat().st_size:
            raise OSError("다 옮겨 적지 못했습니다. 빈 자리가 있는지 확인해 주세요.")
        part.replace(target)
    except OSError:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    for old in sorted(p for p in folder.glob(f"{_mine()}_????????.db") if p.stem[-8:].isdigit())[:-keep]:
        try:
            old.unlink()
        except OSError:
            pass
    return target


def reason(e: OSError) -> str:
    """화면에 보일 까닭."""
    if isinstance(e, PermissionError):
        return "이 폴더에 파일을 쓸 권한이 없습니다."
    if getattr(e, "errno", None) == 28 or getattr(e, "winerror", None) in (39, 112):
        return "빈 자리가 모자랍니다."
    return str(e) if e.errno is None and str(e) else "폴더에 연결하지 못했습니다."
