"""The data files a pack ships, by SHA-256: shared by tools/check_build.py (which records them) and
tools/pack.py (which hashes each file as it packs it and stops on any that differs).

The files: every year file <method>/<place>/<year>[.<rule>].json, every index file index/<m>/<pl>/<rule>.bin,
manifest.json and names.json, as paths relative to the data folder.
"""

from __future__ import annotations

import hashlib
from pathlib import Path


def shipped(data: Path) -> list[Path]:
    years = [f for f in data.glob("*/*/*.json") if f.parts[-3] not in ("names", "csv", "index")]
    return sorted([*years, *data.glob("index/*/*/*.bin"), data / "manifest.json", data / "names.json"])


def file_hashes(data: Path) -> dict[str, str]:
    return {str(f.relative_to(data)): hashlib.sha256(f.read_bytes()).hexdigest() for f in shipped(data)}
