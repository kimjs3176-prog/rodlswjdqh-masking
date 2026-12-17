# SPDX-License-Identifier: AGPL-3.0-or-later
"""옛 한글 문서(.hwp, 한글 5.0 형식)에서 글자를 꺼낸다. 파이썬 기본 기능만 쓴다.

.hwp 는 '복합 파일'(OLE/CFB) 안에 여러 흐름(stream)이 들어 있는 형식이다.
본문은 BodyText/Section0, Section1… 에 압축되어 있고, 그 안은 꼬리표(tag)가 붙은 기록의 나열이다.
문단 글자 기록(HWPTAG_PARA_TEXT)만 골라 읽는다. 표·글상자 안의 문단도 같은 기록으로 들어 있다.
암호가 걸렸거나 배포용으로 잠근 문서는 본문을 풀 수 없어 미리보기 글(PrvText, 앞부분만)을 읽는다.
"""

from __future__ import annotations

import struct
import zlib

CFB_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
END_OF_CHAIN = 0xFFFFFFFE
MAX_SECTORS = 1 << 20           # 망가진 파일에서 끝없이 돌지 않도록
MAX_SECTION_BYTES = 64 * 1024 * 1024
PARA_TEXT = 16 + 51             # HWPTAG_BEGIN + 51
# 글자 자리 하나만 차지하는 제어 문자. 나머지 32 미만은 8자리(16바이트)를 차지한다.
SINGLE_CONTROLS = {0, 10, 13, *range(24, 32)}


class Cfb:
    """복합 파일 읽기 (읽는 데 필요한 만큼만)."""

    def __init__(self, data: bytes):
        if len(data) < 512 or data[:8] != CFB_MAGIC:
            raise ValueError("복합 파일이 아닙니다")
        self.data = data
        sector_shift, mini_shift = struct.unpack_from("<HH", data, 30)
        if sector_shift not in (9, 12) or mini_shift != 6:
            raise ValueError("알 수 없는 복합 파일 형식")
        self.size, self.mini_size = 1 << sector_shift, 1 << mini_shift
        self.sectors = min(len(data) // self.size + 1, MAX_SECTORS)       # 이 파일에 있을 수 있는 구역 수
        (_, first_dir, _, self.cutoff, first_minifat, _, first_difat, difat_count) = struct.unpack_from("<8I", data, 44)

        difat = list(struct.unpack_from("<109I", data, 76))
        sector, per = first_difat, self.size // 4 - 1
        for _ in range(min(difat_count, self.sectors)):
            if sector >= END_OF_CHAIN:
                break
            block = struct.unpack_from(f"<{per + 1}I", self._sector(sector))
            difat += block[:per]
            sector = block[per]
        self.fat: list[int] = []
        for sector in difat:
            if sector < END_OF_CHAIN:
                self.fat += struct.unpack_from(f"<{self.size // 4}I", self._sector(sector))

        directory = self._chain(first_dir)
        self.streams: dict[str, tuple[int, int]] = {}       # 길 → (첫 구역, 크기)
        entries = [directory[i:i + 128] for i in range(0, len(directory) - 127, 128)]
        if not entries:
            raise ValueError("목록이 비어 있습니다")
        root_start, root_size = struct.unpack_from("<IQ", entries[0], 116)
        self.mini_stream = self._chain(root_start)[:root_size]
        minifat = self._chain(first_minifat)
        self.minifat = list(struct.unpack_from(f"<{len(minifat) // 4}I", minifat))

        seen = set()
        todo = [(struct.unpack_from("<I", entries[0], 76)[0], "")]
        while todo:
            index, prefix = todo.pop()
            if index >= len(entries) or index in seen:
                continue
            seen.add(index)
            entry = entries[index]
            name_len = struct.unpack_from("<H", entry, 64)[0]
            name = entry[:max(0, min(name_len, 64) - 2)].decode("utf-16-le", "ignore")
            kind = entry[66]
            left, right, child = struct.unpack_from("<3I", entry, 68)
            todo += [(left, prefix), (right, prefix)]
            if kind == 1:
                todo.append((child, f"{prefix}{name}/"))
            elif kind == 2:
                start, size = struct.unpack_from("<IQ", entry, 116)
                self.streams[prefix + name] = (start, size if self.size == 4096 else size & 0xFFFFFFFF)

    def _sector(self, number: int) -> bytes:
        start = (number + 1) * self.size
        block = self.data[start:start + self.size]
        if len(block) < self.size:
            raise ValueError("파일이 중간에 끊겼습니다")
        return block

    def _chain(self, sector: int) -> bytes:
        parts, count = [], 0
        while sector < END_OF_CHAIN:
            parts.append(self._sector(sector))
            count += 1
            if sector >= len(self.fat) or count > self.sectors:
                raise ValueError("구역 사슬이 잘못되었습니다")
            sector = self.fat[sector]
        return b"".join(parts)

    def read(self, path: str) -> bytes:
        start, size = self.streams[path]
        if size >= self.cutoff:
            return self._chain(start)[:size]
        parts, sector, count = [], start, 0
        while sector < END_OF_CHAIN and count * self.mini_size < min(size, len(self.mini_stream)):
            parts.append(self.mini_stream[sector * self.mini_size:(sector + 1) * self.mini_size])
            count += 1
            if sector >= len(self.minifat):
                raise ValueError("작은 구역 사슬이 잘못되었습니다")
            sector = self.minifat[sector]
        return b"".join(parts)[:size]


def _paragraph(payload: bytes) -> str:
    units = struct.unpack_from(f"<{len(payload) // 2}H", payload)
    out = bytearray()
    i = 0
    while i < len(units):
        code = units[i]
        if code >= 32:
            out += struct.pack("<H", code)
            i += 1
        elif code in SINGLE_CONTROLS:
            if code in (10, 13):
                out += b"\n\x00"
            i += 1
        else:                       # 탭·표·그림 자리 등: 8자리를 차지한다
            out += b" \x00"
            i += 8
    return out.decode("utf-16-le", "ignore")


def _section_text(data: bytes) -> str:
    parts = []
    pos = 0
    while pos + 4 <= len(data):
        head = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        tag, size = head & 0x3FF, head >> 20
        if size == 0xFFF:
            if pos + 4 > len(data):
                break
            size = struct.unpack_from("<I", data, pos)[0]
            pos += 4
        if tag == PARA_TEXT:
            parts.append(_paragraph(data[pos:pos + size]).rstrip("\n"))
        pos += size
    return "\n".join(parts)


def hwp_text(path: str) -> str:
    """.hwp 파일의 본문 글자. 읽을 수 없으면 ValueError 나 OSError."""
    with open(path, "rb") as f:
        cfb = Cfb(f.read())
    header = cfb.read("FileHeader") if "FileHeader" in cfb.streams else b""
    if not header.startswith(b"HWP Document File") or len(header) < 40:
        raise ValueError("한글 5.0 문서가 아닙니다")
    flags = struct.unpack_from("<I", header, 36)[0]
    compressed, locked = flags & 1, flags & 0b110          # 암호(2), 배포용(4)
    parts = []
    if not locked:
        sections = sorted((name for name in cfb.streams if name.startswith("BodyText/Section") and name[16:].isdigit()),
                          key=lambda name: int(name[16:]))
        for name in sections:
            data = cfb.read(name)
            if compressed:
                data = zlib.decompressobj(-15).decompress(data, MAX_SECTION_BYTES)     # 풀면 끝없이 커지는 파일을 막는다
            parts.append(_section_text(data))
    text = "\n".join(p for p in parts if p)
    if not text.strip() and "PrvText" in cfb.streams:
        text = cfb.read("PrvText").decode("utf-16-le", "ignore")
    return text
