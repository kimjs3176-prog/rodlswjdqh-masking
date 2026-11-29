from pathlib import Path

from pdf_masker import __version__
from pdf_masker.about import NOTICE, REPO_URL, license_text

ROOT = Path(__file__).resolve().parent.parent


def test_notice():
    assert "AGPL" in NOTICE and REPO_URL in NOTICE and f"v{__version__}" in NOTICE
    assert "보증" in NOTICE


def test_license_files_exist():
    assert (ROOT / "LICENSE").read_text(encoding="utf-8").lstrip().startswith("GNU AFFERO GENERAL PUBLIC LICENSE")
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for link in __import__("re").findall(r"\]\((licenses/[^)]+)\)", notices):
        assert (ROOT / link).exists(), link


def test_license_text_falls_back_to_repo_files():
    text = license_text()
    for needle in ("GNU AFFERO GENERAL PUBLIC LICENSE", "Apache License", "openpyxl", "tkdnd"):
        assert needle in text


def test_build_notices(tmp_path):
    import subprocess, sys

    out = tmp_path / "LICENSES.txt"
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_notices.py"), str(out)], check=True)
    text = out.read_text(encoding="utf-8")
    assert "PyMuPDF" in text and "pypi.org/project/PyMuPDF/" in text
    assert text.count("GNU AFFERO GENERAL PUBLIC LICENSE") == 1
    assert "Apache License" in text and "MIT" in text
    for needle in ("OpenSSL", "FreeType", "Leptonica", "XZ Utils", "bzip2"):
        assert needle in text, needle


def test_sources_have_spdx_header():
    for path in list((ROOT / "pdf_masker").glob("*.py")) + [ROOT / "app.py"]:
        assert "SPDX-License-Identifier: AGPL-3.0-or-later" in path.read_text(encoding="utf-8").splitlines()[0], path
