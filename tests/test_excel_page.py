# SPDX-License-Identifier: AGPL-3.0-or-later
"""엑셀 메뉴: 화면이 온전하고 통신이 막혀 있는지, 우리 창에서만 끼워 볼 수 있는지."""

import base64
import hashlib
import re
import threading
import urllib.request
from pathlib import Path

from worknote.server import make_server
from worknote.store import Store

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "worknote" / "web" / "excel.html"
EXCEL = ROOT / "excel"


def test_page_is_whole_and_offline():
    """밖으로 보내는 길이 막혀 있고, 허락된 스크립트가 바로 그 스크립트인지."""
    page = PAGE.read_text("utf-8")
    rules = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)[1]
    assert all(rule in rules for rule in ("default-src 'none'", "connect-src 'none'", "form-action 'none'"))
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    digests = [f"'sha256-{base64.b64encode(hashlib.sha256(s.encode('utf-8')).digest()).decode()}'" for s in scripts]
    assert len(scripts) == 1 and re.search(r"script-src ([^;]+)", rules)[1].split() == digests
    assert "parent.excelNative" in scripts[0]                   # 서무비서와 잇는 줄
    assert not re.search(r"koat|농업기술진흥|농진원", page, re.I)
    kept = (ROOT / "licenses" / "excel-local.txt").read_text("utf-8")
    assert all(name in kept for name in ("exceljs", "xlsx", "jszip", "@noble/ciphers", "@noble/hashes"))


def test_page_is_built_from_the_present_source():
    """excel 폴더를 고치고 빌드하지 않았거나, excel.html 을 손으로 고쳤으면 실패한다. excel 폴더에서 npm run build 를 하세요."""
    files = sorted(["THIRD_PARTY.txt", "build.mjs", "package-lock.json", *(p.relative_to(EXCEL).as_posix() for p in (EXCEL / "src").rglob("*") if p.is_file())])
    text = "".join(f"{f}\n{(EXCEL / f).read_text('utf-8')}\n" for f in files)         # read_text 가 줄바꿈을 하나로 맞춘다
    assert f"소스 {hashlib.sha256(text.encode('utf-8')).hexdigest()} -->" in PAGE.read_text("utf-8")


def test_served_only_to_our_window(tmp_path):
    server, _ = make_server(Store(tmp_path / "t.db"), token="test-token-not-a-secret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/excel.html", timeout=10) as r:
            assert r.headers["Content-Security-Policy"] == "frame-ancestors 'self'" and r.headers["Content-Type"].startswith("text/html")
            assert len(r.read()) > 1_000_000
    finally:
        server.shutdown()
        server.server_close()


def test_not_in_the_mobile_app():
    """휴대폰판에는 엑셀이 없다: 큰 파일을 싣지 않는다."""
    assert '"excel.html"' not in (ROOT / "tools" / "build_mobile.py").read_text("utf-8")


def test_hooks_for_the_other_menus():
    """다른 메뉴로 보내기(excelpage.js)가 엑셀 화면의 안쪽에 기대는 것. 고치다가 사라졌으면 여기서 안다."""
    page = PAGE.read_text("utf-8")
    for need in ('clipboardData.setData("text/plain"', "get sheet(){return this.grid.sheet}", "get sel(){return this.view.sel}", "window.app=new", ".used()", "mergeAt(", "guide(", "commit()"):
        assert need in page, need
    jobs = re.findall(r"(\w+): \['엑셀 ", (ROOT / "worknote" / "web" / "excelpage.js").read_text("utf-8"))
    assert len(jobs) == 9 and all(re.search(rf'\b{job}:\["[^"]+",\d,\[', page) for job in jobs)       # guide() 의 안내 창
