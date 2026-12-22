# SPDX-License-Identifier: AGPL-3.0-or-later
"""빌드한 exe 에 고지되지 않은 구성 요소가 들어가지 않았는지 검사한다.

exe 안의 파이썬 패키지와 실행 파일(dll, pyd)을 모두 꺼내 보고, 라이선스를 고지한 목록
(THIRD_PARTY_NOTICES.md)에 없는 것이 있으면 실패한다. 새 구성 요소를 넣을 때는
고지문과 licenses/ 에 추가한 뒤 아래 목록에 넣는다.
사용: python tools/check_bundle.py dist/WorkNote.exe
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from PyInstaller.archive.readers import CArchiveReader

# 고지한 파이썬 패키지 (표준 라이브러리는 Python 라이선스로 고지)
ALLOWED_PACKAGES = {"worknote", "pdf_masker", "pymupdf", "fitz", "openpyxl", "et_xmlfile", "PIL"}
# 고지한 실행 파일
ALLOWED_BINARIES = [
    r"python3\d*\.dll",                       # Python
    r"(vcruntime|msvcp)140(_\d)?\.dll", r"ucrtbase\.dll", r"api-ms-win-.*\.dll",  # Microsoft C/C++ 런타임
    r"lib(crypto|ssl)-\d+(-x64)?\.dll",       # OpenSSL (Python 에 포함)
    r"libffi-\d+\.dll", r"zlib1?\.dll", r"sqlite3\.dll",       # libffi, zlib, SQLite (Python 에 포함)
    r"pymupdf[\\/].*",                         # PyMuPDF / MuPDF
    r"PIL[\\/].*",                             # Pillow (안에 든 그림 라이브러리 포함)
]
# 고지한 데이터 폴더
ALLOWED_DATA = [r"worknote[\\/].*", r"pdf_masker[\\/].*", r"LICENSES\.txt", r"worknote_app", r"pymupdf[\\/].*",
                r"openpyxl[\\/].*", r"PIL[\\/].*", r"pillow-[\w.]+\.dist-info[\\/].*", r"base_library\.zip", r"PYZ\.pyz", r"app", r"struct",
                r"pyi(boot|mod|_rth)\w*"]   # PyInstaller 실행기 (부트로더 예외 적용)


def noticed_packages() -> tuple[set[str], set[str]]:
    """회의록 'AI로 정리'에 쓰는 Claude API 와 그 의존 패키지 (고지문에 전문을 넣는 것). (모듈 이름, 패키지 이름)"""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_notices import _tree

    tops, names = set(), set()
    for dist in _tree("anthropic"):
        names.add(re.sub(r"[-_.]+", "_", dist.metadata["Name"]).lower())
        for f in dist.files or []:
            top = f.parts[0]
            if not top.startswith("..") and not top.endswith((".dist-info", ".data", ".pth")) and top != "__pycache__":
                tops.add(top.split(".")[0])
    return tops, names


def stdlib_name(name: str) -> bool:
    top = name.split(".")[0].lstrip("_")
    return name.split(".")[0] in sys.stdlib_module_names or top in sys.stdlib_module_names


def main(path: str) -> int:
    archive = CArchiveReader(path)
    problems: list[str] = []
    noticed, dists = noticed_packages()

    def known(name: str) -> bool:
        top = re.split(r"[\\/]", name)[0]
        return top.split(".")[0] in noticed or re.sub(r"-[^-]*\.dist-info$", "", top).lower().replace("-", "_") in dists

    for name in archive.toc:
        if re.search(r"\.(dll|pyd|so)$", name, re.I):
            base = re.sub(r"\.(cp\d+-win_amd64\.)?pyd$", "", name.split("\\")[-1].split("/")[-1])
            if name.lower().endswith(".pyd") and "\\" not in name and "/" not in name and stdlib_name(base):
                continue   # 표준 라이브러리 확장 모듈
            if not known(name) and not any(re.fullmatch(p, name, re.I) for p in ALLOWED_BINARIES):
                problems.append(f"고지되지 않은 실행 파일: {name}")
        elif not known(name) and not any(re.fullmatch(p, name) for p in ALLOWED_DATA):
            problems.append(f"고지되지 않은 파일: {name}")

    modules = archive.open_embedded_archive("PYZ.pyz").toc
    for top in sorted({m.split(".")[0] for m in modules}):
        if top not in ALLOWED_PACKAGES and top not in noticed and not stdlib_name(top):
            problems.append(f"고지되지 않은 파이썬 패키지: {top}")

    for p in problems:
        print(p)
    print(f"검사: 파일 {len(archive.toc)}개, 모듈 {len(modules)}개, 문제 {len(problems)}건")
    return 1 if problems else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "dist/WorkNote.exe"))
