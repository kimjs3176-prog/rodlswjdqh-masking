# SPDX-License-Identifier: AGPL-3.0-or-later
"""새 버전 확인.

GitHub 의 최신 릴리스 정보(버전 번호와 주소)만 읽는다. 문서나 개인정보는 보내지 않는다.
사용자가 '새 버전 확인'을 누르거나, 설정에서 '켤 때 확인'을 켠 경우에만 인터넷에 접속한다.
내려받기와 교체는 하지 않고 릴리스 페이지를 열어 준다 (서명되지 않은 exe 를 몰래 바꾸지 않기 위해).
"""

from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass

from . import __version__
from .about import REPO_URL

API_URL = REPO_URL.replace("https://github.com/", "https://api.github.com/repos/") + "/releases/latest"


@dataclass
class Release:
    version: str
    url: str
    notes: str = ""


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
    return Release(version=tag.lstrip("vV"), url=data.get("html_url") or f"{REPO_URL}/releases/latest",
                   notes=(data.get("body") or "")[:2000])


def check() -> tuple[str, Release | None, str]:
    """('new', 릴리스, '') / ('latest', 릴리스, '') / ('error', None, 이유)."""
    try:
        release = latest_release()
    except Exception as exc:   # 인터넷이 막힌 기관 PC 등
        reason = getattr(exc, "reason", None) or exc
        return "error", None, str(reason) or type(exc).__name__
    return ("new" if is_newer(release.version) else "latest"), release, ""
