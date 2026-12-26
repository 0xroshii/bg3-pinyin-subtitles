import struct

import pytest
from conftest import make_font, put

import fonts
import lsf
from game_data import GameData
from loca import Loca, LocaError, make_loca
from lspk import Pak, PakError, write_pak

A, B = "h11111111g2222g3333g4444g555555555555", "h11111111g2222g3333g4444g555555555556_2"


def test_loca_round_trip():
    data = make_loca([(A, 1, "你好<br>\n朋友"), (B, 7, "")])
    table = Loca(data)
    assert table.to_bytes() == data
    assert table.texts() == {A: "你好<br>\n朋友", B: ""}
    table.set_text(1, "new")
    again = Loca(table.to_bytes())
    assert again.texts()[B] == "new" and again.entries[1][1] == 7


@pytest.mark.parametrize("damage", [lambda d: b"XXXX" + d[4:], lambda d: d[:-1], lambda d: d + b"x"])
def test_damaged_loca_is_refused(damage):
    with pytest.raises(LocaError):
        Loca(damage(make_loca([(A, 1, "text")])))


def test_pak_round_trip(tmp_path):
    files = {"Localization/Chinese/chinese.loca": b"abc" * 500, "empty": b"", "small": b"q"}
    path = tmp_path / "test.pak"
    path.write_bytes(write_pak(files, priority=50))
    pak = Pak(path)
    assert pak.priority == 50 and {n: pak.read(n) for n in pak.entries} == files


def test_not_a_pak(tmp_path):
    (tmp_path / "bad.pak").write_bytes(b"PK\x03\x04" + bytes(60))
    with pytest.raises(PakError):
        Pak(tmp_path / "bad.pak")
    old = bytearray(write_pak({"a": b"b"}))
    struct.pack_into("<I", old, 4, 15)
    (tmp_path / "old.pak").write_bytes(old)
    with pytest.raises(PakError, match="version 15"):
        Pak(tmp_path / "old.pak")


def test_lsf_handles():
    assert lsf.handles(lsf.make_lsf([A, B])) == {A, B}
    with pytest.raises(lsf.LsfError):
        lsf.handles(b"LSOF" + struct.pack("<I", 4) + bytes(60))


def test_override_precedence(tmp_path):
    name = "Localization/Chinese/chinese.loca"
    put(tmp_path, "Data/Localization/Chinese/Chinese.pak", {name: b"base"})
    put(tmp_path, "Data/Patch2.pak", {name: b"patch2"}, priority=1)
    put(tmp_path, "Data/Patch10.pak", {name: b"patch10"}, priority=1)
    put(tmp_path, "Data/Zzz.pak", {name: b"low priority"})
    put(tmp_path, "Data/zz_bg3_pinyin_subtitles.pak", {name: b"our own output"}, priority=50)
    put(tmp_path, "Data/Localization/Voice.pak", {name: b"never read"}, priority=99)
    (tmp_path / "Data" / "Patch10_1.pak").write_bytes(b"a further part, not a package")
    assert GameData(tmp_path).read(name) == b"patch10"


def test_handle_cache_follows_package_changes(tmp_path):
    import game_files

    name = "Mods/M/Story/DialogsBinary/a.lsf"
    put(tmp_path, "Data/Gustav.pak", {name: lsf.make_lsf([A])})
    cache = tmp_path / "handles.json"
    assert GameData(tmp_path).handles(game_files.DIALOG_RE, cache) == {A}
    assert GameData(tmp_path).handles(game_files.DIALOG_RE, cache) == {A}
    put(tmp_path, "Data/Gustav.pak", {name: lsf.make_lsf([A, B])})
    assert GameData(tmp_path).handles(game_files.DIALOG_RE, cache) == {A, B}


def test_font_outlines_and_rename():
    data = make_font("aā", "Some Font")
    assert fonts.Font(data).missing("aāǎ") == ["ǎ"]
    from io import BytesIO
    from fontTools.ttLib import TTFont

    renamed = TTFont(BytesIO(fonts.rename_family(data, "Noto Serif SC")))
    assert renamed["name"].getDebugName(1) == "Noto Serif SC"
    with pytest.raises(fonts.FontError):
        fonts.Font(b"ttcf" + bytes(20))
