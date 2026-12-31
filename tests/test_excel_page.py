# SPDX-License-Identifier: AGPL-3.0-or-later
"""엑셀 메뉴: 넣어 둔 엑셀 로컬 화면이 온전하고 통신이 막혀 있는지, 우리 창에서만 끼워 볼 수 있는지."""

import importlib.util
import re
import threading
import urllib.request
from pathlib import Path

import pytest

from worknote.server import make_server
from worknote.store import Store

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("update_excel", ROOT / "tools" / "update_excel.py")
update_excel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update_excel)


def test_page_is_whole_and_offline():
    page = update_excel.PAGE.read_text("utf-8")
    update_excel.check(page)
    assert re.search(r"<!-- 엑셀 로컬 \d+\.\d+\.\d+ ", page)
    assert not re.search(r"koat|농업기술진흥|농진원", page, re.I)
    for broken in (page.replace("connect-src 'none'", "connect-src *"), page.replace("</script>", ";1</script>")):
        with pytest.raises(SystemExit):
            update_excel.check(broken)
    kept = update_excel.LICENSES.read_text("utf-8")
    assert all(name in kept for name in ("exceljs", "xlsx", "jszip", "@noble/ciphers", "@noble/hashes"))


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
    """다른 메뉴로 보내기(excelpage.js)가 엑셀 화면의 안쪽에 기대는 것. 새 판을 가져온 뒤 사라졌으면 여기서 안다."""
    page = update_excel.PAGE.read_text("utf-8")
    for need in ('clipboardData.setData("text/plain"', "get sheet(){return this.grid.sheet}", "get sel(){return this.view.sel}", "window.app=new", ".used()", "mergeAt(", "guide(", "commit()"):
        assert need in page, need
    jobs = re.findall(r"(\w+): \['엑셀 ", (ROOT / "worknote" / "web" / "excelpage.js").read_text("utf-8"))
    assert len(jobs) == 7 and all(re.search(rf'\["{job}","[^"]+","[^"]+"\]', page) for job in jobs)
