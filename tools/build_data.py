"""Write the site's per-method, per-place, per-year day files from a jyotirganita tree.

Usage: python tools/build_data.py --engine <site-packages of the release> --out site/data \
           --preset parahita_kerala --observer kerala/thrissur --year 1825 [--year ...]

The engine is the PyPI release of jyotirganita that tools/site.json pins, checked file by file
before it is imported (tools/engine_check.py).

One file per method, place and AD year: data/<method>/<place>/<year>.json. The
year runs from 1 January in the calendar in civil use: Julian up to 2 Sept 1752,
Gregorian from 14 Sept 1752 (the British change, as Pillai), so 1752 is short.

Every value is copied from the engine's record or changed only in unit and
rounding, stated here and on the site's conventions page:
- clock times: Thrissur local mean time, minutes after local mean midnight,
  rounded to the nearest minute (halves up), from the record's nāḍikās after
  local midnight (1 nāḍikā = 24 minutes; the engine's mean reckoning);
- nāḻikā: vināḻikās (60 to a nāḻikā) rounded to the nearest (halves up);
- planets: sidereal longitude at sunrise, in arc-minutes completed (floored);
- saṅkrānti: the rāśi entered and the instant, from the record's nāḍikās after that day's sunrise.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from fractions import Fraction
from pathlib import Path
from typing import Any

from engine_check import engine_arg, engine_source

# the engine is checked before any of its code is imported (tools/engine_check.py)
SOURCE = engine_source(engine_arg(sys.argv)) if __name__ == "__main__" else None

import jyotirganita
from jyotirganita import generate, open_config
from jyotirganita.api import _jdn, dumps
from jyotirganita.core.types import JDN
from jyotirganita.io.dates import parse_cli_date

COLS = [
    "jdn", "julian", "gregorian", "weekday", "kali_year", "saka_year", "kollam", "kali_day",
    "sankranti", "sunrise", "sunset", "tithi", "nakshatra", "planets", "flags",
]
PLANETS = ["sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"]
NAMES: dict[str, Any] = {}
RASI: dict[int, str] = {}
WEEKDAY: dict[int, str] = {}


def q(v: Any) -> Fraction:
    if isinstance(v, dict) and "exact" in v:
        return Fraction(v["exact"])
    if isinstance(v, (int, float)):
        return Fraction(v)
    raise ValueError(f"not a number: {v!r}")


def after_midnight(leaf: dict[str, Any]) -> Fraction:
    """Nāḍikās after local midnight: the siddhantic leaf as given; the modern one from its
    clock reading (`local`, hh:mm:ss on the preset's standard, here lmt), 1440 seconds a nāḍikā."""
    if "nadika_after_local_midnight" in leaf:
        return q(leaf["nadika_after_local_midnight"])
    if leaf.get("standard") != "lmt":
        raise ValueError(f"clock standard {leaf.get('standard')!r}: the site shows local mean time")
    h, m, sec = (int(x) for x in leaf["local"].split(":"))
    return Fraction(h * 3600 + m * 60 + sec, 1440)


def half_up(x: Fraction) -> int:
    return math.floor(x + Fraction(1, 2))


def clock(nadika_after_midnight: Fraction) -> int:
    """Minutes after local mean midnight, nearest minute (1 nāḍikā = 24 minutes)."""
    return half_up(nadika_after_midnight * 24)


def vin(nadika: Fraction) -> int:
    """Vināḻikās, nearest (60 to a nāḻikā)."""
    return half_up(nadika * 60)


def name(n: dict[str, Any]) -> str:
    NAMES.setdefault(n["id"], n["forms"])
    return n["id"]


def endings(rows: list[dict[str, Any]], sunrise: Fraction) -> list[list[Any]]:
    """The element current at sunrise with its end, then any other that ends within the day."""
    out = []
    for r in rows:
        if not r["assigned"] and r.get("end") is None:
            continue
        n = r["name"]
        nid = name(n["name"]) if "paksa" in n else name(n)
        e = q(r["ends_nadika_after_sunrise"])
        out.append([r["index"], nid, clock(sunrise + e), vin(e)])
    return out


def era_year(e: Any) -> Any:
    return e["year"] if isinstance(e, dict) else e


def slim(r: dict[str, Any]) -> list[Any]:
    d, eras = r["dates"], r["eras"]
    sr, ss = after_midnight(r["sunrise"]), after_midnight(r["sunset"])
    masa = r["masa"]
    if isinstance(masa, dict):
        RASI[masa["rasi_index"]] = name(masa["name"])
    WEEKDAY[r["weekday"]["index"]] = name(r["weekday"]["name"])
    kol = eras.get("kollam", "not_in_preset")
    if isinstance(kol, dict):
        kollam = [kol["year"], name(kol["masa"]), kol["day"]]
    elif isinstance(masa, dict) and "day" in masa:  # before the Kollam era: the solar month and day, no year
        kollam = [None, name(masa["name"]), masa["day"]]
    else:
        kollam = kol
    kali = eras.get("kali", {})
    planets = []
    for b in PLANETS:
        p = r["planets"][b]
        planets.append(math.floor(q(p["sidereal_longitude"]) * 60) % 21600)
    sk = r["sankranti"]
    return [
        d["jdn"],
        [d["julian"]["y"], d["julian"]["m"], d["julian"]["d"]],
        [d["gregorian"]["y"], d["gregorian"]["m"], d["gregorian"]["d"]],
        r["weekday"]["index"],
        era_year(kali),
        era_year(eras.get("saka", "not_in_preset")),
        kollam,
        (kali.get("ahargana", kali.get("jdn_difference")) if isinstance(kali, dict) else None),
        None if not sk else [sk["rasi_index"], clock(sr + q(sk["instant"])), vin(q(sk["instant"]))],
        [clock(sr), vin(sr)],
        [clock(ss), vin(ss - sr)],
        endings(r.get("tithi", []), sr),
        endings(r.get("nakshatra", []), sr),
        planets,
        r["flags"],
    ]


def overrides(month_rule: str | None, sets: dict[str, str]) -> dict[str, str]:
    """The engine overrides of a run: both scripts, the month rule if an alternative, and the --set settings
    (tools/config_hashes.py computes the runs' config hashes from the same)."""
    over = {"output.scripts": "latin,malayalam"}
    if month_rule:
        over["conventions.month_rule"] = month_rule
    if "conventions.month_rule" in sets:
        raise SystemExit("give the month rule with --month-rule, not --set conventions.month_rule")
    return {**over, **sets}


def year_bounds(y: int) -> tuple[JDN, JDN]:
    """1 January to 31 December of the AD year in civil use (Julian to 1752-09-02)."""
    if y < 1752:
        return parse_cli_date(f"julian:{y}-01-01"), parse_cli_date(f"julian:{y}-12-31")
    if y == 1752:
        return parse_cli_date("julian:1752-01-01"), parse_cli_date("gregorian:1752-12-31")
    return parse_cli_date(f"gregorian:{y}-01-01"), parse_cli_date(f"gregorian:{y}-12-31")


def main() -> None:
    ap = argparse.ArgumentParser(allow_abbrev=False)  # --engine only in full, as engine_check reads it
    ap.add_argument("--engine", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--preset", required=True)
    ap.add_argument("--observer", required=True)
    ap.add_argument("--year", type=int, action="append", required=True)
    ap.add_argument("--month-rule", default=None,
                    help="an alternative solar-month rule (conventions.month_rule); writes only the "
                         "columns it moves, to data/<method>/<place>/<year>.<rule>.json")
    ap.add_argument("--days", type=int, default=None,
                    help="only the first N days of the year (for a day outside the site's range, such as the day "
                         "after the last; recorded in the file as \"days_limit\")")
    ap.add_argument("--full-out", type=Path, default=None,
                    help="with --month-rule, for tools/check_build.py only: also write every column of the run's days "
                         "to this file (JSON: cols, days), so that the columns the alternative file leaves out can be "
                         "compared with the base file's")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                    help="an engine --set override (e.g. modern.ayanamsa=iae_lahiri/true); repeatable, "
                         "recorded in the year file's \"set\" field")
    a = ap.parse_args()
    if a.full_out and (not a.month_rule or len(a.year) != 1):
        raise SystemExit("--full-out goes with --month-rule and one --year")
    # the engine recorded must be the code that runs: the imported package is the one checked, in --engine
    if Path(jyotirganita.__file__).resolve().parent != (a.engine / "jyotirganita").resolve():
        raise SystemExit(f"imported jyotirganita from {jyotirganita.__file__}, not from {a.engine}; set PYTHONPATH")
    if a.engine.resolve() != Path(SOURCE["path"]):
        raise SystemExit(f"--engine {a.engine} is not the engine checked, {SOURCE['path']}")
    if jyotirganita.__version__ != SOURCE["version"]:
        raise SystemExit(f"imported jyotirganita {jyotirganita.__version__}, not {SOURCE['version']}")
    # the engine as recorded on every file: the version and the PyPI release
    ident = {"source": SOURCE["source"]}
    t0 = time.time()
    sets = dict(kv.split("=", 1) for kv in a.set)
    config = open_config(a.engine, a.preset, a.observer, **overrides(a.month_rule, sets))
    print(f"config {time.time() - t0:.1f}s")
    place = a.observer.split("/")[-1]
    for y in a.year:
        t1 = time.time()
        first, last = year_bounds(y)
        if a.days:
            last = JDN(_jdn(first).value + a.days - 1)
        days, head = [], None
        for rec in generate(config, JDN(_jdn(first).value - 1), last):
            r = json.loads(dumps(rec))
            head = head or r
            days.append(slim(r))
        prev, days = days[0], days[1:]
        if a.month_rule:
            alt = ["jdn", "kali_year", "saka_year", "kollam"]
            ix = [COLS.index(k) for k in alt]
            doc = {"schema": 2, "method": head["method_id"], "month_rule": a.month_rule, "year": y,
                   "engine": {"version": jyotirganita.__version__, **ident},
                   "config_hash": head["config_hash"],
                   "prev_day": {"kali_year": prev[4], "saka_year": prev[5], "kollam": prev[6]},
                   "cols": alt, "days": [[d[i] for i in ix] for d in days]}
            if a.full_out:
                a.full_out.write_text(json.dumps({"cols": COLS, "days": days}, ensure_ascii=False))
            p = a.out / head["method_id"] / place / f"{y}.{a.month_rule}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
            print(f"{a.preset} {place} {y} {a.month_rule}: {p.stat().st_size} bytes, {time.time() - t1:.1f}s")
            continue
        common = set(days[0][-1]).intersection(*(set(d[-1]) for d in days))
        for d in days:
            d[-1] = [f for f in d[-1] if f not in common]
        doc = {
            "schema": 2,
            "method": head["method_id"],
            "status": head["method_status"],
            "preset": a.preset,
            "observer": a.observer,
            "year": y,
            "engine": {"name": "jyotirganita", "version": jyotirganita.__version__, **ident},
            "config_hash": head["config_hash"],
            "set": sets,
            "parameters_sha256": head["parameters_sha256"],
            "time_standard": head["sunrise"]["standard"],
            "units": {
                "clock": "minutes after local mean midnight at the place, nearest minute",
                "nalika": "vinalikas (60 to a nalika), nearest; sunrise after midnight, the rest after sunrise",
                "planets": "sidereal longitude at sunrise, arc-minutes completed",
            },
            "prev_day": {"kali_year": prev[4], "saka_year": prev[5], "kollam": prev[6]},
            "flags_every_day": sorted(common),
            **({"days_limit": a.days} if a.days else {}),
            "cols": COLS,
            "days": days,
        }
        p = a.out / head["method_id"] / place / f"{y}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
        print(f"{a.preset} {place} {y}: {len(days)} days, {p.stat().st_size} bytes, {time.time() - t1:.1f}s")
    if a.month_rule or a.days:
        return  # names come from whole years under the default rule (a part year need not name every rāśi)
    names_path = a.out / "names" / f"{a.preset}-{place}.json"
    names_path.parent.mkdir(parents=True, exist_ok=True)
    out = dict(sorted(NAMES.items()))
    out["_rasi"] = [RASI[i] for i in range(1, 13)]
    out["_weekday"] = [WEEKDAY[i] for i in range(1, 8)]
    names_path.write_text(json.dumps(out, ensure_ascii=False, indent=0))


if __name__ == "__main__":
    main()
