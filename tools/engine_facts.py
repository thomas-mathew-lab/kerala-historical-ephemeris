"""Write data/facts.json: the facts the page needs besides the day files, read from the engine.

Usage: python tools/engine_facts.py --engine <site-packages of the pinned release> --out <data dir>

The engine is checked first (tools/engine_check.py). Written, each from the engine's own loaders:
- places: each place's modern longitude east, in degrees (the engine's cited coordinates,
  regions.places.load_modern_place), which the page uses to turn local mean time into a civil clock;
- civil: the periods of force of the civil standards the page's official-clock option shows
  (CIVIL_STANDARDS, in order), from the engine's time_standards records: the first civil day of
  each period (JDN), its offset east of UTC in minutes (exact, as a fraction string, and as a
  number), war time or not, and the standard's id and title;
- kollam_era_jdn: the epoch of the Kollam era in the engine's era records (data/eras/kollam.yaml),
  the first day of its year 0 (under the Siṃha year start);
- kollam_kanya_epoch_jdn: the epoch of the era's Kanyā year start in the same record (its year_starts.kanya
  epoch), before which the page shows a day as before the era under a Kanyā start, as the engine counts it;
- delta_t: for the method whose prescribed settings change its ΔT model in a year (tools/site.json
  set_from_year), the year, the model before and after (each as the engine resolves the preset with the
  settings of that side), the last day of each model's stated range (the civil day, JDN, of its end as a TT
  instant, from the engine's range_tt), and ΔT after minus ΔT before in seconds at the start of the year
  (the engine's decimal year), which the Methods and Period covered sections state; null when no method
  changes its model (tools/manifest.py then refuses the build: the page's text describes the change);
- excluded_methods: the engine's grade (method_status) of each method the page names as not included.
Nothing here is computed by the site: the values are the engine's, changed only in unit (days to minutes).
"""

from __future__ import annotations

import json
import math
import sys
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from config import METHODS, PLACES, PRESET, REGION, expected_set
from engine_check import engine_arg, engine_source

SOURCE = engine_source(engine_arg(sys.argv))

from jyotirganita import open_config
from jyotirganita.data.datum import context_for
from jyotirganita.data.eras import load_eras
from jyotirganita.data.time_standards import load_time_standards
from jyotirganita.regions.places import load_modern_place

CIVIL_STANDARDS = ["madras_time", "ist"]  # the official clocks of the period, as the page names them
EXCLUDED = {"drgganita": "drgganita_kerala"}  # the methods the page names as not included, with the preset whose grade it states
MODERN_PRESET = "modern_antiquity"  # the preset whose cited coordinates the engine uses for the places


def civil_day(t) -> int:
    """The civil day (JDN) of a TT instant: JDN = floor(JD + 0.5)."""
    return math.floor(t.jd_whole + t.jd_fraction + 0.5)


def delta_t_change(engine: Path) -> dict | None:
    """The ΔT model change of the build's settings (module docstring), or None: the models are those of the
    engine's own runs (open_config(...).run.engine.delta_t) under each side's settings."""
    found = []
    for m, v in METHODS.items():
        for y in sorted(int(k) for k in v.get("set_from_year", {})):
            runs = [open_config(engine, PRESET[m], f"{REGION}/{PLACES[0]}", **expected_set(m, yy)).run.engine
                    for yy in (y - 1, y)]
            models = [getattr(r, "delta_t", None) for r in runs]
            if None not in models and models[0].id != models[1].id:
                found.append((m, y, runs))
    if not found:
        return None
    if len(found) > 1:
        raise SystemExit(f"more than one change of ΔT model in the settings: {[(m, y) for m, y, _ in found]}; the page states one")
    m, y, (before, after) = found[0]
    out = {"method": m, "year": y}
    for side, r in (("before", before), ("after", after)):
        end = r.delta_t.range_tt()[1]
        out[side] = {"model": r.delta_t.id, "range_end_jdn": civil_day(end) if end is not None else None}
    t = before.scales.tt_of_decimal_year(float(y))
    out["difference_s"] = after.delta_t.delta_t(t) - before.delta_t.delta_t(t)
    return out


def main() -> None:
    engine = Path(SOURCE["path"])
    out = Path(sys.argv[sys.argv.index("--out") + 1])
    places = {}
    for pl in PLACES:
        config = open_config(engine, MODERN_PRESET, f"{REGION}/{pl}")
        mp = load_modern_place(engine, REGION, pl, config.records.data)
        places[pl] = {"longitude_deg": str(mp.longitude_deg), "longitude": float(mp.longitude_deg)}
    held = load_time_standards(engine, context_for(engine))
    civil = []
    for sid in CIVIL_STANDARDS:
        ts = held[sid]
        for p in ts.periods:
            if p.start is None:
                raise SystemExit(f"{sid}: a period with no start; the page needs each period's first day")
            minutes = Fraction(p.offset) * 1440
            civil.append({"from_jdn": p.start.value, "to_jdn": p.end.value if p.end else None, "offset_min": str(minutes),
                          "offset": float(minutes), "war_time": p.war_time, "standard": sid, "title": ts.title})
    civil.sort(key=lambda c: c["from_jdn"])
    for a, b in pairwise(civil):
        # each period ends where the next begins (to_jdn is the first day after it); only the last may be open
        if a["to_jdn"] is None or a["to_jdn"] != b["from_jdn"]:
            raise SystemExit(f"civil periods leave a gap or overlap at JDN {a['to_jdn']} / {b['from_jdn']}")
    kollam = load_eras(engine / "jyotirganita" / "data", context_for(engine), engine)["kollam"].era
    era, kanya = kollam.epoch.value, kollam.year_starts["kanya"].epoch.value
    doc = {"engine": {k: SOURCE[k] for k in ("version", "source")}, "places": places, "civil": civil,
           "kollam_era_jdn": era, "kollam_kanya_epoch_jdn": kanya, "delta_t": delta_t_change(engine),
           "excluded_methods": {m: str(open_config(engine, p, f"{REGION}/{PLACES[0]}").run.provenance["method_status"])
                                for m, p in EXCLUDED.items()}}
    (out / "facts.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    print(f"{out / 'facts.json'}: {len(places)} places, {len(civil)} civil periods")


if __name__ == "__main__":
    main()
