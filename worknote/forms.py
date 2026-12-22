# SPDX-License-Identifier: AGPL-3.0-or-later
"""서식 보관함: 함께 넣어 둔 공공기관용 한글(hwpx) 서식을 찾고, 사본을 만들어 준다.

서식은 form_files 에 있다: forms.json(분류 group·출처 source·미리보기 previews) + .hwpx + previews/*.png.
보관함의 원본은 고치지 않고, 이미 있는 파일을 덮어쓰지 않는다. 서식 틀의 라이선스는 licenses/forms/ 에 있다.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from functools import lru_cache
from pathlib import Path

from . import filesearch

FILES = Path(__file__).parent / "form_files"
FOLDER_NAME = "서무비서 서식"
OLD_FOLDER_NAME = "업무수첩 서식"                     # 1.12.0 까지의 이름
LAW_SITE = "https://www.law.go.kr/"                  # 법령 별지 서식의 원문 (저작권법 제7조: 법령은 보호받지 않는 저작물)


@lru_cache(maxsize=1)
def catalog() -> tuple[dict, ...]:
    """보관함에 든 서식. name 은 확장자를 뗀 파일 이름."""
    items = json.loads((FILES / "forms.json").read_text(encoding="utf-8"))
    return tuple({**f, "name": Path(f["file"]).stem} for f in items)


def license_name(f: dict) -> str:
    """licenses/forms/ 의 라이선스 전문 파일 이름 (직접 만든 서식과 법령 별지 서식은 빈 글)."""
    name, url = f["source"]["name"], f["source"]["url"]
    return {"school-gongmun": "school-gongmun-plugin"}.get(name, name) if url and not url.startswith(LAW_SITE) else ""


def find(file: str) -> dict:
    """목록에 있는 서식만 내준다 (화면이 보낸 이름을 경로로 쓰지 않는다)."""
    for f in catalog():
        if f["file"] == file:
            return f
    raise KeyError(file)


def new_files(seen: str) -> list[str]:
    """업데이트로 새로 들어온 서식. seen 은 이미 본 서식 이름의 JSON 목록."""
    try:
        known = json.loads(seen)
    except ValueError:
        return []
    return [f["file"] for f in catalog() if f["file"] not in known] if isinstance(known, list) else []


def preview(file: str, page: int) -> bytes:
    pages = find(file)["previews"]
    if not 0 <= page < len(pages):
        raise ValueError("없는 쪽입니다.")
    return (FILES / pages[page]).read_bytes()


def default_folder() -> str:
    """사본을 둘 기본 자리: 문서 폴더(원드라이브로 옮겼으면 그쪽) 아래 '서무비서 서식'. 옛 이름의 폴더가 이미 있으면 그대로 쓴다."""
    folders = filesearch.default_folders()
    documents = [f for f in folders if Path(f).name in ("Documents", "문서")]
    base = Path((documents or folders)[-1])
    return str(base / (OLD_FOLDER_NAME if (base / OLD_FOLDER_NAME).is_dir() and not (base / FOLDER_NAME).exists() else FOLDER_NAME))


def safe_name(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", name)
    return re.sub(r"\.{2,}", "_", name).strip(" ._") or "이름없음"


def _copy_new(src: Path, dest: Path) -> bool:
    """다 옮겨 적은 임시 파일만 제 이름으로 바꾼다. 같은 이름이 이미 있으면 건드리지 않고 False."""
    if os.path.lexists(dest):
        return False
    staged = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=".worknote-", suffix=".tmp", delete=False) as temp:
            staged = Path(temp.name)
            with src.open("rb") as source:
                shutil.copyfileobj(source, temp)
        try:
            if os.name == "nt":
                staged.rename(dest)                 # 윈도의 rename 은 있는 파일을 덮어쓰지 않는다
            else:
                try:
                    os.link(staged, dest)
                except FileExistsError:
                    raise
                except OSError:                     # 링크를 못 만드는 드라이브(USB 등)
                    with open(dest, "xb") as out, staged.open("rb") as source:
                        shutil.copyfileobj(source, out)
        except FileExistsError:                     # 그 사이 다른 프로그램이 같은 이름을 만들었다
            return False
        return True
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def save_new(data: bytes, folder: str | Path, name: str) -> Path:
    """새로 만든 파일을 저장한다. 같은 이름이 있으면 번호를 붙인다."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem, dot, ext = safe_name(name).rpartition(".")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "new"
        src.write_bytes(data)
        n = 1
        while not _copy_new(src, dest := folder / f"{stem}{'' if n == 1 else f' ({n})'}{dot}{ext}"):
            n += 1
    return dest


def make_copy(file: str, folder: str | Path) -> Path:
    """서식 하나의 사본을 만든다. 같은 이름이 있으면 '이름 (2).hwpx' 처럼 번호를 붙인다."""
    f = find(file)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        dest = folder / (f["file"] if n == 1 else f"{f['name']} ({n}).hwpx")
        if _copy_new(FILES / f["file"], dest):
            return dest
        n += 1


def save_all(files: list[str], folder: str | Path) -> dict:
    """여러 서식을 분류별 폴더에 저장한다. 이미 있는 파일은 그대로 두고, 하나가 실패해도 나머지는 계속한다."""
    result: dict = {"saved": 0, "skipped": 0, "failed": []}
    for f in [find(name) for name in files]:
        dest = Path(folder) / safe_name(f["group"]) / f["file"]
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            result["saved" if _copy_new(FILES / f["file"], dest) else "skipped"] += 1
        except OSError:
            result["failed"].append(f["file"])
    return result
