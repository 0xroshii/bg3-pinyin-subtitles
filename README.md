# Baldur's Gate 3 Pinyin subtitles

Turns the game's Simplified Chinese dialogue into learning subtitles. It reads your own game
files and adds one override file. No game file is changed. Windows and SteamOS / Linux.

| Mode | Rows |
|------|------|
| 1 (default) | Pinyin, English |
| 2 | Hanzi, Pinyin, English |
| 3 | Hanzi, Pinyin |

```
[游说] 放下武器，我们可以好好谈谈。
[yóushuì] fàngxià wǔqì, wǒmen kěyǐ hǎohǎo tántán.
(the game's English line)
```

**Nothing here has been seen running in the game yet.** See "Untested" below.

## Before you start

The game has one language setting. Chinese subtitles mean the whole game (menus, items, books)
is in Simplified Chinese. Only dialogue gets Pinyin and English. Voices stay English.

The tool needs both languages: English for the English row, Chinese for the other rows.
Steam may remove English when you switch, so save it first.

1. With the game still in English, run the installer once (below). It saves the English text
   in the `.cache` folder and then says Chinese is not downloaded. That is expected.
2. In Steam: right-click Baldur's Gate 3 > Properties > Language > **Simplified Chinese
   (简体中文)**. Wait for the download.
3. Run the installer again.
4. In the game, keep subtitles on. You can make dialogue text larger or smaller in the options.

## SteamOS (Steam Deck, Legion Go S) and Linux

In Desktop Mode, open this folder in Konsole. Close the game.

```
./steamos.sh                 # build and install mode 1
./steamos.sh --mode 2        # switch mode
./steamos.sh --uninstall
```

Needs Python 3.9+ (SteamOS has it). Python packages go into `.venv` here. No sudo.

## Windows

Install Python 3 from python.org. Close the game. Double-click `windows.bat`, or:

```
windows.bat --mode 2
windows.bat --uninstall
```

The game is found in your Steam libraries, including SD cards. Otherwise pass
`--game-dir "<path to>/Baldurs Gate 3"`.

After a game update, run the installer again. An old override would hide new or changed lines.

## Options

| Option | What it does |
|--------|--------------|
| `--mode 1/2/3/all` | `all` builds three packages into `dist/` and cannot be combined with installing |
| `--dry-run` | convert and check everything, install nothing |
| `--stats` | counts and sample lines |
| `--include-books` | also convert books, letters and newspapers (about 2,000 texts; pages get much longer) |
| `--method pak` | install as `Data/zz_bg3_pinyin_subtitles.pak` instead of a loose file |
| `--replace-existing` | replace another mod's file; uninstall puts it back |
| `--font file.ttf` | replace the Chinese font (not needed with the current game) |
| `--output folder` | where built packages go (default `dist/`) |

With the scripts, add `--dry-run` to install nothing.

## What gets installed

- `Data/Localization/Chinese/chinese.loca` (about 60 MB). Gender variant files are added only if
  they have dialogue text.
- `Data/bg3_pinyin_subtitles.json`, the list of what was added, used by uninstall.

Nothing is written to your AppData / profile folder, and `modsettings.lsx` is not used.
Uninstall removes these files and puts back anything that was there before. A file that another
tool changed afterwards is left in place, with a warning.

## How it works

- The game's text is one table per language, keyed by handle. Dialogue is told apart from UI
  and items by reading every compiled conversation file (`Story/DialogsBinary/*.lsf`) and taking
  the handles it names: NPC lines, narrator lines and your dialogue choices.
  English and Chinese are matched by handle.
- Tags and variables such as `<i>`, `<br>`, `[1]` and `[GEN_...]` are kept. The build re-reads
  what it wrote and stops if anything differs.
- Fonts: Alegreya and Alegreya Sans draw all tone vowels, and Noto Serif SC (the fallback that
  draws the Hanzi) does too. So no font is changed. The build checks this every time.

## If Pinyin does not show up

The loose file relies on the game preferring files in `Data` over files inside packages. Other
localization mods rely on the same thing, but it has not been confirmed with this tool. Try
`--method pak`: an extra package with priority 50, above the game's patches.

## Long lines

Player choices can be long. Three rows (mode 2) of a long choice take a lot of screen and may
need scrolling. Mode 1 is the most readable.

## Untested

- Nothing has been run in the game: neither override method, the `<br>` row breaks, or the
  layout.
- No copy of the Chinese language was available while building this. Chinese file names
  (`Localization/Chinese/chinese.loca`) are expected, not seen. The tool reads whatever `.loca`
  files are under `Localization/Chinese/`.
- Name spellings and readings (阿斯代伦 Āsīdàilún and so on) were not checked against the game's
  Chinese text. Pinyin is automatic and will sometimes pick a wrong reading or word break.
- Windows has not been tried. Multiplayer and achievements have not been checked.

## Development

```
python3 -m venv .cache/venv
.cache/venv/bin/pip install -r requirements.txt pytest
.cache/venv/bin/python -m pytest
BG3_GAME_DIR="<game folder>" .cache/venv/bin/python -m pytest
```

Tests use made-up data. `tests/make_fake_game.py` builds a stand-in game folder from files taken
out of a real copy, with generated Chinese, for full-size runs. Game files are never committed.

## License

MIT for this code. The game and its text belong to Larian Studios.
