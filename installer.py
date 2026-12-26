"""Finds the game on Windows and Linux, and installs / uninstalls the override.

Only new files are added under <game>/Data; no game file is opened for writing. A record file
lists what was added. A file that is already at one of those places (another mod's) is left
alone unless the user asks to replace it, and then it is kept aside and put back on uninstall.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import game_files

IS_WINDOWS = os.name == "nt"
RUN_CMD = "windows.bat" if IS_WINDOWS else "./steamos.sh"
GAME_FOLDER = "Baldurs Gate 3"

RECORD = "Data/bg3_pinyin_subtitles.json"
MOD_PAK = "Data/zz_bg3_pinyin_subtitles.pak"  # only with --method pak
MOD_PAK_PRIORITY = 50
BACKUP_SUFFIX = ".pinyin-backup"

LINUX_STEAM_ROOTS = ("~/.local/share/Steam", "~/.steam/steam",
                     "~/.var/app/com.valvesoftware.Steam/.local/share/Steam")


class InstallError(Exception):
    pass


def is_game_dir(path: Path) -> bool:
    return all((path / pak).is_file() for pak in game_files.BASE_PAKS) and \
        any((path / "bin" / exe).is_file() for exe in game_files.EXECUTABLES)


def steam_libraries(root: Path) -> list[Path]:
    """A Steam folder plus every extra library (other drives, SD cards) it knows about."""
    libraries = [root]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    if vdf.is_file():
        text = vdf.read_text(encoding="utf-8", errors="replace")
        libraries += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    return libraries


def _steam_roots() -> list[Path]:
    if not IS_WINDOWS:
        return [Path(root).expanduser() for root in LINUX_STEAM_ROOTS]
    roots = [Path(r"C:\Program Files (x86)\Steam")]
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            roots.insert(0, Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except OSError:
        pass
    return roots


def find_game_dir(given: str | None) -> Path:
    if given:
        path = Path(given).expanduser().resolve()
        if is_game_dir(path):
            return path
        raise InstallError(f"Not a Baldur's Gate 3 folder (no Data/Gustav.pak and bin/bg3): {path}")
    for root in _steam_roots():
        for library in steam_libraries(root):
            path = library / "steamapps" / "common" / GAME_FOLDER
            if is_game_dir(path):
                return path
    raise InstallError("Could not find Baldur's Gate 3.\n"
                       f'Pass its folder: {RUN_CMD} --game-dir "<path to>/{GAME_FOLDER}"')


def game_is_running() -> bool:
    names = set(game_files.EXECUTABLES)
    if IS_WINDOWS:
        try:
            listing = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                                     errors="replace", timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            return False
        return any(row and row[0].lower() in names for row in csv.reader(io.StringIO(listing)))
    for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            program = cmdline.read_bytes().split(b"\0")[0]
        except OSError:
            continue
        if re.split(rb"[\\/]", program)[-1].lower().decode("utf-8", "replace") in names:
            return True
    return False


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, data: bytes) -> None:
    temporary = path.with_name(path.name + ".new")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _inside(game_dir: Path, name: str) -> Path:
    path = game_dir / name
    if game_dir.resolve() not in path.resolve().parents:
        raise InstallError(f"Refusing a path outside the game folder: {name}")
    return path


def read_record(game_dir: Path) -> dict:
    empty = {"files": {}, "backups": [], "folders": []}
    try:
        record = json.loads((game_dir / RECORD).read_text(encoding="utf-8"))
        return {**empty, **record}
    except FileNotFoundError:
        return empty
    except (ValueError, TypeError) as error:
        raise InstallError(f"Damaged install record: {game_dir / RECORD}") from error


def _save_record(game_dir: Path, record: dict) -> None:
    _write(game_dir / RECORD, json.dumps(record, indent=2).encode())


def _check_closed() -> None:
    if game_is_running():
        raise InstallError("Baldur's Gate 3 is running. Close it and run this again.")


def _remove(game_dir: Path, record: dict, name: str) -> None:
    """Take out one installed file and put back whatever it had replaced."""
    path = _inside(game_dir, name)
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if path.is_file() and _sha256(path) != record["files"][name]:
        print(f"[WARN] Keeping {path}: something else changed it after this tool installed it")
        if name in record["backups"]:
            print(f"[WARN] The file it replaced earlier is still here: {backup}")
    else:
        if path.is_file():
            path.unlink()
            print(f"[OK] Removed {path}")
        if name in record["backups"] and backup.is_file():
            os.replace(backup, path)
            print(f"[OK] Restored the earlier {path}")
    del record["files"][name]
    if name in record["backups"]:
        record["backups"].remove(name)


def install(game_dir: Path, files: dict[str, bytes], replace_existing: bool = False) -> None:
    """``files`` maps a path inside the game folder to its contents."""
    _check_closed()
    record = read_record(game_dir)
    foreign = []
    for name in files:
        path = _inside(game_dir, name)
        if path.is_file() and record["files"].get(name) != _sha256(path):
            foreign.append(name)
    if foreign:
        listing = "\n  ".join(str(game_dir / name) for name in foreign)
        if not replace_existing:
            raise InstallError("These files are already there and were not installed by this tool "
                               f"(another translation mod?):\n  {listing}\nNothing was changed. To keep them aside "
                               "and put them back on uninstall, add --replace-existing.")
        for name in foreign:
            if (game_dir / (name + BACKUP_SUFFIX)).exists():
                raise InstallError(f"A backup already exists: {game_dir / (name + BACKUP_SUFFIX)}\n"
                                   "Move it somewhere safe and run this again.")

    for name in [n for n in record["files"] if n not in files]:  # left over from the other method
        _remove(game_dir, record, name)

    for name in files:  # remember the folders we create, so uninstall can take them away
        missing = []
        for parent in Path(name).parents:
            if not (game_dir / parent).exists():
                missing.append(parent.as_posix())
        record["folders"] = sorted(set(record["folders"]) | set(missing))
    new_backups = [n for n in foreign if n not in record["backups"]]
    record["backups"] += new_backups
    record["files"].update({name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    # The record goes first: an interrupted install can then still be uninstalled cleanly.
    _save_record(game_dir, record)
    for name in foreign:
        path = game_dir / name
        os.replace(path, path.with_name(path.name + BACKUP_SUFFIX))
        print(f"[OK] Kept your file aside: {path.name}{BACKUP_SUFFIX}")
    for name, data in files.items():
        path = game_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        _write(path, data)
        print(f"[ACTIVE] Installed {path}")


def uninstall(game_dir: Path) -> None:
    _check_closed()
    record = read_record(game_dir)
    if not record["files"]:
        print(f"[OK] Nothing to remove: the mod is not installed in {game_dir}")
        (game_dir / RECORD).unlink(missing_ok=True)
        return
    for name in list(record["files"]):
        _remove(game_dir, record, name)
    (game_dir / RECORD).unlink()
    for folder in sorted(record["folders"], key=len, reverse=True):
        path = _inside(game_dir, folder)
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    print("[DONE] Uninstalled. Game files were never changed.")


def fail(message: object) -> None:
    sys.exit(f"[ERROR] {message}")
