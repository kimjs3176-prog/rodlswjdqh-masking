# SPDX-License-Identifier: AGPL-3.0-or-later
"""서무비서 새 버전 확인과 업데이트.

GitHub 릴리스 목록에서 서무비서 릴리스(worknote-v버전)의 버전 번호와 내려받을 주소만 읽는다.
문서나 자료는 보내지 않는다. 설정의 '켤 때 새 버전 확인'이 켜져 있거나 사용자가 '새 버전 확인'을 누를 때만 접속한다.

업데이트는 사용자가 눌렀을 때만 한다:
1. 새 WorkNote.exe 를 프로그램 옆에 내려받고, 릴리스의 WorkNote-SHA256SUMS.txt 와 해시가 같은지 확인한다.
2. 실행 중인 exe 를 WorkNote.old.exe 로 이름을 바꾸고 새 exe 를 그 자리에 놓는다.
   (Windows 는 실행 중인 exe 를 덮어쓰지는 못하지만 이름은 바꿀 수 있다.) 실패하면 원래대로 되돌린다.
3. 지금 프로그램이 자료를 닫고 잠금을 푼 뒤 새 exe 를 '--after-update' 로 실행한다.
   새 exe 는 잠금이 풀릴 때까지 기다렸다가 켜지고, 남은 WorkNote.old.exe 를 지운다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__

REPO = "kimjs3176-prog/rodlswjdqh-masking"
API_URL = f"https://api.github.com/repos/{REPO}/releases?per_page=40"
RELEASES_URL = f"https://github.com/{REPO}/releases"
TAG_PREFIX = "worknote-v"
EXE_NAME = "WorkNote.exe"
SUMS_NAME = "WorkNote-SHA256SUMS.txt"
CHUNK = 1 << 16
MAX_EXE_BYTES = 400 * 1024 * 1024
USER_AGENT = f"WorkNote/{__version__}"


class UpdateError(Exception):
    """업데이트할 수 없음. 메시지는 사용자에게 그대로 보여 준다."""


@dataclass
class Release:
    version: str
    url: str
    notes: str = ""
    assets: dict = field(default_factory=dict)      # 파일 이름 → 내려받기 주소

    @property
    def can_self_update(self) -> bool:
        return EXE_NAME in self.assets and SUMS_NAME in self.assets

    def as_dict(self) -> dict:
        return {"version": self.version, "url": self.url, "notes": self.notes, "can_self_update": self.can_self_update}


def parse_version(text: str) -> tuple[int, ...]:
    """'worknote-v1.5.0' → (1, 5, 0)."""
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3]) or (0,)


def is_newer(candidate: str, current: str = __version__) -> bool:
    return parse_version(candidate) > parse_version(current)


def _open(url: str, timeout: float):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(request, timeout=timeout)


def pick_latest(releases: list) -> Release | None:
    """릴리스 목록에서 가장 높은 서무비서 정식 릴리스 (PDF-Masker 릴리스·초안·시험판은 뺀다)."""
    best = None
    for data in releases if isinstance(releases, list) else []:
        tag = str(data.get("tag_name") or "")
        if not tag.startswith(TAG_PREFIX) or data.get("draft") or data.get("prerelease"):
            continue
        version = tag[len(TAG_PREFIX):]
        if best is None or parse_version(version) > parse_version(best.version):
            assets = {a.get("name"): a.get("browser_download_url") for a in data.get("assets") or []
                      if a.get("name") and str(a.get("browser_download_url") or "").startswith("https://github.com/")}
            best = Release(version=version, url=data.get("html_url") or f"{RELEASES_URL}/tag/{tag}",
                           notes=str(data.get("body") or "")[:3000], assets=assets)
    return best


def latest_release(timeout: float = 6.0) -> Release | None:
    """인터넷에서 가장 새 서무비서 릴리스. 접속하지 못하면 OSError·ValueError."""
    with _open(API_URL, timeout) as response:
        return pick_latest(json.loads(response.read(4 * 1024 * 1024)))


def check() -> tuple[dict, Release | None]:
    """(화면에 줄 결과, 새 버전 릴리스 또는 None). state 는 new(새 버전 있음)·latest(최신)·error(확인 못 함)."""
    try:
        release = latest_release()
    except Exception as exc:                # noqa: BLE001 — 인터넷이 막힌 기관 PC 등
        reason = getattr(exc, "reason", None) or exc
        return {"state": "error", "current": __version__, "error": str(reason) or type(exc).__name__}, None
    if release is None or not is_newer(release.version):
        return {"state": "latest", "current": __version__}, None
    return {"state": "new", "current": __version__, "release": release.as_dict(), "self_update": current_exe() is not None}, release


# ---------------------------------------------------------------- 프로그램 안에서 업데이트

def current_exe() -> Path | None:
    """exe 로 실행 중이면 그 exe 경로, 파이썬으로 실행 중이면 None (이때는 직접 업데이트하지 않는다)."""
    return Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None


def expected_hash(sums_url: str, timeout: float = 15.0) -> str:
    with _open(sums_url, timeout) as response:
        text = response.read(64 * 1024).decode("utf-8", "replace")
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == EXE_NAME and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            return parts[0].lower()
    raise UpdateError("릴리스의 체크섬 파일에서 프로그램의 해시를 찾지 못했습니다.")


def download(release: Release, folder: Path, progress=None, cancel=None, timeout: float = 30.0) -> Path:
    """새 exe 를 folder 에 내려받고 해시를 확인한다. 맞지 않거나 멈추면 지우고 UpdateError."""
    if not release.can_self_update:
        raise UpdateError("이 릴리스에는 자동 업데이트에 필요한 파일이 없습니다. 직접 내려받아 주세요.")
    want = expected_hash(release.assets[SUMS_NAME])
    target = folder / "WorkNote.new.exe"
    digest = hashlib.sha256()
    try:
        with _open(release.assets[EXE_NAME], timeout) as response, open(target, "wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while chunk := response.read(CHUNK):
                if cancel is not None and cancel.is_set():
                    raise UpdateError("업데이트를 멈췄습니다.")
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if done > MAX_EXE_BYTES:
                    raise UpdateError("내려받는 파일이 너무 큽니다. 업데이트하지 않았습니다.")
                if progress and total:
                    progress(done / total)
    except PermissionError:
        target.unlink(missing_ok=True)
        raise UpdateError("프로그램이 있는 폴더에 쓸 수 없습니다. 새 버전을 직접 내려받아 주세요.") from None
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    if digest.hexdigest() != want:
        target.unlink(missing_ok=True)
        raise UpdateError("내려받은 파일이 릴리스의 체크섬과 다릅니다. 업데이트하지 않았습니다.")
    return target


def old_path(exe: Path) -> Path:
    return exe.with_name(f"{exe.stem}.old.exe")


def install(new_exe: Path, exe: Path) -> None:
    """실행 중인 exe 를 .old 로 옮기고 새 exe 를 그 자리에 둔다. 새 exe 실행은 launch() 로 따로 한다."""
    old = old_path(exe)
    try:
        old.unlink(missing_ok=True)
    except OSError:
        pass
    try:
        os.replace(exe, old)
    except OSError as exc:
        new_exe.unlink(missing_ok=True)
        raise UpdateError(f"지금 프로그램 파일을 옮길 수 없습니다 ({exc}).") from None
    try:
        os.replace(new_exe, exe)
    except OSError as exc:
        os.replace(old, exe)                # 되돌리기
        raise UpdateError(f"새 프로그램 파일을 놓을 수 없어 원래대로 되돌렸습니다 ({exc}).") from None


def launch(exe: Path) -> None:
    """새 exe 를 지금 프로그램과 떨어진 프로세스로 실행한다 (지금 프로그램이 끝나도 살아 있게)."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    # 이 프로그램의 임시 폴더(_MEI…)는 끝나면서 지워지므로, PyInstaller 가 물려주는 표시를 떼고 새로 풀게 한다
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen([str(exe), "--after-update", "--clean"], cwd=str(exe.parent), env=env, close_fds=True, creationflags=flags)


def cleanup_old(exe: Path | None = None) -> bool:
    """지난 업데이트에서 남은 .old exe 를 지운다 (프로그램을 켤 때 부름)."""
    exe = exe or current_exe()
    if exe is None:
        return False
    try:
        old_path(exe).unlink()
        return True
    except OSError:
        return False
