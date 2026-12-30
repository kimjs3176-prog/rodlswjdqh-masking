# SPDX-License-Identifier: AGPL-3.0-or-later
"""엑셀 메뉴의 파일 일: 열기, 원본에 저장(덮어쓰기 전 백업), 최근 파일, 갑자기 꺼질 때를 대비한 임시 보관.

엑셀 로컬 EXE 의 본체(electron/main.cjs)가 하던 일을 같은 약속으로 한다. 사본은 모두 자료 폴더의 excel 폴더에 둔다.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

READ = (".xlsx", ".xlsm", ".xls", ".xlsb", ".ods", ".csv", ".tsv", ".txt")
WRITE = (".xlsx", ".csv", ".zip")
MAX_BYTES = 300 * 1024 * 1024
KEEP = 40                                       # 백업은 이만큼까지
RECENT = 12
_ID = re.compile(r"[a-z0-9-]{1,60}")
_STAMP = re.compile(r"^(\d{8}-\d{6})_[0-9a-f]{4}_")
_DEFAULTS = {"recovery": True, "quiet": False, "keepDays": 0}


class ExcelError(Exception):
    """메시지는 사용자에게 그대로 보여 준다."""


def _say(e: OSError) -> ExcelError:
    if isinstance(e, FileNotFoundError):
        return ExcelError("파일을 찾을 수 없습니다.")
    if isinstance(e, PermissionError):
        return ExcelError("다른 프로그램(엑셀 등)에서 열려 있거나 읽기 전용인 파일입니다. 그 프로그램에서 닫은 뒤 다시 시도하세요.")
    if e.errno == 28:
        return ExcelError("디스크 공간이 부족합니다.")
    return ExcelError(f"파일을 다루지 못했습니다. {e.strerror or e}")


def _atomic(path: Path, data: bytes) -> None:
    """다 적은 임시 파일로 바꿔치기한다. 도중에 멈춰도 원래 파일은 온전하다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".worknote-", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            shutil.copymode(path, name)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _mtime(path: Path) -> float:
    return path.stat().st_mtime_ns / 1e6


def _key(path) -> str:
    return os.path.normcase(os.path.abspath(path))


class Desk:
    def __init__(self, home: Path):
        self.home, self.lock, self.backed = home, threading.RLock(), set()

    def _path(self, path: str, exts: tuple) -> Path:
        if not path or not os.path.isabs(path) or not path.lower().endswith(exts):
            raise ExcelError("엑셀에서 다룰 수 없는 파일입니다.")
        return Path(os.path.realpath(path))

    def _json(self, name: str, empty):
        try:
            got = json.loads((self.home / name).read_text("utf-8"))
        except (OSError, ValueError):
            return empty
        return got if isinstance(got, type(empty)) else empty

    def _put(self, name: str, value) -> None:
        _atomic(self.home / name, json.dumps(value, ensure_ascii=False).encode("utf-8"))

    # ------------------------------------------------------------ 파일

    def read(self, path: str) -> tuple[bytes, float, str]:
        real = self._path(path, READ)
        try:
            if real.stat().st_size > MAX_BYTES:
                raise ExcelError(f"{MAX_BYTES >> 20}MB 가 넘는 파일은 열 수 없습니다.")
            at = _mtime(real)
            data = real.read_bytes()
        except OSError as e:
            raise _say(e) from None
        self._remember(path)
        return data, at, os.path.basename(path)

    def save(self, path: str, data: bytes, mtime: float = 0, force: bool = False) -> dict:
        """mtime: 열었을 때의 시각. 그 뒤에 다른 곳에서 고쳤으면 쓰지 않고 changed 를 돌려준다."""
        real = self._path(path, WRITE)
        if not data:
            raise ExcelError("저장할 내용이 비어 있습니다.")
        with self.lock:
            try:
                if not force and mtime and real.exists() and abs(_mtime(real) - mtime) > 1:
                    return {"changed": True}
                if not real.parent.is_dir():
                    raise ExcelError("저장할 폴더를 찾을 수 없습니다.")
                self._backup(real)
                _atomic(real, data)
                at = _mtime(real)
            except OSError as e:
                raise _say(e) from None
        self._remember(path)
        return {"path": path, "name": os.path.basename(path), "mtime": at}

    def _backup(self, path: Path) -> None:
        """덮어쓰기 전의 원본을 남긴다. 켤 때마다 파일당 한 번. 남기지 못하면 덮어쓰지도 않는다."""
        if self.settings()["quiet"] or _key(path) in self.backed or not path.is_file():
            return
        folder = self.home / "backup"
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, folder / f"{datetime.now():%Y%m%d-%H%M%S}_{secrets.token_hex(2)}_{path.name}")
        self.backed.add(_key(path))
        self._trim()

    def _list(self, name: str) -> list[Path]:
        try:
            return sorted(p for p in (self.home / name).iterdir() if p.is_file())
        except OSError:
            return []

    def _trim(self) -> None:
        files, days = [p for p in self._list("backup") if _STAMP.match(p.name)], self.settings()["keepDays"]
        oldest = f"{datetime.fromtimestamp(time.time() - days * 86400):%Y%m%d-%H%M%S}" if days else ""
        for i, path in enumerate(files):
            if i < len(files) - KEEP or path.name[:15] < oldest:
                path.unlink(missing_ok=True)

    # ------------------------------------------------------------ 최근 파일

    def recents(self) -> list[dict]:
        return [{"path": p, "name": os.path.basename(p), "dir": os.path.dirname(p)} for p in self._json("recent.json", []) if isinstance(p, str)]

    def _remember(self, path: str) -> None:
        with self.lock:
            if not self.settings()["quiet"]:
                try:
                    self._put("recent.json", [path, *(r["path"] for r in self.recents() if _key(r["path"]) != _key(path))][:RECENT])
                except OSError:
                    pass                        # 목록을 못 적어도 파일 일은 끝났다

    def forget(self) -> None:
        with self.lock:
            self._put("recent.json", [])

    # ------------------------------------------------------------ 임시 보관 (갑자기 꺼졌을 때 되살리기)

    def _kept(self, name: str) -> Path:
        if not _ID.fullmatch(name):
            raise ExcelError("잘못된 이름입니다.")
        return self.home / "recovery" / name

    def keep(self, name: str, title: str, data: bytes, window: str) -> None:
        base, settings = self._kept(name), self.settings()
        if settings["quiet"] or not settings["recovery"]:
            return
        with self.lock:
            _atomic(base.with_suffix(".xlsx"), data)
            _atomic(base.with_suffix(".json"), json.dumps({"name": title, "at": int(time.time() * 1000), "window": window}, ensure_ascii=False).encode("utf-8"))

    def drop(self, name: str) -> None:
        base = self._kept(name)
        with self.lock:
            for ext in (".json", ".xlsx"):
                base.with_suffix(ext).unlink(missing_ok=True)

    def recovery(self, alive) -> list[dict]:
        """되살릴 작업. alive: 지금 열려 있는 창. 다른 창에서 하고 있는 작업은 빼야 한다."""
        out = []
        for path in self._list("recovery"):
            if path.suffix == ".json" and path.with_suffix(".xlsx").is_file():
                meta = self._json(f"recovery/{path.name}", {})
                if meta.get("name") and meta.get("window") not in alive:
                    out.append({"id": path.stem, "name": str(meta["name"]), "at": meta.get("at") or 0})
        return out

    def kept(self, name: str) -> bytes:
        try:
            return self._kept(name).with_suffix(".xlsx").read_bytes()
        except OSError as e:
            raise _say(e) from None

    # ------------------------------------------------------------ 이 PC 에 남는 사본

    def settings(self, change: dict | None = None) -> dict:
        with self.lock:
            now = {**_DEFAULTS, **{k: v for k, v in self._json("settings.json", {}).items() if k in _DEFAULTS}}
            if change:
                now.update({k: change[k] for k in ("recovery", "quiet") if isinstance(change.get(k), bool)})
                if change.get("keepDays") in (0, 7, 30, 90):
                    now["keepDays"] = change["keepDays"]
                self._put("settings.json", now)
                if now["quiet"] or not now["recovery"]:
                    shutil.rmtree(self.home / "recovery", ignore_errors=True)
                self._trim()
            return now

    def traces(self) -> dict:
        backup = self._list("backup")
        return {"backup": len(backup), "bytes": sum(p.stat().st_size for p in backup), "recovery": sum(p.suffix == ".xlsx" for p in self._list("recovery")), "recent": len(self.recents())}

    def purge(self) -> None:
        with self.lock:
            for name in ("backup", "recovery"):
                shutil.rmtree(self.home / name, ignore_errors=True)
            self.forget()
            self.backed.clear()

    def old_copies(self, path: str, remove: bool) -> int:
        """이 파일 이름의 백업 수. remove 면 지운다 (암호를 걸기 전의 사본)."""
        name = os.path.basename(path)
        found = [p for p in self._list("backup") if _STAMP.sub("", p.name) == name]
        for p in found if remove else ():
            p.unlink(missing_ok=True)
        return len(found)

    def backup_folder(self) -> str:
        (self.home / "backup").mkdir(parents=True, exist_ok=True)
        return str(self.home / "backup")
