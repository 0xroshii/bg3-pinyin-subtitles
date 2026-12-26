"""Larian .pak (LSPK version 18) reading and writing.

Layout as implemented by LSLib (PackageFormat.cs / PackageWriter.cs): "LSPK", a 36-byte header,
file data, then an LZ4-compressed table of 272-byte entries.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

MAGIC = b"LSPK"
VERSION = 18
HEADER = struct.Struct("<IQIBB16sH")  # version, table offset, table size, flags, priority, md5, parts
ENTRY = struct.Struct("<256sIHBBII")  # name, offset (48 bit), part, flags, size on disk, size
SOLID = 0x04
NONE, ZLIB, LZ4, ZSTD = range(4)


class PakError(Exception):
    pass


def lz4_block(data: bytes, size: int) -> bytes:
    from lz4 import block

    return block.decompress(data, uncompressed_size=size)


def lz4_frame(data: bytes) -> bytes:
    from lz4 import frame

    return frame.decompress(data)


def zstd_decompress(data: bytes) -> bytes:
    try:
        from compression import zstd  # Python 3.14+

        return zstd.decompress(data)
    except ImportError:
        import zstandard

        return zstandard.ZstdDecompressor().decompressobj().decompress(data)


class Pak:
    """An opened package. Only the header and file table are read up front."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        with open(self.path, "rb") as stream:
            head = stream.read(4 + HEADER.size)
            if len(head) < 4 + HEADER.size or head[:4] != MAGIC:
                raise PakError(f"Not a Larian package: {self.path}")
            version, offset, _, self.flags, self.priority, _, self.parts = HEADER.unpack_from(head, 4)
            if version != VERSION:
                raise PakError(f"{self.path.name} is package version {version}; only {VERSION} is supported")
            stream.seek(offset)
            count, packed = struct.unpack("<II", stream.read(8))
            table = lz4_block(stream.read(packed), count * ENTRY.size) if count else b""
        self.entries: dict[str, tuple[int, int, int, int, int]] = {}
        for name, low, high, part, flags, on_disk, size in ENTRY.iter_unpack(table):
            self.entries[name.split(b"\0")[0].decode("utf-8")] = (low | high << 32, part, flags, on_disk, size)

    def read_raw(self, name: str) -> bytes:
        offset, part, _, on_disk, _ = self.entries[name]
        path = self.path.with_name(f"{self.path.stem}_{part}{self.path.suffix}") if part else self.path
        with open(path, "rb") as stream:
            stream.seek(offset)
            data = stream.read(on_disk)
        if len(data) != on_disk:
            raise PakError(f"Truncated entry {name} in {path.name}")
        return data

    def read(self, name: str) -> bytes:
        if self.flags & SOLID:
            raise PakError(f"{self.path.name} is a solid package, which is not supported")
        _, _, flags, _, size = self.entries[name]
        data, method = self.read_raw(name), flags & 0x0F
        if method == NONE:
            return data
        if method == ZLIB:
            data = zlib.decompress(data)
        elif method == LZ4:
            data = lz4_block(data, size)
        elif method == ZSTD:
            data = zstd_decompress(data)
        else:
            raise PakError(f"Unknown compression {method} for {name}")
        if len(data) != size:
            raise PakError(f"Wrong size after unpacking {name}")
        return data


def write_pak(files: dict[str, bytes], priority: int = 0) -> bytes:
    """A single-part, LZ4-compressed package."""
    from lz4 import block

    body, table = bytearray(), bytearray()
    start = 4 + HEADER.size
    for name, data in files.items():
        encoded = name.encode("utf-8")
        if len(encoded) > 255:
            raise PakError(f"Name too long: {name}")
        packed, flags, size = data, NONE, 0  # stored entries record no unpacked size
        if data:
            squeezed = block.compress(data, store_size=False)
            if len(squeezed) < len(data):
                packed, flags, size = squeezed, 0x40 | LZ4, len(data)
        offset = start + len(body)
        table += ENTRY.pack(encoded, offset & 0xFFFFFFFF, offset >> 32, 0, flags, len(packed), size)
        body += packed + b"\xAD" * (-len(packed) % 64)
    listing = block.compress(bytes(table), store_size=False)
    header = HEADER.pack(VERSION, start + len(body), 8 + len(listing), 0, priority, b"\0" * 16, 1)
    return MAGIC + header + bytes(body) + struct.pack("<II", len(files), len(listing)) + listing
