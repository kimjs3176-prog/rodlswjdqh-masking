# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF·엑셀·한글·워드·파워포인트 개인정보 마스킹 엔진 (로컬 전용, 외부 전송 없음). 창은 업무수첩(worknote)의 문서 도구가 맡는다."""

from .patterns import KINDS, Match, find_pii
from .masker import MaskOptions, MaskResult, mask_file, mask_pdf, scan_file

__all__ = ["KINDS", "Match", "find_pii", "MaskOptions", "MaskResult", "mask_file", "mask_pdf", "scan_file"]
__version__ = "1.18.0"
