"""Shared fixtures. Everything here is made up: the repo contains no game data."""
import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import game_files  # noqa: E402
from fonts import PINYIN_TONE_VOWELS  # noqa: E402
from loca import make_loca  # noqa: E402
from lsf import make_lsf  # noqa: E402
from lspk import write_pak  # noqa: E402
from pinyin_text import PinyinConverter  # noqa: E402

LATIN = "".join(map(chr, range(33, 127)))
VOWELS = PINYIN_TONE_VOWELS + PINYIN_TONE_VOWELS.upper()


def handle(number):
    return f"h00000000g0000g0000g0000g{number:012d}"


SPOKEN, CHOICE, ITEM, BOOK, ORPHAN, NO_CJK = map(handle, range(1, 7))
ENGLISH = [(SPOKEN, 1, "We leave <i>now</i>, [GEN_Name_ab-12]."), (CHOICE, 2, "[PERSUASION] Put it down.<br>"),
           (ITEM, 1, "Deals <LSTag Tooltip=\"Fire\">Fire</LSTag> damage [1]."), (BOOK, 1, "A diary."),
           (NO_CJK, 1, "...")]
CHINESE = [(SPOKEN, 1, "我们<i>现在</i>走，[GEN_Name_ab-12]。"), (CHOICE, 2, "[游说] 放下它。<br>"),
           (ITEM, 1, "造成<LSTag Tooltip=\"Fire\">火焰</LSTag>伤害[1]。"), (BOOK, 1, "一本日记。"),
           (ORPHAN, 1, "你好。"), (NO_CJK, 1, "...")]


def make_font(chars, family="Test"):
    """A minimal TrueType font: a square for each of ``chars``."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    names = {ord(c): f"g{ord(c)}" for c in sorted(set(chars))}
    glyphs = {}
    for name in [".notdef", *names.values()]:
        pen = TTGlyphPen(None)
        pen.moveTo((0, 0)), pen.lineTo((0, 500)), pen.lineTo((500, 500)), pen.closePath()
        glyphs[name] = pen.glyph()
    builder = FontBuilder(1000)
    builder.setupGlyphOrder(list(glyphs))
    builder.setupCharacterMap(names)
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({name: (500, 0) for name in glyphs})
    builder.setupHorizontalHeader()
    builder.setupNameTable({"familyName": family, "styleName": "Regular"})
    builder.setupPost()
    data = io.BytesIO()
    builder.font.save(data)
    return data.getvalue()


def put(game, path, files, priority=0):
    target = game / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(write_pak(files, priority))


@pytest.fixture(scope="session")
def converter():
    return PinyinConverter()


@pytest.fixture
def make_game(tmp_path):
    def make(chinese=CHINESE, english=ENGLISH, latin=LATIN + VOWELS, name="game"):
        game = tmp_path / name
        (game / "bin").mkdir(parents=True)
        (game / "bin" / "bg3").write_bytes(b"not a program")
        put(game, "Data/Gustav.pak", {
            "Mods/GustavDev/Story/DialogsBinary/Act1/talk.lsf": make_lsf([SPOKEN, CHOICE, NO_CJK]),
            "Mods/GustavDev/Localization/Act1_Books.lsf": make_lsf([BOOK])})
        put(game, "Data/Shared.pak", {"Mods/SharedDev/Story/DialogsBinary/other.lsf": make_lsf([ORPHAN])})
        fonts = {path: make_font(latin) for path in game_files.PRIMARY_FONTS.values()}
        fonts[game_files.FALLBACK_FONTS["Quadraat Offc Pro"]] = make_font(LATIN)
        fonts[game_files.FALLBACK_FONTS["Noto Serif SC"]] = make_font(latin + "你好我们", "Noto Serif SC")
        put(game, "Data/Game.pak", fonts)
        for language, rows in (("English", english), ("Chinese", chinese)):
            if rows is not None:
                folder = f"Localization/{language}"
                put(game, f"Data/{folder}/{language}.pak", {
                    f"{folder}/{language.lower()}.loca": make_loca(rows),
                    f"{folder}/Gender/Female/{language.lower()}.loca": make_loca([])})
        return game
    return make
