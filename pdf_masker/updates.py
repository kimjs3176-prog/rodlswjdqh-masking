# SPDX-License-Identifier: AGPL-3.0-or-later
"""새 버전 확인.

GitHub 의 최신 릴리스 정보(버전 번호와 주소)만 읽는다. 문서나 개인정보는 보내지 않는다.
사용자가 '새 버전 확인'을 누르거나, 설정에서 '켤 때 확인'을 켠 경우에만 인터넷에 접속한다.
업데이트는 사용자가 확인했을 때만 한다. 새 exe 를 내려받아 릴리스의 SHA256SUMS.txt 와 해시가 같은지
확인한 뒤, 실행 중인 exe 를 '.old' 로 이름을 바꾸고 새 exe 를 그 자리에 놓은 다음 다시 시작한다.
(Windows 는 실행 중인 exe 를 덮어쓰지는 못하지만 이름은 바꿀 수 있다.) 어느 단계든 실패하면 원래대로 되돌린다.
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
from .about import REPO_URL

API_URL = REPO_URL.replace("https://github.com/", "https://api.github.com/repos/") + "/releases/latest"


@dataclass
class Release:
    version: str
    url: str
    notes: str = ""
    assets: dict = field(default_factory=dict)   # 파일 이름 → 내려받기 주소

    @property
    def can_self_update(self) -> bool:
        return EXE_NAME in self.assets and SUMS_NAME in self.assets


EXE_NAME = "PDF-Masker.exe"
SUMS_NAME = "SHA256SUMS.txt"
CHUNK = 1 << 16


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.14.1' → (1, 14, 1). 숫자가 아닌 부분은 버린다."""
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3]) or (0,)


def is_newer(candidate: str, current: str = __version__) -> bool:
    return parse_version(candidate) > parse_version(current)


def latest_release(timeout: float = 6.0) -> Release:
    """GitHub 의 최신 릴리스. 실패하면 OSError·ValueError 를 그대로 올린다."""
    request = urllib.request.Request(API_URL, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"PDF-Masker/{__version__}",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    tag = data.get("tag_name") or ""
    if not tag:
        raise ValueError("릴리스 정보에 버전 번호가 없습니다.")
    assets = {a.get("name"): a.get("browser_download_url") for a in data.get("assets") or []
              if a.get("name") and a.get("browser_download_url")}
    return Release(version=tag.lstrip("vV"), url=data.get("html_url") or f"{REPO_URL}/releases/latest",
                   notes=(data.get("body") or "")[:2000], assets=assets)


def check() -> tuple[str, Release | None, str]:
    """('new', 릴리스, '') / ('latest', 릴리스, '') / ('error', None, 이유)."""
    try:
        release = latest_release()
    except Exception as exc:   # 인터넷이 막힌 기관 PC 등
        reason = getattr(exc, "reason", None) or exc
        return "error", None, str(reason) or type(exc).__name__
    return ("new" if is_newer(release.version) else "latest"), release, ""


# ---------------------------------------------------------------- 프로그램 안에서 업데이트


class UpdateError(Exception):
    """업데이트할 수 없음. 메시지는 사용자에게 그대로 보여 준다."""


def current_exe() -> Path | None:
    """exe 로 실행 중이면 그 exe 경로, 파이썬으로 실행 중이면 None (이때는 업데이트하지 않는다)."""
    return Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None


def _open(url: str, timeout: float):
    request = urllib.request.Request(url, headers={"User-Agent": f"PDF-Masker/{__version__}"})
    return urllib.request.urlopen(request, timeout=timeout)


def expected_hash(sums_url: str, timeout: float = 15.0) -> str:
    with _open(sums_url, timeout) as response:
        text = response.read(64 * 1024).decode("utf-8", "replace")
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == EXE_NAME and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            return parts[0].lower()
    raise UpdateError("릴리스의 체크섬 파일에서 exe 의 해시를 찾지 못했어요.")


def download(release: Release, folder: Path, progress=None, timeout: float = 30.0) -> Path:
    """새 exe 를 folder 에 내려받고 해시를 확인한다. 맞지 않으면 지우고 UpdateError."""
    if not release.can_self_update:
        raise UpdateError("이 릴리스에는 자동 업데이트에 필요한 파일이 없어요.")
    want = expected_hash(release.assets[SUMS_NAME])
    target = folder / f"{Path(EXE_NAME).stem}.new.exe"
    digest = hashlib.sha256()
    try:
        with _open(release.assets[EXE_NAME], timeout) as response, open(target, "wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while chunk := response.read(CHUNK):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done / total)
    except PermissionError:
        target.unlink(missing_ok=True)
        raise UpdateError("프로그램이 있는 폴더에 쓸 수 없어요. 새 버전을 직접 내려받아 주세요.") from None
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    if digest.hexdigest() != want:
        target.unlink(missing_ok=True)
        raise UpdateError("내려받은 파일이 릴리스의 체크섬과 달라요. 업데이트하지 않았어요.")
    return target


def old_path(exe: Path) -> Path:
    return exe.with_name(f"{exe.stem}.old.exe")


def install(new_exe: Path, exe: Path, launch: bool = True) -> None:
    """실행 중인 exe 를 .old 로 옮기고 새 exe 를 그 자리에 둔 뒤 (launch 면) 새 exe 를 실행한다."""
    old = old_path(exe)
    try:
        old.unlink(missing_ok=True)
    except OSError:
        pass
    try:
        os.replace(exe, old)
    except OSError as exc:
        new_exe.unlink(missing_ok=True)
        raise UpdateError(f"지금 프로그램 파일을 옮길 수 없어요 ({exc}).") from None
    try:
        os.replace(new_exe, exe)
    except OSError as exc:
        os.replace(old, exe)          # 되돌리기
        raise UpdateError(f"새 프로그램 파일을 놓을 수 없어 원래대로 되돌렸어요 ({exc}).") from None
    if launch:
        start(exe)


def start(exe: Path) -> None:
    """새 exe 를 지금 프로그램과 떨어진 프로세스로 켠다.

    PyInstaller 는 exe 가 켠 같은 exe 에 풀어 둔 임시 폴더(_MEI…)를 물려주는데, 이 프로그램이 끝나면 그 폴더가 지워진다.
    물려주는 표시를 떼어 새로 풀게 한다.
    """
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen([str(exe), "--clean"], cwd=str(exe.parent), env=env, close_fds=True, creationflags=flags)


def cleanup_old(exe: Path | None = None) -> bool:
    """지난 업데이트에서 남은 .old exe 를 지운다 (프로그램을 켤 때 부름)."""
    exe = exe or current_exe()
    if exe is None:
        return False
    old = old_path(exe)
    try:
        old.unlink()
        return True
    except OSError:
        return False
