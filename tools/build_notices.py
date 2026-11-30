# SPDX-License-Identifier: AGPL-3.0-or-later
"""배포용 LICENSES.txt 를 만든다.

현재 설치된(=exe 에 들어갈) 구성 요소의 정확한 버전과 소스 주소, 라이선스 전문을 한 파일로 모은다.
사용: python tools/build_notices.py 출력경로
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


def main(out: Path) -> None:
    lines = [NOTICE, "", RULE, "포함된 구성 요소 (이 빌드의 정확한 버전)", RULE]
    texts: list[tuple[str, str]] = []
    for name, lic in PACKAGES:
        try:
            dist = distribution(name)
        except PackageNotFoundError:
            continue
        version = dist.version
        lines.append(f"- {name} {version}  소스: https://pypi.org/project/{name}/{version}/#files")
        texts.append((f"{name} {version}", lic or "../LICENSE"))
    for name, url, lic in EXTRA:
        lines.append(f"- {name}  소스: {url}")
        texts.append((name, lic))

    for lic in sorted((ROOT / "licenses" / "mupdf").glob("*.txt")):
        lines.append(f"- {lic.stem} (MuPDF 에 포함)  소스: https://mupdf.com/downloads/archive/")
        texts.append((f"{lic.stem} (MuPDF 에 포함)", f"mupdf/{lic.name}"))

    lines += ["", (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")]

    seen: set[str] = set()
    for title, lic in texts:
        path = (ROOT / "licenses" / lic).resolve()
        lines += ["", RULE, f"{title} 라이선스", RULE]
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
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "pdf_masker/LICENSES.txt"))
