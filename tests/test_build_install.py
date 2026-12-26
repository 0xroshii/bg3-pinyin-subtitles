"""The whole tool, run against a small made-up game folder."""
import os
import shutil
import sys
from pathlib import Path

import pytest
from conftest import (BOOK, CHINESE, CHOICE, ENGLISH, ITEM, LATIN, NO_CJK, ORPHAN, SPOKEN, VOWELS, handle, make_font)

import build_pinyin_subs
import installer
from loca import Loca
from lspk import Pak

ROOT = Path(installer.__file__).parent
NAME = "Localization/Chinese/chinese.loca"
LOOSE = f"Data/{NAME}"


@pytest.fixture(autouse=True)
def not_running(monkeypatch):
    monkeypatch.setattr(installer, "game_is_running", lambda: False)


@pytest.fixture
def run(monkeypatch, tmp_path):
    def run(game, *args):
        argv = ["build_pinyin_subs.py", "--game-dir", game, "--cache-dir", tmp_path / "cache",
                "--output", tmp_path / "out", *args]
        monkeypatch.setattr(sys, "argv", [str(a) for a in argv])
        build_pinyin_subs.main()
    return run


def snapshot(folder):
    return {str(p.relative_to(folder)): p.read_bytes() if p.is_file() else None for p in folder.rglob("*")}


def installed(game):
    return Loca((game / LOOSE).read_bytes()).texts()


def test_only_dialogue_changes(make_game, run, tmp_path):
    game = make_game()
    before = snapshot(game)
    run(game, "--mode", "all", "--stats")
    assert snapshot(game) == before
    pak = Pak(tmp_path / "out" / "bg3_pinyin_2_hanzi_pinyin_en.pak")
    assert list(pak.entries) == [NAME]
    texts = Loca(pak.read(NAME)).texts()
    assert texts[SPOKEN] == ("我们<i>现在</i>走，[GEN_Name_ab-12]。<br>wǒmen <i>xiànzài</i> zǒu, [GEN_Name_ab-12].<br>"
                             "We leave <i>now</i>, [GEN_Name_ab-12].")
    assert texts[CHOICE] == "[游说] 放下它。<br>[yóushuì] fàngxià tā.<br>[PERSUASION] Put it down.<br>"
    assert texts[ORPHAN] == "你好。<br>nǐhǎo."
    for untouched in (ITEM, BOOK, NO_CJK):
        assert texts[untouched] == dict((h, t) for h, _, t in CHINESE)[untouched]
    assert (tmp_path / "out" / "unmatched.txt").read_text() == f"no English\t{ORPHAN}\n"


def test_books_flag(make_game, run, tmp_path):
    run(make_game(), "--include-books")
    texts = Loca(Pak(tmp_path / "out" / "bg3_pinyin_1_pinyin_en.pak").read(NAME)).texts()
    assert texts[BOOK] == "yìběn rìjì.<br>A diary."
    assert texts[ITEM] == dict((h, t) for h, _, t in CHINESE)[ITEM]  # menus have their own option


def test_menus_flag(make_game, run, tmp_path):
    label, code = handle(7), handle(8)
    game = make_game(chinese=[*CHINESE, (label, 1, "隐藏"), (code, 1, "隐藏")],
                     english=[*ENGLISH, (label, 1, "Hide"), (code, 1, "HIDE_ICON")])
    run(game, "--install", "--menus")
    texts = installed(game)
    assert texts[label] == "yǐncáng · Hide" and texts[code] == "yǐncáng"
    assert texts[ITEM] == ("zàochéng <LSTag Tooltip=\"Fire\">huǒyàn</LSTag> shānghài [1].<br>"
                           "Deals <LSTag Tooltip=\"Fire\">Fire</LSTag> damage [1].")
    assert texts[BOOK] == "一本日记。" and texts[NO_CJK] == "..."  # books have their own option
    assert texts[SPOKEN].startswith("wǒmen <i>")
    run(game, "--install")
    assert installed(game)[label] == "隐藏"  # back to dialogue only


def test_english_without_chinese_is_reported(make_game, run, capsys):
    run(make_game(chinese=CHINESE[1:]), "--dry-run")
    assert "1 English dialogue lines have no Chinese" in capsys.readouterr().out


def test_dry_run_writes_no_output(make_game, run, tmp_path):
    game = make_game()
    before = snapshot(game)
    run(game, "--install", "--dry-run")
    assert snapshot(game) == before and not (tmp_path / "out").exists()


def test_chinese_not_downloaded_then_english_removed(make_game, run, tmp_path):
    game = make_game(chinese=None)
    with pytest.raises(SystemExit, match="Simplified Chinese is not downloaded"):
        run(game, "--install")
    assert (tmp_path / "cache" / "text" / "Localization" / "English" / "english.loca").is_file()
    # Steam now has Chinese and has removed English
    other = make_game(english=None, name="switched")
    run(other, "--install")
    assert installed(other)[SPOKEN].endswith("We leave <i>now</i>, [GEN_Name_ab-12].")


@pytest.mark.parametrize("method", ["loose", "pak"])
def test_install_switch_uninstall(make_game, run, method):
    game = make_game()
    before = snapshot(game)
    run(game, "--install", "--method", method)
    run(game, "--install", "--method", method, "--mode", "2")
    target = game / (LOOSE if method == "loose" else installer.MOD_PAK)
    assert target.is_file()
    if method == "pak":
        assert Pak(target).priority == installer.MOD_PAK_PRIORITY
    else:
        assert installed(game)[SPOKEN].count("<br>") == 2
    run(game, "--uninstall")
    assert snapshot(game) == before
    run(game, "--uninstall")  # twice is harmless


def test_changing_method_leaves_nothing_behind(make_game, run):
    game = make_game()
    before = snapshot(game)
    run(game, "--install")
    run(game, "--install", "--method", "pak")
    assert not (game / LOOSE).exists() and (game / installer.MOD_PAK).is_file()
    run(game, "--uninstall")
    assert snapshot(game) == before


def test_other_mods_files(make_game, run, capsys):
    game = make_game()
    other = game / LOOSE
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_bytes(b"another mod")
    (game / "Data" / "SomeOtherMod.txt").write_bytes(b"keep")
    before = snapshot(game)
    with pytest.raises(SystemExit, match="--replace-existing"):
        run(game, "--install")
    assert snapshot(game) == before
    run(game, "--install", "--replace-existing")
    run(game, "--install", "--replace-existing", "--mode", "3")
    assert installed(game)[SPOKEN].startswith("我们")
    run(game, "--uninstall")
    assert snapshot(game) == before


def test_file_changed_by_someone_else_is_kept(make_game, run, capsys):
    game = make_game()
    run(game, "--install")
    (game / LOOSE).write_bytes(b"updated by another tool")
    run(game, "--uninstall")
    assert (game / LOOSE).read_bytes() == b"updated by another tool"
    assert "[WARN] Keeping" in capsys.readouterr().out


def test_game_running(make_game, run, monkeypatch):
    game = make_game()
    monkeypatch.setattr(installer, "game_is_running", lambda: True)
    before = snapshot(game)
    with pytest.raises(SystemExit, match="running"):
        run(game, "--install")
    assert snapshot(game) == before


def test_record_cannot_point_outside(make_game, run):
    game = make_game()
    (game / installer.RECORD).write_text('{"files": {"../outside": "0"}}')
    with pytest.raises(SystemExit, match="outside"):
        run(game, "--uninstall")


def test_running_game_names(monkeypatch, tmp_path):
    import game_files

    assert set(game_files.EXECUTABLES) == {"bg3", "bg3.exe", "bg3_dx11.exe"}


def test_missing_vowels_need_a_font(make_game, run, tmp_path):
    game = make_game(latin=LATIN)
    with pytest.raises(SystemExit, match="--font"):
        run(game, "--dry-run")
    good = tmp_path / "good.ttf"
    good.write_bytes(make_font(LATIN + VOWELS + "你好我们", "Other"))
    before = snapshot(game)
    # the replacement stands in for the Chinese font, which the Latin fonts fall back to
    run(game, "--install", "--font", good)
    assert (game / "Data" / "Public/Game/GUI/Assets/Fonts/NotoSerifSC-Regular.otf").is_file()
    run(game, "--uninstall")
    assert snapshot(game) == before


def test_finds_game_in_a_second_library(make_game, tmp_path, monkeypatch):
    game = make_game(name="drive/steamapps/common/Baldurs Gate 3")
    root = tmp_path / "steam"
    (root / "steamapps").mkdir(parents=True)
    library = str(tmp_path / "drive").replace("\\", "\\\\")
    (root / "steamapps" / "libraryfolders.vdf").write_text(f'"libraryfolders" {{ "1" {{ "path" "{library}" }} }}')
    monkeypatch.setattr(installer, "_steam_roots", lambda: [root])
    assert installer.find_game_dir(None) == game
    shutil.rmtree(game / "bin")
    with pytest.raises(installer.InstallError):
        installer.find_game_dir(None)


def test_launchers():
    batch = (ROOT / "windows.bat").read_bytes()
    assert batch.count(b"\r\n") == batch.count(b"\n")
    shell = ROOT / "steamos.sh"
    assert b"\r" not in shell.read_bytes()
    if os.name != "nt":
        assert os.access(shell, os.X_OK)
