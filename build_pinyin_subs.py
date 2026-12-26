#!/usr/bin/env python3
"""
Baldur's Gate 3 Mandarin Pinyin Subtitle Builder

Reads the Simplified Chinese and English text from your own copy of the game, rewrites the
dialogue lines (and, with --menus, the interface) with Pinyin, and optionally installs the
result as an override.
The game's own packages are only ever read.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import game_files
import installer
from fonts import PINYIN_TONE_VOWELS, Font, FontError, rename_family
from game_data import GameData, texts
from installer import RUN_CMD, InstallError
from loca import Loca, LocaError
from lspk import PakError, write_pak
from pinyin_text import (BREAK, CODE_NAME_RE, CJK_RE, TAG_RE, PinyinConverter, book_page, expected_tags, menu_separator,
                         stack, tags)

SCRIPT_DIR = Path(__file__).resolve().parent
MODES = {"1": "bg3_pinyin_1_pinyin_en", "2": "bg3_pinyin_2_hanzi_pinyin_en", "3": "bg3_pinyin_3_hanzi_pinyin"}
MODE_LABELS = {"1": "Mode 1: Pinyin + English", "2": "Mode 2: Hanzi + Pinyin + English",
               "3": "Mode 3: Hanzi + Pinyin"}


class BuildError(Exception):
    pass


@dataclass
class Sources:
    chinese: dict[str, bytes]  # entry name -> .loca
    english: dict[str, bytes]
    dialogue: set
    books: set = field(default_factory=set)
    include_books: bool = False
    menus: bool = False


@dataclass
class Result:
    files: dict[str, bytes] = field(default_factory=dict)  # entry name -> rebuilt .loca
    lines: int = 0
    book_lines: int = 0
    menu_lines: int = 0
    untouched: int = 0
    tags: int = 0
    no_english: set = field(default_factory=set)
    no_chinese: set = field(default_factory=set)
    samples: list = field(default_factory=list)  # (hanzi, english, result)
    new_chars: set = field(default_factory=set)


def english_text(game: GameData, cache: Path) -> dict[str, bytes]:
    """English from the game, saved aside; or the saved copy if Steam has removed English."""
    folder = cache / "text"
    found = game.locas(game_files.ENGLISH)
    if found and any(Loca(data).entries for data in found.values()):
        for name, data in found.items():
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return found
    saved = {p.relative_to(folder).as_posix(): p.read_bytes()
             for p in sorted(folder.rglob("*.loca"))} if folder.is_dir() else {}
    if saved:
        print(f"[INFO] English text is no longer in the game folder; using the copy in {folder}")
    return saved


def load_sources(game: GameData, cache: Path, books: bool, menus: bool = False) -> Sources:
    english = english_text(game, cache)
    chinese = game.locas(game_files.SOURCE_LANGUAGE)
    if not chinese or not any(Loca(data).entries for data in chinese.values()):
        saved = (f"[OK] English text is saved in {cache / 'text'}.\n" if english else "")
        raise BuildError(
            "Simplified Chinese is not downloaded yet, so there is nothing to convert.\n" + saved +
            "In Steam: right-click Baldur's Gate 3 > Properties > Language > Simplified Chinese (简体中文).\n"
            f"Let the download finish, then run {RUN_CMD} again.")
    if not english:
        raise BuildError("No English text found. In Steam set the game language to English, run "
                         f"{RUN_CMD} --dry-run once to save it, then switch back to Simplified Chinese.")
    started = time.time()
    dialogue = game.handles(game_files.DIALOG_RE, cache / "dialogue_handles.json")
    if not dialogue:
        raise BuildError("No dialogue files found. A game update may have changed the file format.")
    sources = Sources(chinese, english, dialogue, include_books=books, menus=menus)
    if books or menus:  # menus: everything that is neither dialogue nor a book
        sources.books = game.handles(game_files.BOOKS_RE, cache / "book_handles.json") - dialogue
    print(f"[OK] {len(dialogue):,} dialogue handles read in {time.time() - started:.1f} s", flush=True)
    return sources


def english_for(name: str, english: dict[str, bytes]) -> dict[str, str]:
    """English for one Chinese file: all English text, with its own counterpart file on top."""
    merged = texts(english)
    path = PurePosixPath(name)
    twin = str(path.parent).replace(f"/{game_files.SOURCE_LANGUAGE}", f"/{game_files.ENGLISH}", 1)
    twin += "/" + re.sub(game_files.SOURCE_LANGUAGE, game_files.ENGLISH, path.name, flags=re.IGNORECASE)
    for key, data in english.items():
        if key.lower() == twin.lower():
            merged.update(Loca(data).texts())
    return merged


def build(sources: Sources, mode: str, converter: PinyinConverter, pinyin_cache: dict) -> Result:
    result = Result()
    seen: set = set()
    for name, data in sources.chinese.items():
        table = Loca(data)
        if not table.entries:
            continue
        english_texts = english_for(name, sources.english)
        changed: dict[int, str] = {}
        for index, (key, _, raw) in enumerate(table.entries):
            handle = Loca.handle(key)
            is_dialogue, is_book = handle in sources.dialogue, handle in sources.books
            if not (is_dialogue or (sources.include_books if is_book else sources.menus)):
                result.untouched += 1
                continue
            if is_dialogue:
                seen.add(handle)
            hanzi = raw[:-1].decode("utf-8")
            if not CJK_RE.search(TAG_RE.sub("", hanzi)):
                result.untouched += 1
                continue
            english = english_texts.get(handle, "")
            if not english.strip():
                result.no_english.add(handle)
            separator = BREAK
            if not (is_dialogue or is_book):
                english = "" if CODE_NAME_RE.fullmatch(english.strip()) else english
                separator = menu_separator(hanzi, english)
            if hanzi not in pinyin_cache:
                pinyin_cache[hanzi] = converter.convert(hanzi)
            pinyin = pinyin_cache[hanzi]
            if tags(pinyin) != tags(hanzi):
                raise BuildError(f"Tags damaged by the Pinyin conversion of {handle}")
            if is_book:
                text, expected = book_page(mode, hanzi, english, converter.convert)
            else:
                text = stack(mode, hanzi, pinyin, english, separator)
                expected = expected_tags(mode, hanzi, english, separator)
            if tags(text) != expected:
                raise BuildError(f"Tags damaged in {name}, line {handle}")
            table.set_text(index, text)
            changed[index] = text
            result.tags += len(tags(text))
            result.new_chars |= set(pinyin) - set(hanzi)
            result.samples.append((hanzi, english, text))
            if is_dialogue:
                result.lines += 1
            elif is_book:
                result.book_lines += 1
            else:
                result.menu_lines += 1
        if changed:
            result.files[name] = check_rebuilt(name, data, table.to_bytes(), changed)
    if not result.lines:
        raise BuildError("No dialogue lines found to convert.")
    result.no_chinese = (sources.dialogue - seen) & texts(sources.english).keys()
    return result


def check_rebuilt(name: str, before: bytes, after: bytes, changed: dict[int, str]) -> bytes:
    """Re-read the rebuilt file: only the intended texts may differ."""
    old, new = Loca(before), Loca(after)
    good = len(old.entries) == len(new.entries)
    for index, (a, b) in enumerate(zip(old.entries, new.entries)):
        text = changed[index].encode("utf-8") + b"\0" if index in changed else a[2]
        good = good and b == (a[0], a[1], text)
    if not good:
        raise BuildError(f"Self-check failed after rebuilding {name}")
    return after


def audit_fonts(game: GameData, replacement: bytes | None) -> set[str]:
    """Report which Pinyin vowels the game's text fonts draw. Returns characters nothing draws."""
    wanted = PINYIN_TONE_VOWELS + PINYIN_TONE_VOWELS.upper()
    missing_files = [p for p in (*game_files.PRIMARY_FONTS.values(), *game_files.FALLBACK_FONTS.values())
                     if p not in game.files]
    if missing_files:
        raise FontError(f"Game font not found: {', '.join(missing_files)}. A game update may have moved it.")
    fallbacks = {family: Font(game.read(path)) for family, path in game_files.FALLBACK_FONTS.items()}
    if replacement:
        fallbacks[game_files.HANZI_FAMILY] = Font(replacement)
    uncovered: set[str] = set()
    for family, path in game_files.PRIMARY_FONTS.items():
        primary = Font(game.read(path))
        gaps = primary.missing(wanted)
        unfound = [c for c in gaps if not any(f.has_glyph(c) for f in fallbacks.values())]
        uncovered.update(unfound)
        print(f"[OK] {family} draws {len(wanted) - len(gaps)}/{len(wanted)} tone vowels (lower + upper case)"
              + (f"; {len(gaps) - len(unfound)} more from fallback fonts" if gaps else ""))
    hanzi = fallbacks[game_files.HANZI_FAMILY]
    gaps = hanzi.missing(wanted)
    print(f"[OK] {game_files.HANZI_FAMILY} (draws the Hanzi) has {len(wanted) - len(gaps)}/{len(wanted)} tone vowels")
    if hanzi.missing("你好我们"):
        raise FontError("The Chinese font cannot draw Hanzi.")
    return uncovered


def load_replacement_font(path: str) -> bytes:
    data = Path(path).expanduser().read_bytes()
    font = Font(data)
    missing = font.missing(PINYIN_TONE_VOWELS + PINYIN_TONE_VOWELS.upper() + "你好我们")
    if missing:
        raise FontError(f"{Path(path).name} lacks needed characters: {' '.join(missing)}")
    return rename_family(data, game_files.HANZI_FAMILY)


def payload(method: str, files: dict[str, bytes], font: bytes | None) -> dict[str, bytes]:
    """What goes into the game folder, as {path inside it: contents}."""
    entries = dict(files)
    if font:
        entries[game_files.FALLBACK_FONTS[game_files.HANZI_FAMILY]] = font
    if method == "pak":
        return {installer.MOD_PAK: write_pak(entries, installer.MOD_PAK_PRIORITY)}
    return {f"Data/{name}": data for name, data in entries.items()}


def print_stats(results: dict[str, Result]) -> None:
    first = next(iter(results.values()))
    print(f"       dialogue lines: {first.lines:,}   book lines: {first.book_lines:,}   "
          f"menu lines: {first.menu_lines:,}   "
          f"left as they are: {first.untouched:,}")
    print(f"       Chinese lines without English: {len(first.no_english):,}   "
          f"English dialogue lines without Chinese: {len(first.no_chinese):,}")
    for mode, result in results.items():
        size = sum(map(len, result.files.values()))
        print(f"       {MODE_LABELS[mode]}: {result.tags:,} tags kept, {size / 1e6:.1f} MB")
    usable = [i for i, (zh, en, _) in enumerate(first.samples) if en.strip() and 6 <= len(zh) <= 28]
    print("\nSamples:")
    for i in usable[::max(1, len(usable) // 10)][:10]:
        print(f"\n  {first.samples[i][0]!r}  |  {first.samples[i][1]!r}")
        for mode, result in results.items():
            print(f"    [{mode}] " + result.samples[i][2].replace("<br>", "\n        "))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Pinyin subtitles for Baldur's Gate 3.")
    parser.add_argument("--game-dir", help="game folder (found automatically in Steam libraries)")
    parser.add_argument("--mode", choices=(*MODES, "all"), default="1",
                        help="1 = Pinyin + English (default), 2 = Hanzi + Pinyin + English, "
                             "3 = Hanzi + Pinyin, all = build all three")
    parser.add_argument("--font", help="replace the game's Chinese font with this .ttf/.otf (normally not needed)")
    parser.add_argument("--output", default=str(SCRIPT_DIR / "dist"), help="folder for built files (default: dist)")
    parser.add_argument("--include-books", action="store_true",
                        help="also convert books, letters and newspapers (long pages get much longer)")
    parser.add_argument("--menus", action="store_true",
                        help="also convert menus, settings, items, spells and quests (long labels may be cut off)")
    parser.add_argument("--method", choices=("loose", "pak"), default="loose",
                        help="loose = override files in Data/Localization (default); pak = one extra package in Data")
    parser.add_argument("--replace-existing", action="store_true",
                        help="replace another mod's files; they are restored on uninstall")
    parser.add_argument("--cache-dir", default=str(SCRIPT_DIR / ".cache"), help=argparse.SUPPRESS)
    parser.add_argument("--dry-run", action="store_true",
                        help="convert and check everything, install nothing")
    parser.add_argument("--stats", action="store_true", help="print details and sample lines")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--install", action="store_true", help="install the built mode into the game folder")
    action.add_argument("--uninstall", action="store_true", help="remove the mod from the game folder")
    args = parser.parse_args()
    if args.install and args.mode == "all":
        parser.error("--install needs one mode: 1, 2 or 3")
    return args


def run(args: argparse.Namespace) -> None:
    game_dir = installer.find_game_dir(args.game_dir)
    print(f"[INFO] Game: {game_dir}", flush=True)
    if args.uninstall:
        if args.dry_run:
            print("[DRY RUN] Would remove the mod; nothing was changed.")
        else:
            installer.uninstall(game_dir)
        return

    started = time.time()
    cache = Path(args.cache_dir).expanduser()
    game = GameData(game_dir)
    sources = load_sources(game, cache, args.include_books, args.menus)
    font = load_replacement_font(args.font) if args.font else None
    uncovered = audit_fonts(game, font)
    if uncovered:
        raise FontError(f"No game font draws {' '.join(sorted(uncovered))}. Pass one with --font <file.ttf>.")
    converter = PinyinConverter()
    pinyin_cache: dict[str, str] = {}
    results: dict[str, Result] = {}
    for mode in MODES if args.mode == "all" else (args.mode,):
        result = results[mode] = build(sources, mode, converter, pinyin_cache)
        extra = (f" + {result.book_lines:,} book lines" if args.include_books else "") + \
                (f" + {result.menu_lines:,} menu and item lines" if args.menus else "")
        print(f"[OK] {MODE_LABELS[mode]}: {result.lines:,} dialogue lines{extra}, 0 broken tags", flush=True)
    first = next(iter(results.values()))
    if first.no_english or first.no_chinese:
        print(f"[INFO] {len(first.no_english):,} lines have no English (shown without it); "
              f"{len(first.no_chinese):,} English dialogue lines have no Chinese")
    if args.stats:
        print_stats(results)
    if args.dry_run:
        print(f"[DRY RUN] All checks passed in {time.time() - started:.1f} s; nothing was installed.")
        return

    output = Path(args.output).expanduser()
    output.mkdir(parents=True, exist_ok=True)
    for mode, result in results.items():
        data = payload("pak", result.files, font)[installer.MOD_PAK]
        target = output / (MODES[mode] + ".pak")
        target.write_bytes(data)
        print(f"[DONE] {target} ({len(data) / 1e6:.1f} MB)")
    unmatched = [f"no English\t{h}" for h in sorted(first.no_english)] + \
                [f"no Chinese\t{h}" for h in sorted(first.no_chinese)]
    (output / "unmatched.txt").write_text("".join(line + "\n" for line in unmatched), encoding="utf-8")

    if not args.install:
        print(f"Not installed. To install: {RUN_CMD} --mode {next(iter(results))}")
        return
    installer.install(game_dir, payload(args.method, first.files, font), args.replace_existing)
    parts = ["dialogue"] + ["menus"] * args.menus + ["books"] * args.include_books
    keep = " --menus" if args.menus else ""
    keep_books = " --include-books" if args.include_books else ""
    print(f"\n{MODE_LABELS[args.mode]} is installed, {' and '.join(parts)}.")
    print("The game language must stay Simplified Chinese, with subtitles on. Voices stay English.\n"
          f"Switch:    {RUN_CMD} --mode 1, 2 or 3{keep}{keep_books}\nUninstall: {RUN_CMD} --uninstall\n"
          f"Menus:     {RUN_CMD}{keep_books}{' (without --menus) leaves them out' if keep else ' --menus converts them too'}\n"
          "After a game update, run this again with the same options.")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        run(parse_args())
    except PermissionError as error:
        installer.fail(f"No access to {error.filename}. Close the game and try again.")
    except (InstallError, BuildError, FontError, LocaError, PakError, OSError) as error:
        installer.fail(error)


if __name__ == "__main__":
    main()
