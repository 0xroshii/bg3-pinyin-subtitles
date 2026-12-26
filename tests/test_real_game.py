"""Checks against files of a real copy. Skipped unless BG3_GAME_DIR points to a game folder.

The folder may be a real installation or the stand-in built by tests/make_fake_game.py.
Nothing in it is changed.
"""
import os
from pathlib import Path

import pytest

import game_files
import lsf
from build_pinyin_subs import audit_fonts, build, load_sources
from fonts import Font
from game_data import GameData
from loca import Loca
from pinyin_text import CJK_RE

GAME = os.environ.get("BG3_GAME_DIR")
pytestmark = pytest.mark.skipif(not GAME, reason="BG3_GAME_DIR is not set")


@pytest.fixture(scope="module")
def game():
    return GameData(Path(GAME))


@pytest.fixture(scope="module")
def sources(game, tmp_path_factory):
    return load_sources(game, tmp_path_factory.mktemp("cache"), books=True, menus=True)


def test_every_loca_round_trips_byte_identical(sources):
    for name, data in {**sources.chinese, **sources.english}.items():
        assert Loca(data).to_bytes() == data, name


def test_every_dialogue_file_parses(game):
    names = [n for n in game.files if game_files.DIALOG_RE.search(n)]
    assert names
    for name in names:
        lsf.sections(game.read(name))


def test_fonts_cover_pinyin(game):
    assert audit_fonts(game, None) == set()
    for path in game_files.PRIMARY_FONTS.values():
        assert not Font(game.read(path)).missing("·")


@pytest.mark.parametrize("mode", "123")
def test_full_build(sources, converter, mode):
    result = build(sources, mode, converter, {})  # also checks tags and re-reads every rebuilt file
    assert result.lines > 100_000
    assert result.menu_lines > 40_000
    assert not set("ńňǹḿê") & result.new_chars
    if mode == "1":
        assert not [t for _, en, t in result.samples if CJK_RE.search(t.replace(en, "") if en else t)]
