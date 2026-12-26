"""Reads text, dialogue handle lists and fonts from the player's own paks."""
from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath

import game_files
import installer
import lsf
from loca import Loca
from lspk import Pak, PakError


def natural(name: str) -> list:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name.lower())]


class GameData:
    """Every package under Data/, lowest precedence first.

    A package with a higher priority byte wins (Larian's patches use 1 and up). Between equal
    priorities the later name wins, which is this tool's assumption.
    """

    def __init__(self, game_dir: Path):
        self.game_dir = game_dir
        data = game_dir / "Data"
        paks = []
        for path in [*data.glob("*.pak"), *data.glob("Localization/**/*.pak")]:
            relative = path.relative_to(game_dir).as_posix()
            if relative == installer.MOD_PAK or path.name.lower() in game_files.SKIP_PAKS:
                continue
            if re.search(r"_\d+\.pak$", path.name) and path.with_name(
                    re.sub(r"_\d+\.pak$", ".pak", path.name)).is_file():
                continue  # a further part of a multi-part package
            paks.append(Pak(path))
        self.paks = sorted(paks, key=lambda p: (p.priority, natural(p.path.name)))
        self.files: dict[str, Pak] = {}
        for pak in self.paks:
            for name in pak.entries:
                self.files[name] = pak

    def read(self, name: str) -> bytes:
        return self.files[name].read(name)

    def locas(self, language: str) -> dict[str, bytes]:
        prefix = f"Localization/{language}/"
        found = {}
        for name in sorted(self.files):
            if name.startswith(prefix) and name.endswith(".loca"):
                parts = PurePosixPath(name).parts
                if ".." in parts or "\\" in name or ":" in name:
                    raise PakError(f"Unsafe file name in a package: {name}")
                found[name] = self.read(name)
        return found

    def handles(self, pattern: re.Pattern, cache: Path | None = None) -> set[str]:
        """Text handles named by every file that matches ``pattern``; cached until a package changes."""
        names = sorted(n for n in self.files if pattern.search(n))
        stamp = {p.path.name: [p.path.stat().st_size, p.path.stat().st_mtime_ns]
                 for p in {self.files[n] for n in names}}
        key = {"stamp": stamp, "files": len(names), "pattern": pattern.pattern}
        if cache and cache.is_file():
            saved = json.loads(cache.read_text(encoding="utf-8"))
            if saved.get("key") == key:
                return set(saved["handles"])
        found: set[str] = set()
        for name in names:
            try:
                found |= lsf.handles(self.read(name))
            except lsf.LsfError as error:
                raise PakError(f"{name}: {error}") from error
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({"key": key, "handles": sorted(found)}), encoding="utf-8")
        return found


def texts(locas: dict[str, bytes]) -> dict[str, str]:
    merged: dict[str, str] = {}
    for data in locas.values():
        merged.update(Loca(data).texts())
    return merged
