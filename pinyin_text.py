"""Hanzi -> Pinyin conversion and subtitle stacking. Knows nothing about game files."""
from __future__ import annotations

import logging
import re
import warnings

from readings import fix_readings

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
# Markup and variables copied through untouched: <i>, <br>, <LSTag ...>, [1], [GEN_PlayerName_<uuid>], {0}.
# Square brackets holding Chinese are stage directions, not variables, and are converted.
TAG_RE = re.compile(r"<[^<>\r\n]+>|\[[A-Za-z0-9_\-]+\]|\{[^{}\r\n]*\}")
# Tags that only style the text around them. All others (images, variables) stand for a word.
STYLE_TAG_RE = re.compile(r"</|<(?:I|B|U|HL|FONT|LSTAG)\b(?![^>]*/>)", re.IGNORECASE)
BREAK = "<br>"
BREAK_RE = re.compile(r"(\r\n|\n|\r|<br\s*/?>)", re.IGNORECASE)
# Menu labels: "yǐncáng · Hide". No slash: the game may use names in save file names.
LABEL_SEPARATOR = " · "
LABEL_LENGTH = 20
SENTENCE_RE = re.compile(r"[。！？；…]|[.!?;](?:\s|$)")
CODE_NAME_RE = re.compile(r"[A-Z0-9]+(?:_[A-Z0-9]+)+")  # unfinished English, such as SCRYING_EYE
PARAGRAPH_RE = re.compile(r"(?:\s*(?:<br\s*/?>|\r?\n)\s*)+", re.IGNORECASE)
ENDS_IN_BREAK = re.compile(r"(?:\n|<br\s*/?>)\s*$", re.IGNORECASE)
PIECE_RE = re.compile(
    r"(?P<cjk>[\u3400-\u4dbf\u4e00-\u9fff]+)"
    r"|(?P<space>\s+)"
    r"|(?P<dots>…+|\.{2,})"
    r"|(?P<dash>[—–]+)"
    r"|(?P<word>[A-Za-z0-9]+(?:['’._\-/][A-Za-z0-9]+)*%?)"
    r"|(?P<char>(.)\7*)"
)
CLOSERS = {
    "，": ",", "。": ".", "！": "!", "？": "?", "、": ",", "：": ":", "；": ";", "）": ")",
    "】": "]", "》": '"', "”": '"', "’": "'", "」": '"', "』": '"', "～": "~",
    ",": ",", ".": ".", "!": "!", "?": "?", ":": ":", ";": ";", ")": ")", "]": "]", "%": "%",
}
OPENERS = {"（": "(", "【": "[", "《": '"', "“": '"', "‘": "'", "「": '"', "『": '"',
           "(": "(", "[": "["}
# Interjections pypinyin reads as syllables without a plain tone vowel
SOUNDS = {"嗯": "en", "呣": "m", "姆": "mǔ", "唔": "wú", "欸": "ei", "诶": "ei", "噷": "hm"}
# The same mark opens and closes: *grunts*, "quoted", |note|
PAIRED = set('*"|')

# Names of people, places and creatures: one word, capitalised, never given an erhua ending.
# Written from the official Chinese names as best known; not checked against the game's own files.
NAMES = ("阿斯代伦", "影心", "盖尔", "莱埃泽尔", "威尔", "卡菈克", "哈尔辛", "明萨拉", "贾希拉", "明斯克", "博德之门",
         "费伦", "莎尔", "塞伦涅", "巴尔", "班恩", "米尔寇", "凯瑟里克", "戈塔什", "奥林", "拉斐尔", "米佐拉",
         "维康尼亚", "塔夫", "深水城", "幽暗地域", "阿弗纳斯", "泰夫林", "博伊尔", "沃洛", "威瑟斯", "奥菲斯",
         "弗拉基丝", "伊尔明斯特", "密斯特拉", "提尔", "洛山达", "索姆", "卡扎多尔")
# Whole phrases that jieba's dictionary lists as one word
NOT_WORDS = ("我会", "我爱你", "别过来", "别怪", "那就好", "是因为", "你家", "那本书", "这趟路", "没路可走", "由谁来")
WORDS = ("夺心魔", "吉斯洋基", "吉斯", "提夫林", "卓尔", "蝌蚪", "至上真神", "竖琴手", "焰拳", "魔网", "地精",
         "德鲁伊", "邪术师", "术士", "圣武士", "散塔林会", "找着", "他妈", "他妈的", "重伤", "长休", "短休",
         "符文", "触碰", "耐瑟石", "衍体", "起见", "锁上")
VOWEL_INITIALS = set("aoeāáǎàōóǒòēéěè")
TONES = {c: t for t, row in enumerate(("āēīōūǖ", "áéíóúǘ", "ǎěǐǒǔǚ", "àèìòùǜ"), 1) for c in row}
FULL_ER = ("女儿", "孤儿", "婴儿", "胎儿", "幼儿", "少儿", "育儿", "健儿", "男儿")
DE_WORDS = ("难得", "不得", "获得", "取得", "赢得", "所得", "心得", "没得", "夺得", "应得", "求得")
DE2_WORDS = ("得到", "得救", "得了", "得知", "得以", "得分", "得意", "得手", "得逞", "得罪", "得出",
             "得体", "得力", "得当", "得失", "得奖")
# A lone 得 after one of these (or at the start of a clause) is děi, "must"
MUST_AFTER = set("我你您他她它咱们还也就又总都可须定许来去谁")
DEGREE_AFTER = ("很", "太", "真", "更", "这么", "那么", "像", "不", "多", "好", "挺")
PERCEIVE = ("听", "看", "找", "办", "做", "想", "见", "拿")
ORDINAL_BEFORE = set("第十〇零一二三四五六七八九")
ORDINAL_AFTER = set("十〇零二三四五六七八九月号楼")
YI_SPOKEN = set("同任每某这那下上另再哪")


def tone(syllable: str) -> int:
    return next((TONES[c] for c in syllable if c in TONES), 0)


class PinyinConverter:
    def __init__(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # jieba's own regex strings warn on new Pythons
            import jieba
        from pypinyin import Style, lazy_pinyin, load_phrases_dict

        jieba.setLogLevel(logging.WARNING)
        load_phrases_dict({"找着": [["zhǎo"], ["zháo"]], "好长": [["hǎo"], ["cháng"]], "还给": [["huán"], ["gěi"]],
                           "长休": [["cháng"], ["xiū"]], "卓尔": [["zhuó"], ["ěr"]], "重伤": [["zhòng"], ["shāng"]],
                           "卡菈克": [["kǎ"], ["lā"], ["kè"]]})
        self._cutter = jieba.Tokenizer()
        self._cutter.initialize()
        for word in NAMES + WORDS:
            self._cutter.add_word(word, freq=100000)
        for word in NOT_WORDS:
            self._cutter.del_word(word)
        self._read = lambda word: lazy_pinyin(word, style=Style.TONE, v_to_u=False,
                                              errors=lambda chars: list(chars))

    def words(self, run: str) -> list[str]:
        """Pinyin words for a run of pure Hanzi."""
        tokens = list(self._cutter.cut(run, HMM=False))
        tokens = self._split(tokens)
        syllables = [s for token in tokens for s in self._read(token)]
        if len(syllables) != len(run):
            raise ValueError(f"syllable count mismatch in {run!r}")
        position = 0
        for number, token in enumerate(tokens):
            previous = tokens[number - 1] if number else ""
            following = tokens[number + 1] if number + 1 < len(tokens) else ""
            self._fix_particles(token, previous, following, syllables, position)
            position += len(token)
        fix_readings(run, syllables)
        original = list(syllables)
        position = 0
        out = []
        for token in tokens:
            for i, char in enumerate(token):
                if char in "一不":
                    self._sandhi(run, position + i, token, i, original, syllables)
            out.append(self._join(token, syllables[position:position + len(token)]))
            position += len(token)
        return out

    @staticmethod
    def _split(tokens: list[str]) -> list[str]:
        """Undo dictionary words that are two words in this position."""
        out: list[str] = []
        for number, token in enumerate(tokens):
            following = tokens[number + 1] if number + 1 < len(tokens) else ""
            if token == "地点" and following.startswith("了"):  # 高兴地点了点头
                out += ["地", "点"]
            elif token == "的话" and out and out[-1].endswith(("说", "讲")):  # 魔鬼说的话
                out += ["的", "话"]
            else:
                out.append(token)
        return out

    @staticmethod
    def _fix_particles(token, previous, following, syllables, at) -> None:
        if token == "得":
            must = (not previous or previous[-1] in MUST_AFTER) and not following.startswith(DEGREE_AFTER)
            syllables[at] = "děi" if must else "de"
        elif token == "得到" and previous[-1:] in PERCEIVE:
            syllables[at] = "de"  # 听得到, "can hear"
        elif token == "地" and previous and (following or (len(previous) == 2 and previous[0] == previous[1])):
            syllables[at] = "de"
        elif token == "长":
            syllables[at] = "zhǎng" if following.startswith("得") else "cháng"
        elif token == "教":
            syllables[at] = "jiāo"
        elif len(token) == 2 and token[0] == "得" and token not in DE2_WORDS:
            syllables[at] = "děi"
        elif len(token) >= 2 and "得" in token[1:] and syllables[at + token.index("得", 1)] == "dé":
            place = token.index("得", 1)
            # 停得, 撑得住, 用得上: complement particle after a verb
            if token not in DE_WORDS and len(token) <= 3 and token[0] != "得":
                syllables[at + place] = "de"
        for i, char in enumerate(token):
            if char in SOUNDS:  # pypinyin gives ń, ḿ or ê, which are not among the 25 tone vowels
                syllables[at + i] = SOUNDS[char]

    @staticmethod
    def _sandhi(run, i, token, inside, original, syllables) -> None:
        before = run[i - 1] if i else ""
        after = run[i + 1] if i + 1 < len(run) else ""
        char = run[i]
        if before and before == after and before not in ORDINAL_BEFORE:
            syllables[i] = "yi" if char == "一" else "bu"  # 看一看, 是不是
        elif char == "不":
            if original[i] in ("bù", "bú"):
                syllables[i] = "bú" if after and tone(original[i + 1]) == 4 else "bù"
        elif original[i] in ("yī", "yí", "yì"):
            ends_word = inside == len(token) - 1 and inside > 0 and token[0] not in YI_SPOKEN
            if not after or ends_word or before in ORDINAL_BEFORE or after in ORDINAL_AFTER:
                syllables[i] = "yī"
            else:
                syllables[i] = "yí" if after == "个" or tone(original[i + 1]) == 4 else "yì"

    @staticmethod
    def _join(token: str, syllables: list[str]) -> str:
        if token == "得到" and syllables[0] == "de":
            return " ".join(syllables)
        word = ""
        for i, syllable in enumerate(syllables):
            if (token[i] == "儿" and i and i == len(token) - 1
                    and token not in NAMES and not token.endswith(FULL_ER)):
                word += "r"
            elif i and syllable[:1] in VOWEL_INITIALS:
                word += "'" + syllable
            else:
                word += syllable
        return word[:1].upper() + word[1:] if token in NAMES else word

    def convert(self, text: str) -> str:
        """Convert Hanzi and Chinese punctuation; tags and line breaks stay exactly as they are."""
        if not CJK_RE.search(TAG_RE.sub("", text)):
            return text
        return "".join(part if i % 2 else self._convert_line(part)
                       for i, part in enumerate(BREAK_RE.split(text)))

    def _convert_line(self, line: str) -> str:
        pieces: list[tuple[str, str]] = []  # (text, kind)
        last = 0
        for match in TAG_RE.finditer(line):
            pieces += self._pieces(line[last:match.start()])
            tag = match.group(0)
            kind = "word"
            if STYLE_TAG_RE.match(tag):
                kind = "tag_end" if tag.startswith("</") else "tag_start"
            pieces.append((tag, kind))
            last = match.end()
        pieces += self._pieces(line[last:])

        out = ""
        waiting: list[tuple[str, str]] = []  # style tags since the last visible piece
        glue = True
        opened: set[str] = set()
        for text, kind in pieces:
            if kind.startswith("tag"):
                waiting.append((text, kind))
                continue
            if kind == "paired":
                kind = "close" if text in opened else "open"
                opened ^= {text}
            if kind == "dots":
                kind = "open" if glue else "close"  # leading "..." belongs to the next word
            ends = 0
            while ends < len(waiting) and waiting[ends][1] == "tag_end":
                ends += 1
            out += "".join(t for t, _ in waiting[:ends])
            if not glue and kind != "close":
                out += " "
            out += "".join(t for t, _ in waiting[ends:]) + text
            waiting = []
            glue = kind == "open"
        return out + "".join(t for t, _ in waiting)

    def _pieces(self, text: str) -> list[tuple[str, str]]:
        pieces: list[tuple[str, str]] = []
        for match in PIECE_RE.finditer(text):
            kind, value = match.lastgroup, match.group(0)
            if kind == "cjk":
                pieces += [(word, "word") for word in self.words(value)]
            elif kind == "dots":
                pieces.append(("...", "dots"))
            elif kind == "dash":
                pieces.append(("-", "word"))
            elif kind == "word":
                pieces.append((value, "word"))
            elif kind == "char":
                if value[0] in CLOSERS:
                    pieces.append((CLOSERS[value[0]] * len(value), "close"))
                elif value[0] in OPENERS:
                    pieces.append((OPENERS[value[0]] * len(value), "open"))
                elif value[0] in PAIRED:
                    pieces.append((value, "paired"))
                elif value[0] != "·":
                    pieces.append((value, "word"))
        return pieces


def tags(text: str) -> list[str]:
    return TAG_RE.findall(text)


def _rows(mode: str, hanzi: str, pinyin: str, english: str) -> list[str]:
    if not english.strip() or english == hanzi:
        english = ""
    rows = {"1": (pinyin, english), "2": (hanzi, pinyin, english), "3": (hanzi, pinyin)}[mode]
    return [row for row in rows if row]


def menu_separator(hanzi: str, english: str) -> str:
    """Short labels stay on one line; sentences get rows, with the kind of break the text itself uses."""
    if BREAK_RE.search(hanzi + english):
        return BREAK if "<br" in (hanzi + english).lower() else "\n"
    label = TAG_RE.sub("", hanzi).strip()
    return LABEL_SEPARATOR if len(label) <= LABEL_LENGTH and not SENTENCE_RE.search(label) else BREAK


def stack(mode: str, hanzi: str, pinyin: str, english: str, separator: str = BREAK) -> str:
    """The rows of a mode, divided by ``separator`` unless a row already ends in a break."""
    out = ""
    for row in _rows(mode, hanzi, pinyin, english):
        out += (separator if out and not ENDS_IN_BREAK.search(out) else "") + row
    return out


def expected_tags(mode: str, hanzi: str, english: str, separator: str = BREAK) -> list[str]:
    """The tags that ``stack`` must contain, in order: each row's own, plus the separators."""
    out: list[str] = []
    ended = True
    for row in _rows(mode, hanzi, hanzi, english):
        out += ([] if ended else tags(separator)) + tags(row)
        ended = bool(ENDS_IN_BREAK.search(row))
    return out


def _paragraphs(text: str) -> list[str]:
    return [part.strip() for part in PARAGRAPH_RE.split(text) if part.strip()]


def _balanced(text: str) -> bool:
    """Whether every style tag that opens in ``text`` also closes in it."""
    names = [t for t in tags(text) if STYLE_TAG_RE.match(t)]
    return sum(t.startswith("</") for t in names) * 2 == len(names)


def book_page(mode: str, hanzi: str, english: str, convert) -> tuple[str, list[str]]:
    """A book, letter or title, and the tags it must contain.

    Each paragraph is followed by its own English. Where the paragraphs of the two languages do not
    pair up, the whole English text follows the whole Pinyin text.
    """
    left, right = _paragraphs(hanzi), _paragraphs(english)
    if len(left) == len(right) == 1:
        separator = menu_separator(left[0], right[0])
        return (stack(mode, left[0], convert(left[0]), right[0], separator),
                expected_tags(mode, left[0], right[0], separator))
    if len(left) != len(right) or not all(map(_balanced, left + right)):
        gap = BREAK * 2
        return stack(mode, hanzi, convert(hanzi), english, gap), expected_tags(mode, hanzi, english, gap)
    parts, expected = [], []
    for zh, en in zip(left, right):
        if CJK_RE.search(TAG_RE.sub("", zh)):
            parts.append(stack(mode, zh, convert(zh), en))
            row_tags = expected_tags(mode, zh, en)
        else:  # nothing to read here, such as "[...]" or "- 3 -": once is enough
            parts.append(zh if mode == "3" else en)
            row_tags = tags(parts[-1])
        expected += ([BREAK, BREAK] if expected or len(parts) > 1 else []) + row_tags
    return (BREAK * 2).join(parts), expected
