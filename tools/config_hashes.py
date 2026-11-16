"""The config hash of every run of the build, from the engine: what tools/regenerate.py requires of a year file
before it counts the file as written.

Usage: python tools/config_hashes.py --engine <site-packages of the pinned release> --out <file.json>

One hash per method, place, month rule (the default and each alternative of tools/site.json) and run of
settings (tools/site.json's set and set_from_year): the engine's config_hash of open_config with the
overrides tools/build_data.py gives the same run (build_data.overrides). Written as
{"<method>/<place>/<rule>/<first year>": hash}, with "rule" "default" for the base files and <first year>
the first year of that run of settings; and for a method tools/site.json marks mean_jupiter,
"<method>/<place>/mean_jupiter/<first year of the site>", the configuration tools/mean_jupiter.py searches
under (no overrides; such a method has one run of settings). The engine is checked first (tools/engine_check.py).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from config import ALT_RULES, FIRST, LAST, MEAN_JUPITER, METHODS, PLACES, PRESET, expected_set, observer
from engine_check import engine_arg, engine_source

SOURCE = engine_source(engine_arg(sys.argv))

from build_data import overrides
from jyotirganita import open_config


def runs(method: str) -> list[tuple[int, dict[str, str]]]:
    """The runs of settings of a method over the site's years and the year after: (first year, settings)."""
    out: list[tuple[int, dict[str, str]]] = []
    for y in range(FIRST, LAST + 2):
        st = expected_set(method, y)
        if not out or out[-1][1] != st:
            out.append((y, st))
    return out


def main() -> None:
    engine = Path(SOURCE["path"])
    out = Path(sys.argv[sys.argv.index("--out") + 1])
    hashes = {}
    for m in METHODS:
        for first, st in runs(m):
            for pl in PLACES:
                for rule in (None, *ALT_RULES):
                    c = open_config(engine, PRESET[m], observer(pl), **overrides(rule, st))
                    hashes[f"{m}/{pl}/{rule or 'default'}/{first}"] = c.config_hash
    # mean Jupiter files: the search's configuration, open_config with no overrides (tools/mean_jupiter.py)
    for m in MEAN_JUPITER:
        for pl in PLACES:
            hashes[f"{m}/{pl}/mean_jupiter/{FIRST}"] = open_config(engine, PRESET[m], observer(pl)).config_hash
    out.write_text(json.dumps({"engine": {k: SOURCE[k] for k in ("version", "source")}, "hashes": hashes}, indent=1) + "\n")
    print(f"{out}: {len(hashes)} config hashes")


if __name__ == "__main__":
    main()
