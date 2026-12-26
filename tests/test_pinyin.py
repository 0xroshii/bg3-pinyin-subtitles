import re
from pathlib import Path

import pytest

from fonts import PINYIN_TONE_VOWELS
from pinyin_text import CJK_RE, TAG_RE, book_page, expected_tags, menu_separator, stack, tags

CASES = [
    ("我们得赶紧离开这里。", "wǒmen děi gǎnjǐn líkāi zhèlǐ."),
    ("阿斯代伦舔了舔嘴唇。", "Āsīdàilún tiǎn le tiǎn zuǐchún."),
    ("他长得很像他父亲。", "tā zhǎng de hěn xiàng tā fùqīn."),
    ("慢慢地，门打开了。", "mànmàn de, mén dǎkāi le."),
    ("他高兴地点了点头。", "tā gāoxìng de diǎn le diǎntóu."),
    ("魔鬼说的话。", "móguǐ shuō de huà."),
    ("门锁上了。", "mén suǒshàng le."),
    ("第五百一十七页", "dì wǔbǎi yīshíqī yè"),
    ("由谁来戴？", "yóu shuí lái dài?"),
    ("嗯……让我想一想。", "en... ràng wǒ xiǎngyixiǎng."),
    ("*叹气* 好吧。", "*tànqì* hǎo ba."),
    ("[游说] 放下它。", "[yóushuì] fàngxià tā."),
    ("[1] 点伤害", "[1] diǎn shānghài"),
    ("你们<i>叛徒</i>！[GEN_Name_ab-12] 快跑<br>[喘息]", "nǐmen <i>pàntú</i>! [GEN_Name_ab-12] kuài pǎo<br>[chuǎnxī]"),
    ("DisagreeClosed<br>var 3", "DisagreeClosed<br>var 3"),
    ("约定地点：旧桥<br>", "yuēdìng dìdiǎn: jiù qiáo<br>"),
    ("|天啊|", "|tiān a|"),
]


@pytest.mark.parametrize("hanzi,pinyin", CASES)
def test_conversion(converter, hanzi, pinyin):
    assert converter.convert(hanzi) == pinyin


def test_sample_lines_convert_completely(converter):
    lines = (Path(__file__).parent / "sample_lines.txt").read_text(encoding="utf-8").splitlines()
    assert len(lines) >= 150
    for line in lines:
        out = converter.convert(line)
        assert not CJK_RE.search(out), line
        assert tags(out) == tags(line), line
        assert not set("ńňǹḿê") & set(out), line
    assert len(PINYIN_TONE_VOWELS) == 25


@pytest.mark.parametrize("mode", "123")
@pytest.mark.parametrize("hanzi,english", [("<i>好</i>。", "<i>Good</i>."), ("好<br>", "Good<br>"), ("好", ""),
                                           ("好[1]", "Good [1]<br>")])
def test_stacking_keeps_every_tag(converter, mode, hanzi, english):
    text = stack(mode, hanzi, converter.convert(hanzi), english)
    assert tags(text) == expected_tags(mode, hanzi, english)
    assert "<br><br>" not in text


@pytest.mark.parametrize("hanzi,english,separator", [
    ("隐藏", "Hide", " · "), ("[4]环<LSTag Tooltip=\"SpellSlot\">法术位</LSTag>已解锁", "Level [4] Unlocked", " · "),
    ("继续你的旅程。", "Continue your journey.", "<br>"), ("很长" * 11, "Long", "<br>"),
    ("设置。\n关闭", "Set.\nOff", "\n"), ("好<br>\n好", "Good", "<br>"), ("好", "Good<Br>", "<br>")])
@pytest.mark.parametrize("mode", "123")
def test_menu_layout(converter, mode, hanzi, english, separator):
    assert menu_separator(hanzi, english) == separator
    text = stack(mode, hanzi, converter.convert(hanzi), english, separator)
    assert tags(text) == expected_tags(mode, hanzi, english, separator)
    if separator == " · ":
        assert not re.search(r"\n|<br", text) and text.count(separator) == (2 if mode == "2" else 1)


def test_book_page(converter):
    page = lambda zh, en, mode="1": book_page(mode, zh, en, converter.convert)[0]
    assert page("研究笔记", "Research Notes") == "yánjiū bǐjì · Research Notes"
    assert page("你好。<br><br>[...]<br>再见。", "Hello.<br>[... ]<br><br>Bye. ") == (
        "nǐhǎo.<br>Hello.<br><br>[... ]<br><br>zàijiàn.<br>Bye.")
    assert page("OK<br>再见。", "Fine<br>Bye.") == "Fine<br><br>zàijiàn.<br>Bye."
    assert page("OK<br>再见。", "Fine<br>Bye.", "3") == "OK<br><br>再见。<br>zàijiàn."
    assert page("你好。<br>再见。", "Hello.<br>Bye.", "2") == "你好。<br>nǐhǎo.<br>Hello.<br><br>再见。<br>zàijiàn.<br>Bye."
    # paragraphs that do not pair up, or a tag that spans them: the texts stay whole
    assert page("你好。<br>再见。", "Hello. Bye.") == "nǐhǎo.<br>zàijiàn.<br><br>Hello. Bye."
    assert page("<i>你好。<br>再见。</i>", "<i>Hello.<br>Bye.</i>") == (
        "<i>nǐhǎo.<br>zàijiàn.</i><br><br><i>Hello.<br>Bye.</i>")


@pytest.mark.parametrize("mode", "123")
@pytest.mark.parametrize("zh,en", [("<b>好</b><br>[1]好", "<b>Good</b><br>Good [1]"), ("好<br>", "Good<br>"),
                                   ("3<br>好", "3<br>Good"), ("好<br>好", "")])
def test_book_tags(converter, mode, zh, en):
    text, expected = book_page(mode, zh, en, converter.convert)
    assert tags(text) == expected


def test_stacking_rows():
    assert stack("1", "好", "hǎo", "Good") == "hǎo<br>Good"
    assert stack("2", "好", "hǎo", "Good") == "好<br>hǎo<br>Good"
    assert stack("3", "好<br>", "hǎo<br>", "Good") == "好<br>hǎo<br>"
    assert stack("2", "好", "hǎo", "") == "好<br>hǎo"
    assert TAG_RE.findall("[喘息] [1] [GEN_A-b]") == ["[1]", "[GEN_A-b]"]
