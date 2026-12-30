# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF 마스킹 엔진.

검은 상자를 덧씌우는 것이 아니라 PDF 의 "교정(redaction)" 기능으로 해당 글자를
실제로 삭제한 뒤 상자를 그린다. 따라서 마스킹된 글자는 복사·검색으로 복구할 수 없다.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterable

import pymupdf as fitz

from . import ocr
from .patterns import MANUAL_KIND, column_kind, column_pieces, find_pii, goes_on, is_filled, kind_label, looks_unsure, Match, mask_text, starts_table

MAX_OCR_PASSES = 3
SUPPORTED = (".pdf", ".xlsx", ".xlsm", ".hwpx", ".docx", ".docm", ".pptx", ".pptm")


@dataclass
class MaskOptions:
    kinds: Iterable[str] | None = None      # None 이면 기본 항목 전체 (사업자·법인등록번호 제외)
    keywords: list[str] = field(default_factory=list)
    regexes: list[str] = field(default_factory=list)
    partial: bool = False                    # True: 일부만 가림 (예: 주민번호 뒷자리)
    color: tuple[float, float, float] = (0, 0, 0)
    clear_metadata: bool = True              # 작성자 등 문서 속성 삭제
    ocr: bool = True                         # 스캔(이미지) 쪽을 글자 인식으로 처리
    guess: bool = False                      # True: '성명' 열에서 이름인지 알 수 없는 칸도 가림
    exceptions: list[str] = field(default_factory=list)  # 가리지 않을 값 (기관 대표번호 등)


@dataclass
class Finding:
    page: int        # 1부터 시작
    kind: str
    preview: str     # 로그용 (일부 가린 값)
    where: str = ""  # 엑셀: 시트!셀
    rects: tuple = ()  # PDF 본문: 가릴 사각형 (x0, y0, x1, y1) 목록 (미리보기에 표시)


@dataclass
class MaskResult:
    source: Path
    output: Path | None
    pages: int = 0
    findings: list[Finding] = field(default_factory=list)
    image_only_pages: list[int] = field(default_factory=list)  # 글자가 없는데 OCR 도 못 한 쪽
    ocr_pages: list[int] = field(default_factory=list)         # OCR 로 처리한 쪽
    unseen_pages: list[int] = field(default_factory=list)      # 글이 있는 쪽인데 붙인 그림은 읽지 못한 쪽
    turns: dict = field(default_factory=dict, repr=False)              # 쪽 → 바로 읽히게 돌린 각도
    seen_pictures: dict = field(default_factory=dict, repr=False)      # 읽어 본 그림 → 찾은 것
    ocr_error: str = ""
    unit: str = "쪽"                          # 엑셀은 "개 시트"
    notes: list[str] = field(default_factory=list)             # 사용자에게 알릴 사항
    remaining: int = 0                       # 저장 후 재검사에서 남은 건수
    unsure: list[tuple[str, str]] = field(default_factory=list, repr=False)      # '성명' 열에 있는데 이름으로 보이지 않아 그대로 둔 것 (자리, 앞 두 글자만)
    skipped: int = 0                         # 사람이 미리보기에서 빼서 가리지 않은 건수
    form_labels: list = field(default_factory=list, repr=False)       # 열 머리글이 아니라 양식의 이름표로 본 자리 [(쪽 번호, 자리)]. 값을 지운 뒤 재검사할 때 쓴다
    open_columns: list = field(default_factory=list, repr=False)      # 쪽 끝까지 이어진 표의 이름 열 (다음 쪽에서 이어 본다)

    @property
    def counts(self) -> Counter:
        return Counter(f.kind for f in self.findings)

    def summary(self) -> str:
        lines = [f"{self.source.name}: {self.pages}{self.unit}, 총 {len(self.findings)}건 마스킹"]
        for kind, n in self.counts.items():
            label = kind_label(kind)
            lines.append(f"  - {label}: {n}건")
        if self.ocr_pages:
            pages = ", ".join(map(str, self.ocr_pages))
            lines.append(
                f"  * 글자 인식(OCR)으로 처리한 쪽: {pages}쪽 — 인식 오류로 빠질 수 있으니 직접 확인 필요"
            )
        for note in self.notes:
            lines.append(f"  ! {note}")
        if self.ocr_error:
            lines.append(f"  ! 글자 인식(OCR) 실패: {self.ocr_error}")
        if self.image_only_pages:
            pages = ", ".join(map(str, self.image_only_pages))
            lines.append(
                f"  ! 글자 정보가 없는 쪽(스캔 이미지로 추정): {pages}쪽 — 탐지되지 않음, 직접 확인 필요"
            )
        if self.remaining:
            lines.append(f"  ! 재검사에서 {self.remaining}건이 남아 있습니다. 결과 파일을 확인하세요.")
        return "\n".join(lines)


def detect(text: str, opts: "MaskOptions", prev: str | None = None, column: str | None = None):
    """옵션에 맞춰 개인정보를 찾는다. prev 는 바로 앞 칸·문단의 글 (표의 '성명' 칸 다음 이름 찾기용).
    column 은 그 칸이 있는 열의 머리글 종류 (patterns.column_kind). 열로 찾은 것은 다른 방법으로 찾은 것에 더하기만 한다."""
    matches = find_pii(text, opts.kinds, opts.keywords, opts.regexes, opts.exceptions, prev)
    for at, piece, label in column_pieces(column, text):
        for m in find_pii(piece, opts.kinds, (), (), opts.exceptions, label):
            if not any(m.start + at < o.end and o.start < m.end + at for o in matches):
                matches.append(replace(m, start=m.start + at, end=m.end + at, mask_start=m.mask_start + at, mask_end=m.mask_end + at))
    if opts.guess:
        for start, piece in list(_unsure(opts, column, text, matches)):
            matches.append(Match("name", start, start + len(piece), start + 1, start + len(piece), piece))
    return matches


def _unsure(opts: "MaskOptions", kind: str | None, text: str, matches):
    """'성명' 열의 칸에서 이름일지도 모르는데 찾지 못한 글 (시작 자리, 글). 한 칸에 여럿이면 하나씩 본다."""
    if kind != "name" or not (opts.kinds is None or "name" in opts.kinds) or len(text) > 200:
        return
    for m in re.finditer(r"[^,，/·;&\n]+", text):
        if any(x.kind in ("name", MANUAL_KIND) and x.start < m.end() and m.start() < x.end for x in matches):
            continue
        rest = "".join(" " if any(x.start <= at < x.end for x in matches) else text[at] for at in range(m.start(), m.end()))
        if looks_unsure(kind, rest.strip()) and rest.strip() not in (opts.exceptions or ()):
            yield m.start() + len(rest) - len(rest.lstrip()), rest.strip()


def note_unsure(result: MaskResult, opts: "MaskOptions", kind: str | None, text: str, where: str, matches=()) -> None:
    """'성명' 열의 칸에서 이름일지도 모르는데 가리지 않은 것을 적어 둔다."""
    if not opts.guess:
        for _, rest in _unsure(opts, kind, text, matches):
            result.unsure.append((where, rest[:2 if len(rest) > 3 else 1] + "*" * min(6, len(rest) - (2 if len(rest) > 3 else 1))))


def _tell_unsure(result: MaskResult) -> MaskResult:
    if result.unseen_pages:
        shown = ", ".join(map(str, result.unseen_pages[:10])) + (" 등" if len(result.unseen_pages) > 10 else "")
        result.notes.append(f"{shown}쪽에 붙인 그림은 글자 인식(OCR)을 하지 않아 검사하지 못했습니다. 신분증·통장 사본이 아닌지 확인하세요.")
    if result.unsure:
        shown = ", ".join(f"{where} ‘{text}’" for where, text in result.unsure[:5])
        rest = f" 외 {len(result.unsure) - 5}곳" if len(result.unsure) > 5 else ""
        result.notes.append(f"‘성명’ 열에 이름인지 알 수 없어 그대로 둔 칸이 {len(result.unsure)}곳 있습니다. 이름이면 ‘더 가릴 말’에 적거나 ‘이름인지 알 수 없는 칸도 가리기’를 켜고 다시 해 주세요: {shown}{rest}")
    return result


def _preview(text: str) -> str:
    """로그에 원문이 그대로 남지 않도록 앞 2글자만 보여 준다."""
    return text[:2] + "*" * max(len(text) - 2, 0)


def _page_lines(page: fitz.Page, textpage: fitz.TextPage | None = None):
    """쪽의 글 덩어리마다 (문자열, 글자별 사각형, 글자별 줄 번호) 를 돌려준다.

    한 덩어리 안의 줄은 줄바꿈으로 이어 붙인다. 그래서 '900101-' 다음 줄에 '1234567' 처럼
    줄이 바뀌며 끊긴 번호도 하나로 찾을 수 있다.
    """
    raw = page.get_text("rawdict", flags=fitz.TEXT_PRESERVE_WHITESPACE, textpage=textpage)
    for block in raw.get("blocks", []):
        chars: list[str] = []
        boxes: list[fitz.Rect | None] = []
        lines: list[int] = []
        for n, line in enumerate(block.get("lines", [])):
            line_chars = [ch for span in line.get("spans", []) for ch in span.get("chars", [])]
            if not line_chars:
                continue
            if chars:
                chars.append("\n")
                boxes.append(None)
                lines.append(-1)
            for ch in line_chars:
                chars.append(ch["c"] if len(ch["c"]) == 1 else " ")
                boxes.append(fitz.Rect(ch["bbox"]))
                lines.append(n)
        if chars:
            yield "".join(chars), boxes, lines


def _left_neighbor(texts: list[str], bounds: list, i: int) -> str | None:
    """표에서 같은 줄 왼쪽 칸의 글 ('생년월일' 칸 다음 칸의 날짜, '성명' 칸 다음 칸의 이름 찾기용)."""
    mine = bounds[i]
    if mine is None:
        return None
    best, best_gap = None, None
    for j, other in enumerate(bounds):
        if j == i or other is None or other.x1 > mine.x0 + 1:
            continue
        overlap = min(mine.y1, other.y1) - max(mine.y0, other.y0)
        if overlap < 0.5 * min(mine.height, other.height):
            continue
        gap = mine.x0 - other.x1
        if best_gap is None or gap < best_gap:
            best, best_gap = texts[j], gap
    return best.strip() if best else None


class _Flat(fitz.Rect):
    """가로로 쓴 한 줄의 자리. 글자를 지울 때 위아래 줄을 건드리지 않게 가운데만 쓸 수 있다."""


_ACTUAL_TEXT = re.compile(rb"/ActualText\s*(?:<[0-9A-Fa-f\s]*>|\((?:\\.|[^\\()])*\))", re.S)


def _drop_actual_text(page: fitz.Page) -> None:
    """그리기 명령에 적힌 대체 글을 지운다. 보이는 글자를 지워도 복사용 글로 남는다."""
    doc = page.parent
    for xref in {*page.get_contents(), *(x[0] for x in page.get_xobjects())}:
        data = doc.xref_stream(xref) or b""
        if b"/ActualText" in data:
            doc.update_stream(xref, _ACTUAL_TEXT.sub(b"", data))


def _redact(page: fitz.Page, rects: list[fitz.Rect], color) -> None:
    """자리의 글자를 지우고 검게 칠한다. 그림은 겹치는 부분의 픽셀을 지운다.

    줄 사이가 좁으면 글자 상자가 위아래 줄과 겹쳐 옆 줄의 글자까지 지워진다. 그래서 글자는
    가운데 띠로만 지우고, 칠하기와 그림 지우기는 온전한 크기로 한 번 더 한다.
    """
    for r in rects:
        band = fitz.Rect(r)
        if isinstance(r, _Flat):
            band.y0, band.y1 = r.y0 + r.height * 0.3, r.y1 - r.height * 0.3
        page.add_redact_annot(band, fill=color)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
    if any(isinstance(r, _Flat) for r in rects):
        for r in rects:
            if isinstance(r, _Flat):
                page.add_redact_annot(fitz.Rect(r), fill=color)
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS, text=fitz.PDF_REDACT_TEXT_NONE)


def _columns(blocks: list, carry: list | None = None, forms: list | None = None, passed: list | None = None) -> dict[int, dict[int, str]]:
    """표에서 '성명'·'생년월일' 머리글 아래로 이어진 줄: {글 덩어리 번호: {줄 시작 자리: 머리글 종류}}.

    머리글과 자리가 가로로 겹치고, 사이가 너무 벌어지지 않은 것만 잇는다.
    carry 는 앞쪽 끝까지 이어진 열들 [(종류, 머리글 자리, 이 쪽 줄 간격)]. 이 쪽 끝까지 이어진 것으로 바꿔 넣는다.
    """
    lines = []
    for i, (text, boxes, _) in enumerate(blocks):
        start = 0
        for part in text.split("\n"):
            box = _bbox(boxes[start:start + len(part)])
            if part.strip() and box is not None:
                lines.append((i, start, part, box, column_kind(part)))
            start += len(part) + 1
    lines.sort(key=lambda x: x[3].y0)
    found: dict[int, dict[int, str]] = {}
    lowest = max((x[3].y1 for x in lines), default=0)
    ended = []
    heads = []
    for _, _, _, head, kind in lines:
        if not kind or any(abs(f.x0 - head.x0) < 1 and abs(f.y0 - head.y0) < 1 for f in forms or ()):
            continue
        if not _beside_value(head, kind, lines):
            heads.append((head, kind, False))
        elif forms is not None:
            forms.append(head)
    heads += [(head, kind, True) for kind, head in carry or ()]
    def in_row(box: fitz.Rect) -> bool:
        return any(abs((x[3].y0 + x[3].y1) - (box.y0 + box.y1)) < box.height * 0.6 and (x[3].x0 >= box.x1 or x[3].x1 <= box.x0) for x in lines)

    def under(at: int, head: fitz.Rect) -> list[str]:
        """lines 의 at 번째부터 그 열에 있는 글 둘."""
        out: list[str] = []
        for _, _, part, box, other in lines[at:]:
            if min(box.x1, head.x1 + head.height) - max(box.x0, head.x0 - head.height) > 0.5 * min(box.width, head.width):
                out.append(part)
                if other or len(out) > 1:
                    break
        return out

    for head, kind, before in heads:
        bottom, tall, near, above, odd, over, done = head.y1, head.height, False, None, [], "", True
        for at, (i, start, part, box, other) in enumerate(lines):
            if (not before and box.y0 < head.y1 - 1) or min(box.x1, head.x1 + tall) - max(box.x0, head.x0 - tall) <= 0.5 * min(box.width, head.width):
                continue
            named = next(column_pieces(kind, part), None) is not None
            if before and not near:            # 앞쪽에서 이어진 열: 쪽 머리말을 지나 첫 이름이 나온 곳부터
                if other:
                    done = False
                    break
                if not named:
                    above, over = box, part
                    continue
                if above is not None and box.y0 - above.y1 < 2 * tall and starts_table(
                        [x[2] for x in lines if abs((x[3].y0 + x[3].y1) - (above.y0 + above.y1)) < tall], [(kind, over)], under(at, head)):
                    done = False
                    break                  # 바로 위에 다른 머리글이 있는 새 표
                bottom, near = box.y0, True
            if other or box.y0 - bottom > 8 * tall:
                done = False
                break                      # 다른 표의 머리글이거나 멀리 떨어진 글
            if not named and near and starts_table([x[2] for x in lines if abs((x[3].y0 + x[3].y1) - (box.y0 + box.y1)) < tall], [(kind, part)], under(at + 1, head)):
                done = False
                break                      # 바로 아래에 이어진 다른 표
            if not named and kind in ("name", "person") and len(part.strip()) > 12 and re.search("[가-힣]", part) and not in_row(box) and not goes_on(kind, under(at + 1, head)):
                done = False
                break                      # 표가 끝나고 본문이 이어진다
            if named:
                found.setdefault(i, {})[start] = kind
                if passed is not None:
                    passed.append((kind, part, i, start))       # 한 칸에 여럿이면 그중에도 있을 수 있다
                near = True
                if passed is not None:
                    passed += [x[:4] for x in odd]              # 이름과 이름 사이에 낀 것만. 표 아래의 글은 아니다
                odd = []
            else:
                odd.append((kind, part, i, start, in_row(box)))
            bottom = box.y1
        if passed is not None and (near or not before):
            passed += [x[:4] for x in odd if x[4]]      # 옆 칸에도 글이 있으면 표의 줄이다
        if done:
            if near and lowest - bottom < 6 * tall:
                ended.append((kind, head))
    if carry is not None:
        carry[:] = ended
    return found


def _beside_value(head: fitz.Rect, kind: str, lines: list) -> bool:
    """'성명 | 홍길동' 처럼 바로 오른쪽에 값이 있으면 열 머리글이 아니라 양식의 이름표다."""
    right = [x for x in lines if x[3].x0 >= head.x1 - 1 and abs((x[3].y0 + x[3].y1) - (head.y0 + head.y1)) < head.height]
    if not right or not is_filled(kind, min(right, key=lambda x: x[3].x0)[2]):
        return False
    below = next((x for x in lines if x[3].y0 >= head.y1 - 1 and min(x[3].x1, head.x1) > max(x[3].x0, head.x0)), None)
    return below is None or next(column_pieces(kind, below[2]), None) is None      # 아래에 이름이 이어지면 열 머리글이다


def _bbox(boxes) -> fitz.Rect | None:
    r = fitz.Rect()
    for b in boxes:
        if b is not None and not b.is_empty:
            r |= b
    return None if r.is_empty else r


def _hits(page: fitz.Page, opts: MaskOptions, textpage: fitz.TextPage | None = None, carry: list | None = None, forms: list | None = None, passed: list | None = None):
    """(Match, 가릴 사각형 목록) 목록. 여러 줄에 걸친 항목은 줄마다 사각형을 만든다.

    남길 글자(생년월일의 '년·월·일' 등)는 가리지 않도록 그 앞뒤로 사각형을 나눈다.
    """
    hits = []
    blocks = list(_page_lines(page, textpage))
    texts = [b[0] for b in blocks]
    bounds = [_bbox(b[1]) for b in blocks]
    passed = [] if passed is None else passed
    columns = _columns(blocks, carry, forms, passed)
    if opts.guess:
        for kind, _, i, start in passed:
            columns.setdefault(i, {}).setdefault(start, kind)
    for i, (text, boxes, lines) in enumerate(blocks):
        prev = _left_neighbor(texts, bounds, i) if "\n" not in text else None
        matches = detect(text, opts, prev)
        for start, kind in columns.get(i, {}).items():
            for m in detect(text[start:].split("\n", 1)[0], opts, None, kind):
                if not any(m.start + start < o.end and o.start < m.end + start for o in matches):
                    matches.append(replace(m, start=m.start + start, end=m.end + start,
                                           mask_start=m.mask_start + start, mask_end=m.mask_end + start))
        for m in matches:
            s, e = (m.mask_start, m.mask_end) if opts.partial else (m.start, m.end)
            segments: list[fitz.Rect] = []
            current, current_line = None, None
            for ch, box, line in zip(text[s:e], boxes[s:e], lines[s:e]):
                if box is None or box.is_empty or ch in m.keep or line != current_line:
                    if current is not None:
                        segments.append(current)
                    current, current_line = None, line
                    if box is None or box.is_empty or ch in m.keep:
                        continue
                current = box if current is None else current | box
            if current is not None:
                segments.append(current)
            rects = []
            tallest = max((b.height for b in boxes[s:e] if b is not None), default=0)
            for rect in segments:
                flat = textpage is None and rect.height <= tallest * 1.1      # 기울거나 세로로 쓴 글은 제외
                if textpage is not None:
                    # OCR 의 글자 위치는 대략적이므로 조금 넉넉하게 가린다
                    rect += (-1, -1.5, 1, 1.5)
                elif rect.width > 1:
                    # 옆 글자가 함께 지워지지 않도록 좌우를 살짝 줄인다
                    rect.x0 += 0.3
                    rect.x1 -= 0.3
                rects.append(_Flat(rect) if flat else rect)
            if rects:
                hits.append((m, rects))
    return hits


def _ocr_hits(page: fitz.Page, opts: MaskOptions, carry: list | None = None, forms: list | None = None, first: int | None = None):
    """글자를 인식해 찾는다: (_hits 와 같은 목록, 쪽을 돌려 읽은 각도)."""
    textpage, sheet, back, angle = ocr.read(page, first)
    if not angle and not page.rotation:
        return _hits(sheet, opts, textpage, carry, forms), 0
    back = back * page.derotation_matrix           # 그림은 보이는 방향으로 읽지만, 글자의 자리는 회전 값을 빼고 적는다
    return [(m, [r * back for r in rects]) for m, rects in _hits(sheet, opts, textpage)], angle


def _squeeze(text: str) -> str:
    return "".join(text.split())


def _widget_values(page: fitz.Page) -> list[tuple[fitz.Rect, str]]:
    """입력 양식 칸의 자리와 그 칸에 표시되는 글 (값·선택 목록)."""
    out = []
    for w in page.widgets():
        parts = [w.field_value] if isinstance(w.field_value, str) else []
        for choice in w.choice_values or []:
            parts.extend(choice if isinstance(choice, (list, tuple)) else [choice])
        out.append((w.rect, _squeeze(" ".join(p for p in parts if isinstance(p, str)))))
    return out


def _in_widget(match, rects: list[fitz.Rect], widgets: list[tuple[fitz.Rect, str]]) -> bool:
    """찾은 글이 입력 양식 칸에 표시된 값인지. 칸 아래 쪽 본문에 적힌 글은 해당하지 않는다."""
    text = _squeeze(match.text)
    return any(
        text and text in value and all(r.intersects(rect) for r in rects)
        for rect, value in widgets
    )


def _pictures(page: fitz.Page) -> list[tuple[fitz.Rect, bytes]]:
    """글이 있는 쪽에서 글자를 읽어 볼 만한 그림의 자리와 내용값. 작은 아이콘과 가는 띠는 뺀다."""
    out = []
    for info in page.get_image_info(hashes=True):
        box = fitz.Rect(info["bbox"]) & page.rect * page.derotation_matrix
        if min(info["width"], info["height"]) >= 80 and min(box.width, box.height) >= 40 and abs(box) >= 0.03 * abs(page.rect):
            out.append((box, info["digest"]))
    return out


def _read_picture(page: fitz.Page, box: fitz.Rect, opts: MaskOptions):
    """쪽에서 그림이 놓인 자리만 그려 글자를 인식한다. 자리는 그림의 왼쪽 위 기준."""
    scale = 72 / ocr.DPI
    pix = page.get_pixmap(clip=box * page.rotation_matrix, dpi=ocr.DPI, annots=False)
    with fitz.open() as doc:
        sheet = doc.new_page(width=pix.width * scale, height=pix.height * scale)
        sheet.insert_image(sheet.rect, pixmap=pix)
        back = fitz.Matrix(1, 0, 0, 1, pix.x * scale, pix.y * scale) * page.derotation_matrix * fitz.Matrix(1, 0, 0, 1, -box.x0, -box.y0)
        return [(m, [fitz.Rect(r) * back for r in rects]) for m, rects in _ocr_hits(sheet, opts)[0]]


def _scan_page(page: fitz.Page, opts: MaskOptions, result: MaskResult):
    """쪽에서 가릴 곳을 찾는다. 스캔 쪽은 OCR 로 찾고 result 에 기록한다."""
    number = page.number + 1
    # 입력 양식 칸의 값은 _doc_extras 에서 칸 값 자체를 고치므로 여기서는 뺀다
    # (칸 아래에 깔린 쪽 본문의 글은 그대로 가린다)
    widgets = _widget_values(page)
    before, forms = list(result.open_columns), [r for n, r in result.form_labels if n == page.number]
    known = len(forms)
    passed: list = []
    hits = [h for h in _hits(page, opts, carry=result.open_columns, forms=forms, passed=passed) if not _in_widget(h[0], h[1], widgets)]
    has_text = bool(page.get_text().strip())

    if opts.ocr and not result.ocr_error and ocr.needs_ocr(page):
        try:
            seen, result.turns[number] = _ocr_hits(page, opts, before, forms, result.turns.get(number))
        except Exception as exc:  # OCR 을 못 써도 나머지 처리는 계속
            result.ocr_error = str(exc) or type(exc).__name__
        else:
            result.ocr_pages.append(number)
            result.open_columns = result.open_columns or before
            for m, rects in seen:
                if not any(r.intersects(x) for r in rects for _, old in hits for x in old):
                    hits.append((m, rects))
            has_text = True

    elif has_text:
        # 글이 있는 쪽에 붙인 신분증·통장 사본: 그 그림만 인식한다. 쪽마다 되풀이되는 그림(로고)은 한 번만
        for box, digest in _pictures(page):
            if not opts.ocr or result.ocr_error:
                if number not in result.unseen_pages:
                    result.unseen_pages.append(number)
                continue
            key = (digest, round(box.width), round(box.height), page.rotation)
            if key not in result.seen_pictures:
                try:
                    result.seen_pictures[key] = _read_picture(page, box, opts)
                except Exception as exc:
                    result.ocr_error = str(exc) or type(exc).__name__
                    continue
            if number not in result.ocr_pages:
                result.ocr_pages.append(number)
            for m, areas in result.seen_pictures[key]:
                rects = [r + (box.x0, box.y0, box.x0, box.y0) for r in areas]
                if not any(r.intersects(x) for r in rects for _, old in hits for x in old):
                    hits.append((m, rects))

    for kind, text, _, _ in passed:
        note_unsure(result, opts, kind, text, f"{number}쪽", detect(text, opts, None, kind))
    result.form_labels += [(page.number, r) for r in forms[known:]]
    if not has_text and page.get_image_info():
        result.image_only_pages.append(number)
    return hits


def _reveal(doc: fitz.Document) -> dict[int, tuple[str, fitz.Matrix]]:
    """숨은 글도 찾고 지울 수 있게 한다.

    - 꺼 둔 레이어(선택적 내용)를 모두 켠다 (화면에만 켜지고 파일의 기본 설정은 바뀌지 않음)
    - 잘라 낸 영역(CropBox) 밖의 글도 보이도록 쪽 영역을 MediaBox 전체로 넓힌다
    돌려주는 값: {쪽 번호: (파일에 적힌 CropBox, 원래 좌표 → 넓힌 좌표 변환)}. _restore 로 되돌린다.
    """
    try:
        for config in doc.layer_ui_configs():
            if config.get("type") in ("checkbox", "radiobox") and not config.get("on"):
                doc.set_layer_ui_config(config["number"], fitz.PDF_OC_ON)
    except Exception:  # 레이어 정보가 망가진 문서는 그대로 둔다
        pass
    state = {}
    for page in doc:
        crop, media = page.cropbox, page.mediabox
        kept = doc.xref_get_key(page.xref, "CropBox")
        if crop == media and kept[0] == "null":
            continue
        # 라이브러리로 고치면 종이(MediaBox)보다 조금 큰 CropBox 를 되돌리지 못하므로 적힌 값을 바로 바꾼다
        doc.xref_set_key(page.xref, "CropBox", "[%g %g %g %g]" % tuple(media))
        # 글자 좌표는 (회전 전) 보이는 영역의 왼쪽 위 기준이므로 넓히면 그만큼 옮겨진다. crop 의 세로는 종이 위쪽에서 잰 값이다
        state[page.number] = (kept[1], fitz.Matrix(1, 0, 0, 1, max(0, crop.x0 - media.x0), max(0, crop.y0)))
    return state


def _restore(doc: fitz.Document, state: dict[int, tuple[str, fitz.Matrix]]) -> None:
    for number, (crop, _) in state.items():
        doc.xref_set_key(doc.page_xref(number), "CropBox", crop)


def _to_revealed(state, number: int, rects) -> list[fitz.Rect]:
    """원래 쪽 좌표(미리보기 좌표)를 넓힌 쪽 좌표로."""
    matrix = state[number][1] if number in state else fitz.Identity
    return [fitz.Rect(r) * matrix for r in rects]


def _mask_value(text: str, opts: MaskOptions):
    matches = detect(text, opts)
    return matches, (mask_text(text, matches, opts.partial) if matches else text)


def _set_field_key(doc: fitz.Document, xref: int, key: str, value: str) -> None:
    """입력 칸(또는 그 칸이 속한 상위 칸)에 있는 key 값을 바꾼다."""
    seen = set()
    while xref and xref not in seen:
        seen.add(xref)
        if doc.xref_get_key(xref, key)[0] != "null":
            doc.xref_set_key(xref, key, value)
            return
        kind, parent = doc.xref_get_key(xref, "Parent")
        xref = int(parent.split()[0]) if kind == "xref" else 0


def _xfa_text(doc: fitz.Document, root: int) -> str:
    out = []
    for ref in re.findall(r"(\d+) 0 R", doc.xref_get_key(root, "AcroForm/XFA")[1]):
        try:
            out.append(re.sub(r"<[^>]*>", "\n", (doc.xref_stream(int(ref)) or b"").decode("utf-8", "replace")))
        except Exception:
            pass
    return "\n".join(out)


def _doc_extras(doc: fitz.Document, opts: MaskOptions, result: MaskResult, apply: bool) -> int:
    """쪽 본문 밖에 숨은 개인정보 (메모, 입력 양식, 링크, 책갈피, 첨부 파일, 문서 정보).

    apply=True 면 가리거나 지운다. 첨부 파일처럼 내용을 검사할 수 없는 것은 지우고 알린다.
    돌려주는 값: 지우지 못하고 남은 첨부 파일 수.
    """

    def record(page_no: int, where: str, matches) -> None:
        for m in matches:
            result.findings.append(Finding(page_no, m.kind, _preview(m.text), where))

    attachments = 0
    for page in doc:
        n = page.number + 1
        for annot in list(page.annots() or []):
            if annot.type[0] == fitz.PDF_ANNOT_FILE_ATTACHMENT:
                attachments += 1
                if apply:
                    page.delete_annot(annot)
                continue
            if apply and annot.type[0] in (fitz.PDF_ANNOT_STAMP, fitz.PDF_ANNOT_FREE_TEXT, fitz.PDF_ANNOT_WATERMARK):
                # 도장처럼 쪽 위에 따로 그린 글은 검은 칸으로 덮여도 파일에 남으므로 통째로 지운다
                try:
                    drawn = detect(annot.get_text("text"), opts)
                except Exception:
                    drawn = []
                if drawn and not detect(annot.info.get("content") or "", opts):
                    record(n, f"{n}쪽 도장·글상자", drawn)
                    page.delete_annot(annot)
                    continue
            info, changed = annot.info, {}
            for key in ("content", "title", "subject"):
                matches, masked = _mask_value(info.get(key) or "", opts)
                if matches:
                    record(n, f"{n}쪽 메모", matches)
                    changed[key] = masked
            if apply and changed:
                doc.xref_set_key(annot.xref, "RV", "null")            # 꾸밈까지 적은 같은 글
                annot.set_info(**changed)
                try:
                    annot.update()
                except Exception:
                    pass
        for widget in list(page.widgets() or []):
            changed = False
            if apply:
                _set_field_key(doc, widget.xref, "DV", "null")        # 처음 값: 고치기 전의 번호가 남아 있을 수 있다
            value = widget.field_value
            if isinstance(value, str):
                matches, masked = _mask_value(value, opts)
                if matches:
                    record(n, f"{n}쪽 입력 칸", matches)
                    widget.field_value, changed = masked, True
                    if apply:
                        _set_field_key(doc, widget.xref, "RV", "null")
            # 칸에 마우스를 올리면 보이는 설명
            matches, masked = _mask_value(widget.field_label or "", opts)
            if matches:
                record(n, f"{n}쪽 입력 칸 설명", matches)
                if apply:
                    _set_field_key(doc, widget.xref, "TU", fitz.get_pdf_str(masked))
            # 목록 상자·콤보 상자의 선택 항목
            choices, choices_changed = [], False
            for choice in widget.choice_values or []:
                items = list(choice) if isinstance(choice, (list, tuple)) else [choice]
                for i, item in enumerate(items):
                    if isinstance(item, str):
                        matches, items[i] = _mask_value(item, opts)
                        if matches:
                            record(n, f"{n}쪽 입력 칸 선택 항목", matches)
                            choices_changed = True
                choices.append(items if isinstance(choice, (list, tuple)) else items[0])
            if choices_changed and apply:
                _set_field_key(doc, widget.xref, "Opt", "[" + " ".join(
                    "[" + " ".join(fitz.get_pdf_str(i) for i in c) + "]" if isinstance(c, list)
                    else fitz.get_pdf_str(c) for c in choices) + "]")
            if apply and changed:
                widget.update()
        if apply and doc.xref_get_key(page.xref, "Thumb")[0] != "null":
            # 쪽 축소 그림에는 가리기 전의 모습이 그대로 들어 있다
            doc.xref_set_key(page.xref, "Thumb", "null")
        for link in page.get_links():
            matches, _ = _mask_value(link.get("uri") or link.get("file") or "", opts)
            if matches:
                record(n, f"{n}쪽 링크", matches)
                if apply:
                    page.delete_link(link)

    toc = doc.get_toc(simple=False)
    new_toc, toc_changed = [], False
    for item in toc:
        matches, masked = _mask_value(item[1], opts)
        if matches:
            record(item[2] if item[2] > 0 else 0, "책갈피", matches)
            toc_changed = True
        new_toc.append([item[0], masked, *item[2:]])
    if apply and toc_changed:
        doc.set_toc(new_toc)

    metadata = doc.metadata or {}
    new_meta, meta_changed = {}, False
    for key, value in metadata.items():
        if key in ("format", "encryption") or not isinstance(value, str):
            continue
        matches, masked = _mask_value(value, opts)
        if matches:
            record(0, "문서 정보", matches)
            meta_changed = True
        new_meta[key] = masked
    if apply and meta_changed and not opts.clear_metadata:
        doc.set_metadata(new_meta)

    attachments += doc.embfile_count()
    root = doc.pdf_catalog()
    linked = doc.xref_get_key(root, "AF")[0] != "null"
    if linked and not attachments:
        attachments = 1
    form = doc.xref_get_key(root, "AcroForm")
    if apply:
        doc.xref_set_key(root, "AF", "null")               # 첨부를 가리키는 또 다른 길
        if form[0] != "null" and doc.xref_get_key(root, "AcroForm/XFA")[0] != "null":
            doc.xref_set_key(root, "AcroForm/XFA", "null")  # 입력값이 한 벌 더 들어 있다
    elif form[0] != "null" and doc.xref_get_key(root, "AcroForm/XFA")[0] != "null":
        record(0, "입력 양식", detect(_xfa_text(doc, root), opts))
    if doc.xref_get_key(root, "StructTreeRoot")[0] != "null":
        # 화면 낭독기용 대체 글
        for xref in range(1, doc.xref_length()):
            for key in ("Alt", "ActualText", "E", "T"):
                kind, value = doc.xref_get_key(xref, key)
                if kind != "string" or (key in "ET" and doc.xref_get_key(xref, "S")[0] == "null"):
                    continue
                matches, masked = _mask_value(value, opts)
                if matches:
                    record(0, "대체 글", matches)
                    if apply:
                        doc.xref_set_key(xref, key, fitz.get_pdf_str(masked))
            # 다른 항목 안에 끼워 적은 대체 글
            body = doc.xref_object(xref)
            if "/Alt" in body or "/ActualText" in body or ("/T" in body and "/StructElem" in body):
                def inline(m: re.Match) -> str:
                    matches, masked = _mask_value(m.group(2), opts)
                    record(0, "대체 글", matches)
                    return m.group(1) + masked + m.group(3) if matches else m.group(0)

                def coded(m: re.Match) -> str:
                    digits = re.sub(r"\s", "", m.group(2))
                    raw = bytes.fromhex(digits + "0" * (len(digits) % 2))
                    text = raw[2:].decode("utf-16-be", "replace") if raw[:2] == b"\xfe\xff" else raw.decode("latin-1")
                    matches, masked = _mask_value(text, opts)
                    record(0, "대체 글", matches)
                    return m.group(1) + fitz.get_pdf_str(masked) if matches else m.group(0)

                new = re.sub(r"(/(?:Alt|ActualText|T|E)\s*\()((?:\\.|[^\\()])*)(\))", inline, body)
                new = re.sub(r"(/(?:Alt|ActualText|T|E)\s*)<([0-9A-Fa-f\s]+)>", coded, new)
                if apply and new != body:
                    doc.update_object(xref, new)
    if apply:
        for name in doc.embfile_names():
            doc.embfile_del(name)
    if attachments:
        result.notes.append(
            f"첨부 파일 {attachments}개를 지웠습니다 (안의 내용을 검사할 수 없어서)." if apply
            else f"첨부 파일 {attachments}개가 들어 있습니다. 마스킹하면 지웁니다."
        )
    return 0 if apply else attachments


def scan_pdf(
    path: str | Path, opts: MaskOptions | None = None, password: str | None = None
) -> MaskResult:
    """파일을 바꾸지 않고 탐지만 한다."""
    opts = opts or MaskOptions()
    path = Path(path)
    result = MaskResult(source=path, output=None)
    with fitz.open(path) as doc:
        if doc.needs_pass and not doc.authenticate(password or ""):
            raise PermissionError("암호가 걸린 PDF 입니다. 올바른 암호가 필요합니다.")
        result.pages = doc.page_count
        _doc_extras(doc, opts, result, apply=False)
        state = _reveal(doc)
        for page in doc:
            back = ~state[page.number][1] if page.number in state else fitz.Identity
            for m, rects in _scan_page(page, opts, result):
                # 미리보기는 원래 쪽 영역(CropBox) 좌표를 쓴다
                result.findings.append(Finding(page.number + 1, m.kind, _preview(m.text),
                                               rects=tuple(tuple(r * back) for r in rects)))
    return result


def mask_pdf(
    src: str | Path,
    dst: str | Path,
    opts: MaskOptions | None = None,
    password: str | None = None,
    overrides: dict | None = None,
) -> MaskResult:
    """src 의 개인정보를 가려 dst 로 저장한다. 원본은 바꾸지 않는다.

    overrides: 미리보기에서 사람이 고친 내용. {쪽 번호(0부터): {"exclude": [사각형], "add": [사각형]}}
    exclude 와 겹치는 탐지는 가리지 않고, add 영역은 무조건 가린다.
    """
    opts = opts or MaskOptions()
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        raise ValueError("원본 파일을 덮어쓸 수 없습니다. 다른 저장 위치를 지정하세요.")

    result = MaskResult(source=src, output=dst)
    doc = fitz.open(src)
    try:
        if doc.needs_pass and not doc.authenticate(password or ""):
            raise PermissionError("암호가 걸린 PDF 입니다. 올바른 암호가 필요합니다.")
        result.pages = doc.page_count
        done: dict[int, list[fitz.Rect]] = {}
        spared: dict[int, list[fitz.Rect]] = {}        # 사람이 가리지 않기로 한 자리
        before: dict[int, set[str]] = {}               # 쪽마다 찾은 원래 값
        # 본문을 가리기 전에 메모·입력 칸·링크·책갈피·첨부 파일부터 처리한다
        _doc_extras(doc, opts, result, apply=True)

        overrides = overrides or {}
        sure = replace(opts, guess=False)      # 이름을 지운 표는 짐작이 달라지므로, 다시 볼 때는 짐작하지 않는다
        # 꺼 둔 레이어·잘라 낸 영역 밖의 글도 찾아 지운다 (저장 전에 쪽 영역은 되돌림)
        state = _reveal(doc)
        for page in doc:
            override = overrides.get(page.number) or {}
            excluded = _to_revealed(state, page.number, override.get("exclude", []))
            manual = _to_revealed(state, page.number, override.get("add", []))
            done[page.number] = rects = []
            is_ocr = clean = False
            # 스캔 쪽은 가린 뒤 다시 인식해서, 처음에 놓친 것이 보이면 또 가린다
            for attempt in range(MAX_OCR_PASSES):
                scratch = result if attempt == 0 else MaskResult(source=src, output=None, turns=result.turns)
                hits = [h for h in _scan_page(page, opts if attempt == 0 else sure, scratch) if not _all_covered(h[1], rects)]
                is_ocr = page.number + 1 in result.ocr_pages
                if attempt == 0:
                    # 사람이 뺀 곳은 이미 처리된 자리로 본다 (가리지 않고 재검사에서도 세지 않음).
                    # 찾은 자리와 거의 같은 것만 인정한다. 다른 설정으로 검사했을 때의 자리가 지금 찾은 값을 덮지 않게.
                    left = [h for h in hits if h[1] and all(any(_same_place(r, e) for e in excluded) for r in h[1])]
                    result.skipped += len(left)
                    rects.extend(r for h in left for r in h[1])
                    spared[page.number] = [r for h in left for r in h[1]]
                    hits = [h for h in hits if not any(h is x for x in left)]
                if not hits and (attempt or not manual):
                    clean = True
                    break
                marks: list[fitz.Rect] = []
                before.setdefault(page.number, set()).update(_squeeze(m.text) for m, _ in hits)
                for m, match_rects in hits:
                    marks.extend(match_rects)
                    rects.extend(match_rects)
                    result.findings.append(Finding(page.number + 1, m.kind, _preview(m.text)))
                if attempt == 0 and manual:
                    # 찾기를 마친 뒤에 더한다. 먼저 지우면 상자에 일부만 걸친 번호가 망가져 나머지를 못 찾고 남긴다.
                    _clear_under(page, manual, result)
                    for rect in manual:
                        marks.append(rect)
                        result.findings.append(Finding(page.number + 1, MANUAL_KIND, "직접 지정", f"{page.number + 1}쪽"))
                    rects.extend(manual)
                _redact(page, marks, opts.color)
                if not is_ocr:
                    break  # 글자 정보가 있는 쪽은 저장 후 재검사로 확인
            if is_ocr and not clean:
                scratch = MaskResult(source=src, output=None, turns=result.turns)
                result.remaining += sum(
                    not _all_covered(r, rects) for _, r in _scan_page(page, sure, scratch)
                )

        for page in doc:
            _drop_actual_text(page)
        _restore(doc, state)
        if opts.clear_metadata:
            doc.set_metadata({})
            doc.del_xml_metadata()

        dst.parent.mkdir(parents=True, exist_ok=True)
        # garbage=4: 지워진 객체를 파일에서 완전히 제거
        doc.save(dst, garbage=4, deflate=True, encryption=fitz.PDF_ENCRYPT_NONE)
    finally:
        doc.close()

    # 저장된 결과를 다시 열어 남은 개인정보가 없는지 확인 (스캔 쪽은 위에서 이미 확인)
    result.remaining += _count_remaining(dst, replace(opts, ocr=False), done, spared, before, result.form_labels)
    return result


def _same_place(a: fitz.Rect, b: fitz.Rect) -> bool:
    both = abs(a & b)
    return both > 0 and both / (abs(a) + abs(b) - both) >= 0.9


def _clear_under(page: fitz.Page, manual: list[fitz.Rect], result: MaskResult) -> None:
    """직접 더한 자리에 걸친 도장·서명 주석과 입력 칸을 지운다. 이런 것은 쪽 내용 위에 따로 그려져 검은 칸으로 덮이지 않는다."""
    def touched(rect) -> bool:
        return any(rect.intersects(m) for m in manual)

    removed = 0
    annot = page.first_annot
    while annot:
        if annot.type[0] != fitz.PDF_ANNOT_REDACT and touched(annot.rect):
            annot = page.delete_annot(annot)
            removed += 1
        else:
            annot = annot.next
    widget = page.first_widget
    while widget:
        if touched(widget.rect):
            widget = page.delete_widget(widget)
            removed += 1
        else:
            widget = widget.next
    if removed:
        result.notes.append(f"{page.number + 1}쪽: 직접 더한 자리에 걸친 도장·서명·메모·입력 칸 {removed}개를 지웠습니다.")
    curves = [d["rect"] for d in page.get_drawings() if any(i[0] == "c" for i in d["items"])]
    if any(r.intersects(m) and not m.contains(r) for r in curves for m in manual):
        result.notes.append(f"{page.number + 1}쪽: 선으로 그린 그림(서명 등)이 상자 밖으로 나가 있어, 가린 부분도 파일 안에 남아 있을 수 있습니다. "
                            "그림 전체를 덮게 상자를 넓혀 다시 가려 주세요.")


def _covered(rect: fitz.Rect, done: list[fitz.Rect]) -> bool:
    """이미 가린 자리인지. OCR 이 검은 상자를 글자로 잘못 읽는 경우를 걸러 낸다."""
    area = abs(rect)
    return area <= 0 or max((abs(rect & r) for r in done), default=0) / area >= 0.5


def _all_covered(rects: list[fitz.Rect], done: list[fitz.Rect]) -> bool:
    return all(_covered(r, done) for r in rects)


def _count_remaining(path: Path, opts: MaskOptions, done: dict[int, list[fitz.Rect]], spared: dict[int, list[fitz.Rect]],
                     before: dict[int, set[str]], forms: list = ()) -> int:
    """결과 파일에 아직 남아 있는 개인정보 건수 (사람이 뺀 자리는 제외, 메모·첨부 등 포함).

    글자를 인식하지 않고 파일에 든 글만 보므로, 검은 칸 아래라도 글이 있으면 덜 지워진 것이다."""
    scratch = MaskResult(source=path, output=None, form_labels=list(forms))
    with fitz.open(path) as doc:
        left = _doc_extras(doc, opts, scratch, apply=False) + len(scratch.findings)
        _reveal(doc)  # 가릴 때와 같은 좌표·같은 범위로 검사
        for page in doc:
            hits = _scan_page(page, replace(opts, guess=False), scratch)
            if opts.guess:                     # 이름을 지운 표는 짐작이 달라진다. 처음에 찾았던 값이 남았을 때만 센다
                known = {(m.start, m.text) for m, _ in hits}
                hits += [(m, r) for m, r in _hits(page, opts) if m.kind == "name" and (m.start, m.text) not in known
                         and _squeeze(m.text) in before.get(page.number, ())]
            for m, r in hits:
                if _all_covered(r, spared.get(page.number, [])):
                    continue
                # 일부만 가리면 남긴 글자끼리 이어져 또 찾힌다 ('홍길동' → '홍동'). 원래 값 그대로인 것만 덜 지워진 것이다
                if opts.partial and _squeeze(m.text) not in before.get(page.number, ()) and _all_covered(r, done.get(page.number, [])):
                    continue
                left += 1
        return left


def is_supported(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED


def mask_file(src, dst, opts: MaskOptions | None = None, password: str | None = None,
              overrides: dict | None = None) -> MaskResult:
    """파일 종류(PDF·엑셀·한글·워드·파워포인트)에 맞는 방법으로 마스킹한다. overrides 는 PDF 에만 쓴다."""
    return _tell_unsure(_mask_any(src, dst, opts, password, overrides))


def _mask_any(src, dst, opts, password, overrides) -> MaskResult:
    suffix = Path(src).suffix.lower()
    if suffix == ".pdf":
        return mask_pdf(src, dst, opts, password, overrides)
    if suffix == ".hwpx":
        from .hwpx import mask_hwpx

        return mask_hwpx(src, dst, opts)
    if suffix in (".docx", ".docm", ".pptx", ".pptm"):
        from .office import mask_office

        return mask_office(src, dst, opts)
    if suffix in SUPPORTED:
        from .excel import mask_xlsx

        return mask_xlsx(src, dst, opts)
    raise ValueError(_unsupported(suffix))


def scan_file(src, opts: MaskOptions | None = None, password: str | None = None) -> MaskResult:
    """파일을 바꾸지 않고 탐지만 한다."""
    return _tell_unsure(_scan_any(src, opts, password))


def _scan_any(src, opts, password) -> MaskResult:
    suffix = Path(src).suffix.lower()
    if suffix == ".pdf":
        return scan_pdf(src, opts, password)
    if suffix == ".hwpx":
        from .hwpx import scan_hwpx

        return scan_hwpx(src, opts)
    if suffix in (".docx", ".docm", ".pptx", ".pptm"):
        from .office import scan_office

        return scan_office(src, opts)
    if suffix in SUPPORTED:
        from .excel import scan_xlsx

        return scan_xlsx(src, opts)
    raise ValueError(_unsupported(suffix))


def _unsupported(suffix: str) -> str:
    if suffix == ".xls":
        return "옛 엑셀 형식(.xls)은 지원하지 않습니다. 엑셀에서 .xlsx 로 다시 저장한 뒤 시도하세요."
    if suffix in (".doc", ".ppt"):
        return f"옛 형식({suffix})은 지원하지 않습니다. 워드·파워포인트에서 {suffix}x 로 다시 저장한 뒤 시도하세요."
    if suffix == ".hwp":
        return "옛 한글 형식(.hwp)은 지원하지 않습니다. 한글에서 '다른 이름으로 저장' → hwpx 로 저장한 뒤 시도하세요."
    return f"지원하지 않는 파일 형식입니다: {suffix or '(확장자 없음)'}"


def default_output_path(src: str | Path, out_dir: str | Path | None = None) -> Path:
    src = Path(src)
    folder = Path(out_dir) if out_dir else src.parent
    return folder / f"{src.stem}_마스킹{src.suffix}"
