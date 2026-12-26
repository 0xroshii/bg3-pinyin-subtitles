"""Glyph checks for the game's fonts, and renaming a replacement font to the family it replaces."""
from __future__ import annotations

import io

PINYIN_TONE_VOWELS = "āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜü"


class FontError(Exception):
    pass


class Font:
    def __init__(self, data: bytes):
        from fontTools.ttLib import TTFont, TTLibError

        if data[:4] not in (b"\x00\x01\x00\x00", b"true", b"OTTO"):
            raise FontError("not a standalone .ttf/.otf font (.ttc collections are not supported)")
        try:
            self._font = TTFont(io.BytesIO(data), lazy=True)
            self.cmap = self._font.getBestCmap() or {}
        except (TTLibError, KeyError) as error:
            raise FontError(f"unreadable font: {error}") from error
        self._glyphs = self._font.getGlyphSet()

    def has_glyph(self, char: str) -> bool:
        """True if the character is mapped and, unless it is a space, actually draws an outline."""
        from fontTools.pens.boundsPen import ControlBoundsPen

        name = self.cmap.get(ord(char))
        if name is None:
            return False
        if char.isspace():
            return True
        pen = ControlBoundsPen(self._glyphs)
        self._glyphs[name].draw(pen)
        return pen.bounds is not None

    def missing(self, chars) -> list[str]:
        return [c for c in sorted(set(chars)) if not self.has_glyph(c)]


def rename_family(data: bytes, family: str) -> bytes:
    """The same font under another family name, so the game's font lookup finds it."""
    from fontTools.ttLib import TTFont

    font = TTFont(io.BytesIO(data))
    postscript = family.replace(" ", "") + "-Regular"
    values = {1: family, 2: "Regular", 4: family, 6: postscript, 16: family, 17: "Regular"}
    for record in font["name"].names:
        if record.nameID in values:
            record.string = values[record.nameID]
    if "CFF " in font:
        font["CFF "].cff.fontNames = [postscript]
        font["CFF "].cff.topDictIndex[0].FamilyName = family
        font["CFF "].cff.topDictIndex[0].FullName = family
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()
