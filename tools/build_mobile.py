# SPDX-License-Identifier: AGPL-3.0-or-later
"""서무비서 휴대폰·태블릿판(설치형 웹 앱, PWA)을 site/ 폴더에 만든다.

PC 프로그램과 같은 화면(worknote/web)을 쓰되, 자료는 서버 대신 그 기기의
브라우저 저장소에 둔다(worknote/web/local.js). 만든 폴더는 정적 파일뿐이라
GitHub Pages 같은 아무 웹 호스팅에 그대로 올리면 된다.

    python tools/build_mobile.py [출력 폴더]   (기본: site)
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "worknote" / "web"
sys.path.insert(0, str(ROOT))
from worknote import __version__  # noqa: E402

ICONS = ["icon-32.png", "icon-192.png", "icon-512.png", "apple-touch-icon.png"]      # tools/make_icons.py 가 그린 것
FILES = ["app.css", "app.js", "vault.js", "ink.js", "office.js", "officepage.js", "writing.js", "writepage.js", "excelpage.js", "repeat.js", "calendar.js", "weekly.js", "quick.js", "drophub.js", "people.js", "costs.js", "receipts.js", "costpage.js", "receiptpage.js", "renames.js", "explorer.js", "dockpage.js", "duplicatespage.js", "bindpage.js", "photopage.js", "editpage.js", "imagepage.js", "local.js", *ICONS, "fonts/PretendardVariable.woff2", "fonts/NanumPenScript.woff2", "fonts/OFL.txt", "fonts/OFL-NanumPen.txt"]
BG = "#F2F3EE"

CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self'; "
       "script-src 'self'; connect-src 'self'; manifest-src 'self'; worker-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'none'")


def page() -> str:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    html = html.replace('<meta name="token" content="__TOKEN__">', "\n".join([
        '<meta name="token" content="local">',
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">',
        f'<meta name="theme-color" content="{BG}">',
        '<meta name="apple-mobile-web-app-capable" content="yes">',
        '<meta name="apple-mobile-web-app-title" content="서무비서">',
        '<link rel="manifest" href="manifest.webmanifest">',
        '<link rel="apple-touch-icon" href="apple-touch-icon.png">',
    ]))
    html = html.replace('content="width=device-width, initial-scale=1"',
                        'content="width=device-width, initial-scale=1, viewport-fit=cover"')
    # PC 에만 있는 단추(백업 파일·되살리기)는 뺀다. 자료 옮기기는 'PC와 주고받기'.
    html = re.sub(r'\s*<button[^>]*id="(backup|restore|dock|dock-mini)"[^>]*>.*?</button>', "", html)
    html = html.replace(">휴대폰과 주고받기<", ">PC와 주고받기<")
    html = html.replace('<script src="ink.js"></script>',
                        '<script src="local.js"></script>\n<script src="ink.js"></script>')
    html = html.replace('<script src="app.js"></script>',
                        '<script src="app.js"></script>\n<script src="sw-register.js"></script>')
    for need in ('content="local"', 'src="local.js"', 'rel="manifest"'):
        if need not in html:
            raise SystemExit(f"index.html 모양이 바뀌어 휴대폰판을 만들 수 없습니다: {need}")
    return html


def manifest() -> str:
    return json.dumps({
        "name": "서무비서",
        "short_name": "서무비서",
        "description": "메모·연락처·할 일을 이 기기에 적어 두는 서무비서",
        "lang": "ko",
        "start_url": "./#/home",
        "scope": "./",
        "display": "standalone",
        "background_color": BG,
        "theme_color": BG,
        "icons": [
            {"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }, ensure_ascii=False, indent=2)


def service_worker(files: list[str], stamp: str) -> str:
    return f"""// 서무비서 휴대폰판: 한 번 열면 인터넷 없이도 열리게 화면 파일을 기기에 둔다.
// 자료(메모·회의록 등)는 여기가 아니라 IndexedDB 에 있다. 새 판이 나오면 CACHE 이름이 바뀐다.
'use strict';
const CACHE = 'worknote-{__version__}-{stamp}';
const FILES = {json.dumps(files)};
self.addEventListener('install', (e) => {{
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES.map((f) => new Request(f, {{ cache: 'reload' }})))).then(() => self.skipWaiting()));
}});
self.addEventListener('activate', (e) => {{
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith('worknote-') && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
}});
self.addEventListener('fetch', (e) => {{
  const req = e.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== location.origin) return;
  const isPage = req.mode === 'navigate';
  e.respondWith(caches.open(CACHE).then(async (c) => {{
    const hit = await c.match(isPage ? './' : req, {{ ignoreSearch: true }});
    if (hit) return hit;
    try {{ return await fetch(req); }} catch (err) {{ return (await c.match('./')) || Response.error(); }}
  }}));
}});
"""


SW_REGISTER = """// 오프라인 캐시 등록. 새 판을 받아 두면 다음에 열 때부터 쓴다.
'use strict';
if ('serviceWorker' in navigator && location.protocol !== 'file:') {
  addEventListener('load', () => { navigator.serviceWorker.register('sw.js').catch(() => {}); });
}
"""


def build(out: Path) -> Path:
    if out.exists():
        shutil.rmtree(out)
    (out / "fonts").mkdir(parents=True)
    for name in FILES:
        shutil.copyfile(WEB / name, out / name)
    shutil.copyfile(WEB / "icon-maskable-512.png", out / "icon-maskable-512.png")
    local = (out / "local.js").read_text(encoding="utf-8")
    if "'__VERSION__'" not in local:
        raise SystemExit("local.js 에 판 번호 자리(__VERSION__)가 없습니다")
    (out / "local.js").write_text(local.replace("'__VERSION__'", json.dumps(__version__).replace('"', "'")), encoding="utf-8")
    (out / "index.html").write_text(page(), encoding="utf-8")
    (out / "sw-register.js").write_text(SW_REGISTER, encoding="utf-8")
    (out / "manifest.webmanifest").write_text(manifest(), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    cached = ["./", "index.html", "sw-register.js", "manifest.webmanifest", *FILES]
    digest = hashlib.sha256()
    for name in sorted(set(cached) - {"./"}):
        digest.update(name.encode() + (out / name).read_bytes())
    (out / "sw.js").write_text(service_worker(cached, digest.hexdigest()[:10]), encoding="utf-8")
    return out


if __name__ == "__main__":
    target = build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "site")
    print(f"휴대폰판 {__version__} → {target}")
