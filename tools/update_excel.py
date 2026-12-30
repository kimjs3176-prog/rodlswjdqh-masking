# SPDX-License-Identifier: AGPL-3.0-or-later
"""엑셀 메뉴의 화면(worknote/web/excel.html)을 엑셀 로컬 저장소의 완성본으로 바꾼다.

엑셀 로컬은 따로 개발한다. 여기서는 고치지 않고, 새 판이 나오면 이 도구로 통째로 가져온다.

    python tools/update_excel.py 엑셀로컬_폴더
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "worknote" / "web" / "excel.html"
# 엑셀 로컬의 화면은 native 가 있으면 그것으로 파일을 열고 저장한다. 서무비서(excelpage.js)가 만들어 둔 것을 넘겨준다
BRIDGE = "window.native=parent!==window?parent.excelNative:undefined"
LICENSES = ROOT / "licenses" / "excel-local.txt"


def _digest(script: str) -> str:
    return f"'sha256-{base64.b64encode(hashlib.sha256(script.encode('utf-8')).digest()).decode()}'"


def check(page: str) -> None:
    """밖으로 보내는 길이 막혀 있고, 허락된 스크립트가 바로 그 스크립트들인지."""
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)
    rules = policy[1] if policy else ""
    if "default-src 'none'" not in rules or "connect-src 'none'" not in rules or "form-action 'none'" not in rules:
        raise SystemExit("통신을 막는 보안 정책이 없는 파일입니다.")
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    allowed = re.search(r"script-src ([^;]+)", rules)
    if not scripts or not allowed or allowed[1].split() != [_digest(s) for s in scripts]:
        raise SystemExit("스크립트가 보안 정책에 적힌 것과 다릅니다. 엑셀 로컬에서 npm run build 를 다시 해 주세요.")


def main(folder: str) -> None:
    source = Path(folder)
    page = (source / "ExcelLocal.html").read_text(encoding="utf-8")
    check(page)
    page = page.replace("script-src ", f"script-src {_digest(BRIDGE)} ", 1).replace("<body><script>", f"<body><script>{BRIDGE}</script><script>", 1)
    check(page)
    if BRIDGE not in page:
        raise SystemExit("화면 파일의 짜임이 바뀌어 서무비서와 이을 수 없습니다.")
    version = json.loads((source / "package.json").read_text(encoding="utf-8"))["version"]
    PAGE.write_text(f"{page.rstrip()}\n<!-- 엑셀 로컬 {version} · https://github.com/kimjs3176-prog/exel-local -->\n", encoding="utf-8", newline="\n")
    LICENSES.write_text((source / "THIRD_PARTY.txt").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    print(f"엑셀 로컬 {version} 을 넣었습니다.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
