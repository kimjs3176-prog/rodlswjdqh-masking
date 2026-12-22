# SPDX-License-Identifier: AGPL-3.0-or-later
"""배포용 LICENSES.txt 를 만든다.

현재 설치된(=exe 에 들어갈) 구성 요소의 정확한 버전과 소스 주소, 라이선스 전문을 한 파일로 모은다.
사용: python tools/build_notices.py 출력경로 [--worknote]
  --worknote: 업무수첩(WorkNote.exe)용. 창 프로그램(tkinter)에만 쓰는 구성 요소는 빼고 적는다.
"""

from __future__ import annotations

import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pdf_masker.about import NOTICE  # noqa: E402

# (패키지 이름, licenses/ 의 전문 파일 또는 None=LICENSE)
PACKAGES = [
    ("PyMuPDF", None),
    ("openpyxl", "openpyxl.txt"),
    ("et_xmlfile", "et_xmlfile.txt"),
    ("tkinterdnd2", "tkinterdnd2.txt"),
    ("pillow", "Pillow.txt"),
    ("pyinstaller", "PyInstaller.txt"),
]
EXTRA = [
    ("tessdata_fast (kor, eng)", "https://github.com/tesseract-ocr/tessdata_fast", "Apache-2.0_tessdata.txt"),
    ("tkdnd", "https://github.com/petasis/tkdnd", "tkdnd.txt"),
    (f"Python {sys.version.split()[0]}", "https://www.python.org/downloads/source/", "Python.txt"),
    ("Python 에 포함된 구성 요소 (OpenSSL, expat, libffi, zlib, libmpdec 등)", "https://www.python.org/downloads/source/", "Python-incorporated.txt"),
    ("bzip2 (Python 에 포함)", "https://sourceware.org/bzip2/", "bzip2.txt"),
    ("XZ Utils / liblzma (Python 에 포함)", "https://tukaani.org/xz/", "xz.txt"),
    ("Tcl/Tk", "https://www.tcl-lang.org/software/tcltk/download.html", "Tcl-Tk.txt"),
    ("libtommath (Tcl 9 에 포함)", "https://github.com/libtom/libtommath", "libtommath.txt"),
]
RULE = "=" * 78
TK_ONLY = {"tkinterdnd2", "tkdnd", "Tcl/Tk", "libtommath (Tcl 9 에 포함)"}     # 업무수첩 exe 에는 들어가지 않는다


def _tree(root: str) -> list:
    """root 패키지와, 이 환경에 설치되어 함께 묶이는 의존 패키지 (이름순)."""
    import re

    from packaging.requirements import Requirement

    found, todo = {}, [root]
    while todo:
        try:
            dist = distribution(todo.pop())
        except PackageNotFoundError:
            continue
        key = re.sub(r"[-_.]+", "-", dist.metadata["Name"]).lower()
        if key in found:
            continue
        found[key] = dist
        for raw in dist.requires or []:
            req = Requirement(raw)
            if req.marker is None or req.marker.evaluate({"extra": ""}):
                todo.append(req.name)
    return [found[k] for k in sorted(found)]


def _dist_license(dist) -> tuple:
    """패키지에 든 라이선스 파일의 글. 없으면 메타데이터의 라이선스 이름."""
    texts = []
    for f in dist.files or []:
        name = f.name.upper()
        if ".DIST-INFO" in str(f).upper() and (name.startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE"))):
            try:
                texts.append(f.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                pass
    meta = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
    return ("dist", "\n\n".join(texts) if texts else f"라이선스: {meta} (패키지에 전문이 없음 — 소스 배포본 참고)")


def _form_sources() -> list[tuple[str, str]]:
    """서식 틀의 이름과 저장소 주소. 라이선스 전문은 licenses/forms/<저장소 이름 또는 출처 이름>.txt."""
    from worknote.forms import catalog, license_name

    urls = {license_name(f): "/".join(f["source"]["url"].split("/")[:5]) for f in catalog() if f["source"]["url"]}
    return sorted(urls.items())


def worknote_notice() -> str:
    from pdf_masker.about import COPYRIGHT, REPO_URL
    from worknote import __version__

    return f"""업무수첩 v{__version__}
{COPYRIGHT}

이 프로그램은 자유 소프트웨어입니다. GNU Affero 일반 공중 사용 허가서(AGPL) 버전 3
또는 그 이후 버전의 조건에 따라 재배포하거나 수정할 수 있습니다.

이 프로그램은 유용하게 쓰이기를 바라며 배포되지만, 상품성이나 특정 목적 적합성에 대한
묵시적 보증을 포함한 어떠한 보증도 제공하지 않습니다. 자세한 내용은 라이선스 전문을 보십시오.

소스 코드: {REPO_URL}
이 버전의 소스: {REPO_URL}/releases/tag/worknote-v{__version__}

이 프로그램에는 PyMuPDF(AGPL-3.0), openpyxl(MIT), Pillow(MIT-CMU), Pretendard 글꼴(OFL-1.1),
Tesseract 언어 데이터(Apache-2.0), Anthropic Python SDK(Apache-2.0) 등 제3자 구성 요소가 포함되어 있습니다."""


def main(out: Path, worknote: bool = False) -> None:
    lines = [worknote_notice() if worknote else NOTICE, "", RULE, "포함된 구성 요소 (이 빌드의 정확한 버전)", RULE]
    texts: list[tuple[str, str]] = []
    for name, lic in PACKAGES:
        if worknote and name in TK_ONLY:
            continue
        try:
            dist = distribution(name)
        except PackageNotFoundError:
            continue
        version = dist.version
        lines.append(f"- {name} {version}  소스: https://pypi.org/project/{name}/{version}/#files")
        texts.append((f"{name} {version}", lic or "../LICENSE"))
    if worknote:                                 # 회의록 'AI로 정리'의 Claude API 구성 요소와 그 의존 패키지
        for dist in _tree("anthropic"):
            name, version = dist.metadata["Name"], dist.version
            lines.append(f"- {name} {version}  소스: https://pypi.org/project/{name}/{version}/#files")
            texts.append((f"{name} {version}", _dist_license(dist)))
    for name, url, lic in EXTRA:
        if worknote and name in TK_ONLY:
            continue
        lines.append(f"- {name}  소스: {url}")
        texts.append((name, lic))

    if worknote:
        lines.append("- Pretendard 1.3.9 (화면 글꼴)  소스: https://github.com/orioncactus/pretendard")
        texts.append(("Pretendard 1.3.9", "../worknote/web/fonts/OFL.txt"))
        for name, url in _form_sources():
            lines.append(f"- {name} (한글 서식의 틀)  소스: {url}")
            texts.append((f"{name} (한글 서식의 틀)", f"forms/{name}.txt"))

    for lic in sorted((ROOT / "licenses" / "mupdf").glob("*.txt")):
        lines.append(f"- {lic.stem} (MuPDF 에 포함)  소스: https://mupdf.com/downloads/archive/")
        texts.append((f"{lic.stem} (MuPDF 에 포함)", f"mupdf/{lic.name}"))

    lines += ["", (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")]

    seen: set[str] = set()
    for title, lic in texts:
        lines += ["", RULE, f"{title} 라이선스", RULE]
        if isinstance(lic, tuple):                  # 설치된 패키지에 든 라이선스 전문
            lines.append(lic[1])
            continue
        path = (ROOT / "licenses" / lic).resolve()
        if str(path) in seen:
            lines.append("(위와 같은 라이선스 전문 — GNU AGPL 3.0)")
            continue
        seen.add(str(path))
        lines.append(path.read_text(encoding="utf-8"))

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{out} 작성 ({out.stat().st_size:,} 바이트)")


if __name__ == "__main__":
    # Windows 콘솔(cp1252 등)에서 한글 출력 때문에 실패하지 않도록
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(Path(args[0] if args else "pdf_masker/LICENSES.txt"), worknote="--worknote" in sys.argv)
