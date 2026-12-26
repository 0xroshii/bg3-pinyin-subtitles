"""Larian .loca text tables: "LOCA", entry count, text offset, 70-byte entries, then the texts."""
from __future__ import annotations

import struct

MAGIC = b"LOCA"
HEADER = struct.Struct("<4sII")
ENTRY = struct.Struct("<64sHI")  # handle, version, text length including the closing NUL


class LocaError(Exception):
    pass


class Loca:
    def __init__(self, data: bytes):
        if len(data) < HEADER.size or data[:4] != MAGIC:
            raise LocaError("not a .loca file")
        _, count, start = HEADER.unpack_from(data)
        if start != HEADER.size + count * ENTRY.size or start > len(data):
            raise LocaError("unexpected .loca layout")
        self.entries: list[tuple[bytes, int, bytes]] = []  # raw key field, version, text + NUL
        position = start
        for key, version, length in ENTRY.iter_unpack(data[HEADER.size:start]):
            text = data[position:position + length]
            if len(text) != length or not text.endswith(b"\0"):
                raise LocaError("damaged .loca text block")
            self.entries.append((key, version, text))
            position += length
        if position != len(data):
            raise LocaError("trailing data in .loca file")

    @staticmethod
    def handle(key: bytes) -> str:
        return key.split(b"\0")[0].decode("ascii")

    def texts(self) -> dict[str, str]:
        return {self.handle(key): text[:-1].decode("utf-8") for key, _, text in self.entries}

    def set_text(self, index: int, value: str) -> None:
        key, version, _ = self.entries[index]
        self.entries[index] = (key, version, value.encode("utf-8") + b"\0")

    def to_bytes(self) -> bytes:
        start = HEADER.size + len(self.entries) * ENTRY.size
        out = [HEADER.pack(MAGIC, len(self.entries), start)]
        out += [ENTRY.pack(key, version, len(text)) for key, version, text in self.entries]
        out += [text for _, _, text in self.entries]
        return b"".join(out)


def make_loca(rows) -> bytes:
    """Build a .loca from ``[(handle, version, text), ...]``."""
    empty = Loca(HEADER.pack(MAGIC, 0, HEADER.size))
    empty.entries = [(h.encode().ljust(64, b"\0"), v, t.encode("utf-8") + b"\0") for h, v, t in rows]
    return empty.to_bytes()
