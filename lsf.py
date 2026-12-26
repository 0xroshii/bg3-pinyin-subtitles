"""Just enough of Larian's binary .lsf resource format to list the text handles in a file.

A dialogue file and a voice-metadata file both name their lines by text handle
("h" + hex groups joined by "g"), so the node tree does not have to be rebuilt.
"""
from __future__ import annotations

import re
import struct

import lspk

MAGIC = b"LSOF"
HANDLE_RE = re.compile(rb"h[0-9a-f]{8}g[0-9a-f]{4}g[0-9a-f]{4}g[0-9a-f]{4}g[0-9a-f]{12}(?:_[0-9A-Za-z]+)?")


class LsfError(Exception):
    pass


def sections(data: bytes) -> dict[str, bytes]:
    """The unpacked sections of an .lsf file."""
    if data[:4] != MAGIC:
        raise LsfError("not an .lsf file")
    version = struct.unpack_from("<I", data, 4)[0]
    if not 5 <= version <= 7:
        raise LsfError(f"unsupported .lsf version {version}")
    position = 16  # magic, version, 64-bit engine version
    if version >= 6:
        sizes = struct.unpack_from("<10I", data, position)
        flags = data[position + 40]
        position += 48
        strings, keys, nodes, attributes, values = (sizes[i:i + 2] for i in range(0, 10, 2))
    else:
        sizes = struct.unpack_from("<8I", data, position)
        flags = data[position + 32]
        position += 40
        strings, nodes, attributes, values = (sizes[i:i + 2] for i in range(0, 8, 2))
        keys = (0, 0)
    method = flags & 0x0F
    out = {}
    for name, (size, on_disk) in (("strings", strings), ("nodes", nodes), ("attributes", attributes),
                                  ("values", values), ("keys", keys)):
        stored = on_disk or size
        raw = data[position:position + stored]
        position += stored
        if len(raw) != stored:
            raise LsfError("truncated .lsf file")
        if on_disk and method:
            if method == lspk.ZLIB:
                import zlib

                raw = zlib.decompress(raw)
            elif method == lspk.ZSTD:
                raw = lspk.zstd_decompress(raw)
            elif name == "strings":
                raw = lspk.lz4_block(raw, size)
            else:
                raw = lspk.lz4_frame(raw)
            if len(raw) != size:
                raise LsfError(f"wrong size for the {name} section")
        out[name] = raw
    if position != len(data):
        raise LsfError("unexpected .lsf layout")
    return out


def handles(data: bytes) -> set[str]:
    return {h.decode() for h in HANDLE_RE.findall(sections(data)["values"])}


def make_lsf(names) -> bytes:
    """An uncompressed version 7 file holding only the given handles, for tests."""
    values = b"".join(name.encode("ascii") + b"\0" for name in names)
    sizes = (0, 0, 0, 0, 0, 0, 0, 0, len(values), 0)
    return MAGIC + struct.pack("<IQ10II4x", 7, 0, *sizes, 0) + values
