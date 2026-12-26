"""Builds a stand-in game folder from files pulled out of a real copy (never committed).

    python tests/make_fake_game.py .cache/extracted .cache/handles.txt .cache/fake

``extracted`` holds <package name>/<path inside the package>. English text, fonts and the sample
dialogue files are real. The Chinese text is NOT: it is generated from the English lines, keeping
their markup, so that a full-size build can run where the Chinese language is not downloaded.
``handles.txt`` has one line "dialog h... h..." listing every handle named by the dialogue files;
it goes into one extra generated dialogue file, so that all real dialogue lines are selected.
"""
from __future__ import annotations

import re
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from loca import Loca  # noqa: E402
from lsf import make_lsf  # noqa: E402
from lspk import write_pak  # noqa: E402
from pinyin_text import BREAK_RE, TAG_RE  # noqa: E402

PHRASES = ("我们", "知道", "离开", "这里", "什么", "时候", "敌人", "朋友", "魔法", "城市", "危险", "需要",
           "相信", "死亡", "力量", "回来", "告诉", "已经", "不会", "一个", "长得", "还有", "觉得", "地方")
KEEP = re.compile(f"({TAG_RE.pattern}|{BREAK_RE.pattern[1:-1]})", re.IGNORECASE)
MARKS = str.maketrans({",": "，", ".": "。", "!": "！", "?": "？", ":": "：", ";": "；"})


def stand_in(english: str) -> str:
    parts = KEEP.split(english)
    for i in range(0, len(parts), 2):  # split() yields text, kept token, text, ...
        text = re.sub(r"[A-Za-z][A-Za-z'’\-]*",
                      lambda m: PHRASES[zlib.crc32(m[0].lower().encode()) % len(PHRASES)], parts[i])
        parts[i] = text.translate(MARKS).replace(" ", "")
    return "".join(parts)


def pack(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def build_fake(extracted: Path, handles: Path, out: Path) -> None:
    dialogue = next(line.split()[1:] for line in handles.read_text().splitlines() if line.startswith("dialog "))
    (out / "bin").mkdir(parents=True, exist_ok=True)
    (out / "bin" / "bg3").write_bytes(b"not a real program")
    english = pack(extracted / "English")
    chinese = {}
    for name, data in english.items():
        table = Loca(data)
        for index, (_, _, raw) in enumerate(table.entries):
            table.set_text(index, stand_in(raw[:-1].decode("utf-8")))
        chinese[name.replace("Localization/English", "Localization/Chinese")
                    .replace("english", "chinese")] = table.to_bytes()
    gustav = pack(extracted / "Gustav")
    gustav["Mods/GustavDev/Story/DialogsBinary/_stand_in_all_dialogue.lsf"] = make_lsf(sorted(dialogue))
    packages = {"Data/Gustav.pak": gustav, "Data/Shared.pak": pack(extracted / "Shared"),
                "Data/Game.pak": pack(extracted / "Game"), "Data/Localization/English.pak": english,
                "Data/Localization/Chinese/Chinese.pak": chinese}
    for path, files in packages.items():
        (out / path).parent.mkdir(parents=True, exist_ok=True)
        (out / path).write_bytes(write_pak(files))
        print(f"{path}: {len(files)} files")


if __name__ == "__main__":
    build_fake(*map(Path, sys.argv[1:4]))
