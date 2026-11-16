"""The site's choices (tools/site.json): the release, the years, the places, the month rules and the
methods with their engine presets and settings. Every tool reads them from here."""

from __future__ import annotations

import json
from pathlib import Path

SITE = json.loads((Path(__file__).resolve().parent / "site.json").read_text())
RELEASE = SITE["release"]
FIRST, LAST = SITE["years"]
REGION = SITE["region"]
PLACES = SITE["places"]
ALT_RULES = SITE["month_rules"]  # besides the default (aparāhṇa) rule of the base files
METHODS = SITE["methods"]
PRESET = {m: v["preset"] for m, v in METHODS.items()}
LABELS = {m: v["label"] for m, v in METHODS.items()}
# the methods whose mean Jupiter at sunrise the site stores beside the year files (tools/mean_jupiter.py)
MEAN_JUPITER = sorted(m for m, v in METHODS.items() if v.get("mean_jupiter"))
# the lunar elements the page shows (no yoga or karaṇa, by the owner's choice of 30 Oct 2026): its seam counts
# (tools/manifest.py) count a day whose seam flag is one of these
SEAM_FLAGS = ("seam:tithi", "seam:nakshatra")


def expected_set(method: str, year: int) -> dict[str, str]:
    """The engine settings (--set) the build prescribes for a method and year."""
    v = METHODS[method]
    out = dict(v.get("set", {}))
    for y, extra in sorted(v.get("set_from_year", {}).items(), key=lambda kv: int(kv[0])):
        if year >= int(y):
            out.update(extra)
    return out


def observer(place: str) -> str:
    return f"{REGION}/{place}"
