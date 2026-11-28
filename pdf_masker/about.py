# SPDX-License-Identifier: AGPL-3.0-or-later
"""프로그램 정보와 라이선스 고지."""

from __future__ import annotations

import sys
from pathlib import Path

from . import __version__

REPO_URL = "https://github.com/kimjs3176-prog/rodlswjdqh-masking"
COPYRIGHT = "Copyright (C) 2026 rodlswjdqh-masking 기여자"

NOTICE = f"""PDF·엑셀·한글 개인정보 마스킹 v{__version__}
{COPYRIGHT}

이 프로그램은 자유 소프트웨어입니다. GNU Affero 일반 공중 사용 허가서(AGPL) 버전 3
또는 그 이후 버전의 조건에 따라 재배포하거나 수정할 수 있습니다.

이 프로그램은 유용하게 쓰이기를 바라며 배포되지만, 상품성이나 특정 목적 적합성에 대한
묵시적 보증을 포함한 어떠한 보증도 제공하지 않습니다. 자세한 내용은 라이선스 전문을 보십시오.

소스 코드: {REPO_URL}
이 버전의 소스: {REPO_URL}/releases/tag/v{__version__}

이 프로그램에는 PyMuPDF(AGPL-3.0), openpyxl(MIT), tkinterdnd2(MIT),
Tesseract 언어 데이터(Apache-2.0) 등 제3자 구성 요소가 포함되어 있습니다.
각 구성 요소의 버전, 저작권자, 라이선스 전문은 '라이선스 전문 보기'에서 확인할 수 있습니다."""


def _roots() -> list[Path]:
    here = Path(__file__).resolve().parent
    roots = [here, here.parent]
    bundle = getattr(sys, "_MEIPASS", None)  # exe 로 실행 중일 때 풀린 폴더
    if bundle:
        roots[:0] = [Path(bundle) / "pdf_masker", Path(bundle)]
    return roots


def license_text() -> str:
    """빌드 때 만든 LICENSES.txt, 없으면 저장소의 고지 파일들을 이어 붙여 돌려준다."""
    for root in _roots():
        built = root / "LICENSES.txt"
        if built.is_file():
            return built.read_text(encoding="utf-8")
    for root in _roots():
        if (root / "LICENSE").is_file():
            parts = [NOTICE]
            for name in ("THIRD_PARTY_NOTICES.md", "LICENSE"):
                parts.append((root / name).read_text(encoding="utf-8"))
            parts += [p.read_text(encoding="utf-8") for p in sorted((root / "licenses").glob("*.txt"))]
            return "\n\n".join(parts)
    return NOTICE + "\n\n(라이선스 전문 파일을 찾을 수 없습니다. 위 소스 코드 주소에서 확인하세요.)"
