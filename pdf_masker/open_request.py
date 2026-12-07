# SPDX-License-Identifier: AGPL-3.0-or-later
"""Consume a short-lived, local GUI file-selection request without opening any document."""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

MAX_BYTES = 1024 * 1024
MAX_FILES = 128
_REQUEST_NAME = re.compile(r"mask-open-[a-f0-9]{32}\.json")


def take_paths(filename: str, *, root: Path | None = None) -> list[Path]:
    from .masker import is_supported

    target = Path(filename)
    folder = Path(tempfile.gettempdir()) if root is None else root
    if (not target.is_absolute() or not _REQUEST_NAME.fullmatch(target.name)
            or target.parent.resolve() != folder.resolve() or target.is_symlink() or not target.is_file()):
        raise ValueError("Invalid local file request")
    if time.time() - target.stat().st_mtime > 300:
        raise ValueError("Expired local file request")
    try:
        with target.open("rb") as f:
            data = f.read(MAX_BYTES + 1)
    finally:
        target.unlink(missing_ok=True)
    if len(data) > MAX_BYTES:
        raise ValueError("Local request too large")
    request = json.loads(data.decode("utf-8"))
    if not isinstance(request, dict) or request.get("version") != 1:
        raise ValueError("Unknown local request")
    names = request.get("files")
    if (not isinstance(names, list) or not 1 <= len(names) <= MAX_FILES
            or not all(isinstance(p, str) and 0 < len(p) <= 4096 and "\x00" not in p for p in names)):
        raise ValueError("Invalid local file list")
    paths = {}
    for name in names:
        path = Path(name)
        if path.is_absolute() and not name.startswith(("\\\\", "//")) and is_supported(path) and path.is_file():
            paths.setdefault(os.path.normcase(str(path)), path)
    return list(paths.values())
