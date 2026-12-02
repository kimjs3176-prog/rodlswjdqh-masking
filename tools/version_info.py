# SPDX-License-Identifier: AGPL-3.0-or-later
"""exe 의 '자세히' 정보(제품 이름, 버전, 저작권)를 담은 PyInstaller 버전 파일을 만든다.

파일 정보가 비어 있는 exe 는 백신의 의심을 더 받고, 사용자도 무엇인지 확인하기 어렵다.
사용: python tools/version_info.py 출력경로
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pdf_masker import __version__  # noqa: E402
from pdf_masker.about import COPYRIGHT  # noqa: E402

TEMPLATE = """# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041204B0', [
      StringStruct('CompanyName', 'rodlswjdqh-masking'),
      StringStruct('FileDescription', 'PDF·엑셀·한글·워드·파워포인트 개인정보 마스킹'),
      StringStruct('FileVersion', '{ver}'),
      StringStruct('InternalName', 'PDF-Masker'),
      StringStruct('LegalCopyright', '{copyright}. AGPL-3.0-or-later'),
      StringStruct('OriginalFilename', 'PDF-Masker.exe'),
      StringStruct('ProductName', '개인정보 마스킹'),
      StringStruct('ProductVersion', '{ver}')])]),
    VarFileInfo([VarStruct('Translation', [0x0412, 1200])])
  ]
)
"""


def main(out: Path) -> None:
    parts = [int(p) for p in __version__.split(".")[:3]]
    nums = tuple(parts + [0] * (4 - len(parts)))
    out.write_text(TEMPLATE.format(nums=nums, ver=__version__, copyright=COPYRIGHT), encoding="utf-8")
    print(f"{out} 작성 (버전 {__version__})")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "file_version_info.txt"))
