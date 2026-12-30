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
LICENSES = ROOT / "licenses" / "excel-local.txt"


def check(page: str) -> None:
    """밖으로 보내는 길이 막혀 있고, 허락된 스크립트가 바로 그 스크립트인지."""
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)
    rules = policy[1] if policy else ""
    if "default-src 'none'" not in rules or "connect-src 'none'" not in rules or "form-action 'none'" not in rules:
        raise SystemExit("통신을 막는 보안 정책이 없는 파일입니다.")
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    digest = base64.b64encode(hashlib.sha256(scripts[0].encode("utf-8")).digest()).decode() if len(scripts) == 1 else ""
    if f"script-src 'sha256-{digest}'" not in rules:
        raise SystemExit("스크립트가 보안 정책에 적힌 것과 다릅니다. 엑셀 로컬에서 npm run build 를 다시 해 주세요.")


def main(folder: str) -> None:
    source = Path(folder)
    page = (source / "ExcelLocal.html").read_text(encoding="utf-8")
    check(page)
    version = json.loads((source / "package.json").read_text(encoding="utf-8"))["version"]
    PAGE.write_text(f"{page.rstrip()}\n<!-- 엑셀 로컬 {version} · https://github.com/kimjs3176-prog/exel-local -->\n", encoding="utf-8", newline="\n")
    LICENSES.write_text((source / "THIRD_PARTY.txt").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    print(f"엑셀 로컬 {version} 을 넣었습니다.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
