# SPDX-License-Identifier: AGPL-3.0-or-later
"""문서 도구: 여러 파일을 차례로 처리하는 일(용량 줄이기 등)을 뒤에서 돌리고, 화면이 진행 상황을 받아 간다.

한 번에 하나의 일만 돈다. 화면은 start 로 일을 맡기고 poll 로 파일마다의 상태를 받아 가며,
stop 으로 멈춘다. 멈추면 처리 중이던 파일은 원본을 그대로 두고 결과 파일을 만들지 않는다.
"""

from __future__ import annotations

import os
import secrets
import threading
from pathlib import Path
from typing import Callable

from . import shrink

MAX_FILES = 2000


def list_folder(path: str, exts: tuple[str, ...], recursive: bool = False) -> list[dict]:
    """폴더 안에서 확장자가 맞는 파일 (숨김·임시 파일 제외)."""
    found: list[dict] = []
    stack = [path]
    while stack and len(found) < MAX_FILES:
        folder = stack.pop()
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name.casefold())
        except OSError:
            continue
        subdirs = []
        for entry in entries:
            name = entry.name
            if name.startswith((".", "~$")):
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    subdirs.append(entry.path)
                elif entry.is_file() and name.lower().endswith(exts):
                    found.append(file_info(entry.path, entry.stat()))
            except OSError:
                continue
        if recursive:
            stack.extend(reversed(subdirs))
    return found[:MAX_FILES]


def file_info(path: str, st: os.stat_result | None = None) -> dict:
    st = st or os.stat(path)
    return {"path": path, "name": os.path.basename(path), "folder": os.path.dirname(path), "size": st.st_size, "mtime": st.st_mtime}


def _shrink(path: str, options: dict, progress: Callable[[int, str], None], cancel: threading.Event) -> dict:
    target = options.get("target_mb")
    result = shrink.shrink_hwpx(path, preset=str(options.get("preset") or "standard"),
                                target_mb=float(target) if target else None,
                                skip_small=bool(options.get("skip_small", True)), progress=progress, cancel=cancel)
    return shrink.as_dict(result)


TOOLS: dict[str, tuple[tuple[str, ...], Callable]] = {
    "shrink": ((".hwpx",), _shrink),
}


class Jobs:
    def __init__(self):
        self.job: dict | None = None
        self.lock = threading.Lock()

    def start(self, tool: str, paths: list[str], options: dict) -> dict:
        if tool not in TOOLS:
            raise ValueError("없는 기능입니다.")
        exts, run = TOOLS[tool]
        paths = [p for p in dict.fromkeys(str(p) for p in paths) if p]
        if not paths:
            raise ValueError("처리할 파일을 먼저 넣어 주세요.")
        with self.lock:
            if self.job and not self.job["done"]:
                raise ValueError("다른 작업이 아직 진행 중입니다. 끝난 뒤 다시 해 주세요.")
            items = [{"path": p, "name": os.path.basename(p), "status": "대기", "pct": 0, "message": "", "result": None, "error": ""}
                     for p in paths]
            job = self.job = {"id": secrets.token_hex(6), "tool": tool, "items": items, "done": False, "stopped": False,
                              "cancel": threading.Event()}

        def work():
            try:
                for item in items:
                    if job["cancel"].is_set():
                        item["status"] = "취소됨"
                        continue
                    item["status"] = "처리 중"

                    def progress(pct: int, message: str, _item=item) -> None:
                        _item["pct"], _item["message"] = pct, message

                    try:
                        if not item["path"].lower().endswith(exts):
                            raise ValueError("이 기능에서 다룰 수 없는 파일입니다.")
                        item["result"] = run(item["path"], options, progress, job["cancel"])
                        item["status"], item["pct"] = "완료", 100
                    except shrink.Cancelled:
                        item["status"], item["message"] = "취소됨", "멈췄습니다. 원본은 그대로입니다."
                    except ValueError as e:
                        item["status"], item["error"] = "오류", str(e)
                    except Exception as e:      # noqa: BLE001 — 한 파일이 실패해도 나머지는 계속한다
                        item["status"], item["error"] = "오류", f"처리하지 못했습니다. ({type(e).__name__}: {e})"
            finally:
                job["stopped"] = job["cancel"].is_set()
                job["done"] = True

        threading.Thread(target=work, daemon=True).start()
        return {"job": job["id"]}

    def poll(self, job_id: str) -> dict:
        job = self.job
        if not job or job["id"] != job_id:
            return {"stale": True, "done": True, "items": []}
        done = job["done"]
        return {"done": done, "stopped": job["stopped"],
                "items": [{k: v for k, v in item.items()} for item in job["items"]]}

    def stop(self) -> None:
        if self.job:
            self.job["cancel"].set()

    def busy(self) -> bool:
        return bool(self.job and not self.job["done"])


def locate(index, folders: list[str], files: list[dict], wait: float = 5.0) -> list[str | None]:
    """창에 끌어다 놓은 파일의 위치를 찾는다.

    브라우저 창은 놓은 파일의 경로를 알려 주지 않는다. 그래서 파일 찾기 색인에서 이름·크기·고친 때가
    같은 파일을 찾는다. 하나로 정해지지 않으면 None.
    """
    if folders:
        index.ensure(folders)
        index.wait(wait)
    entries, dirs = index.entries, index.dirs
    by_name: dict[str, list[tuple]] = {}
    wanted = {str(f.get("name", "")) for f in files}
    for e in entries:
        if e[1] in wanted:
            by_name.setdefault(e[1], []).append(e)
    out: list[str | None] = []
    for f in files:
        size, mtime = int(f.get("size") or -1), float(f.get("mtime") or 0) / 1000     # 화면은 밀리초로 보낸다
        same = [e for e in by_name.get(str(f.get("name", "")), []) if e[3] == size]
        if mtime:                               # 이름·크기가 같은 다른 사본을 잘못 고르지 않게 고친 때까지 맞춘다
            same = [e for e in same if abs(e[4] - mtime) < 2.5]
        path = os.path.join(dirs[same[0][2]], same[0][1]) if len(same) == 1 else None
        out.append(path if path and Path(path).is_file() else None)
    return out
