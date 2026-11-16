"""Write mean Jupiter beside the year files, from the engine's own search.

Usage: python tools/mean_jupiter.py --engine <site-packages of the release> --out build/data \
           --method parahita --place thrissur --from 1825 --to 1849

The pinned release of jyotirganita (tools/site.json; checked file by file before any of its code runs,
tools/engine_check.py) gives true planets in its day records and no mean longitude. Its public search
command does: a `planet_rasi` constraint on Jupiter with `position: mean` reports, on every day it
matches, the siddhantic engine's mean longitude of Jupiter for that day, exact, in the match's
evidence. A query naming all twelve rāśis matches every day, so one search over the years asked for
yields the mean longitude of each of their days. This tool runs that search (the engine's command line,
in a child process of the same checked environment) and copies the values, changed only in unit:

- data/<method>/<place>/<year>.mean_jupiter.json: per day of the year (1 January to 31 December in the
  calendar in civil use, as the base year file), the mean sidereal longitude of Jupiter in arc-minutes
  completed (floored, 0-21599), the rounding of the true planets in the base file. The instant is the
  place's mean sunrise for Parahita and the Āryabhaṭīya (the deśāntara applied, no cara or bhujāntara;
  engine siddhantic/engine.py `_mean`), so not exactly the instant of the true planets in the base file,
  and the method's own computed sunrise for the Sūrya-siddhānta; the difference is under an arc-minute.
  (The files' `units` text says "at sunrise" and is kept as released.)

Every value is checked as it is read, and the tool stops (exit 1, nothing written for that span) on any
failure:
- each line an exact match of the method asked for, by the engine checked, at the place asked for;
- the configuration the one asked for: the config_hash of open_config(preset, observer) with no
  overrides, the reading profile asked for, and the query hash the engine's canonical hash of the query
  sent (search/query.py canonical_sha256: sorted keys, (",", ":"), ASCII);
- the days consecutive and complete from the day before the first year to the last day of the last
  year;
- the evidence Jupiter's, `position: "mean"`, 0 <= longitude < 360, with the rāśi index of its
  longitude;
- each day's longitude the day before's plus the day before's reported daily motion, exactly (the
  engine defines a mean daily motion as the next day's longitude less this day's, io/record.py
  `motion`, so the chain is its contract, and a dropped or doubled row breaks it);
- each day's longitude equal, exactly, to the engine's day computation's mean longitude of Jupiter for
  that day (`config.run.day(jdn).mean`, io/record.py `lon`), which ties each search line to its own day
  and so catches a dropped, doubled or shifted row. The search reads that same call, so this is the same
  engine value read a second way, not a second computation: it cannot catch an error in the engine's mean.
The day before the first year is searched only to start the chain.

Text methods only: the modern engine computes no mean longitude (the engine refuses `position: mean`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from fractions import Fraction
from pathlib import Path
from typing import Any

from config import METHODS, PRESET, observer
from engine_check import engine_arg, engine_source

SOURCE = engine_source(engine_arg(sys.argv)) if __name__ == "__main__" else None

import jyotirganita
from jyotirganita import open_config
from jyotirganita.api import _jdn
from jyotirganita.core.types import JDN
from jyotirganita.io.dates import parse_cli_date

ELEMENT = "mean_jupiter"
RASIS = ["mesha", "vrishabha", "mithuna", "karkata", "simha", "kanya", "tula", "vrishchika", "dhanu",
         "makara", "kumbha", "mina"]
PROFILE = "kerala_default"
# the child runs the engine's command line from the checked package and nothing else
CHILD = ("import sys, pathlib, jyotirganita\n"
         "if pathlib.Path(jyotirganita.__file__).resolve().parent != pathlib.Path(sys.argv[1]).resolve() / 'jyotirganita':\n"
         "    sys.exit('the child imported another jyotirganita')\n"
         "from jyotirganita.io.cli import main\n"
         "sys.exit(main(sys.argv[2:]))\n")


def civil(y: int, m: int, d: int) -> dict[str, Any]:
    """A tagged date in the calendar in civil use (Julian to 1752-09-02, Gregorian from 1752-09-14)."""
    cal = "julian" if (y, m, d) <= (1752, 9, 2) else "gregorian"
    return {cal: {"y": y, "m": m, "d": d}}


def jdn_of(tagged: dict[str, Any]) -> int:
    (cal, v), = tagged.items()
    return _jdn(parse_cli_date(f"{cal}:{v['y']}-{v['m']:02d}-{v['d']:02d}")).value


def year_span(y: int) -> tuple[int, int]:
    """The JDN of 1 January and of 31 December of the AD year in civil use (as tools/build_data.py)."""
    return jdn_of(civil(y, 1, 1)), jdn_of(civil(y, 12, 31))


def query(first_year: int, last_year: int) -> dict[str, Any]:
    return {
        "reading_profile": PROFILE,
        "window": {"from": civil(first_year - 1, 12, 31), "to": civil(last_year, 12, 31)},
        "constraints": [{"element": "planet_rasi", "body": "jupiter", "position": "mean", "value": RASIS}],
    }


def canonical_sha256(doc: Any) -> str:
    """The engine's query hash (search/query.py canonical_sha256), recomputed here."""
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()


def fail(msg: str) -> None:
    raise SystemExit(f"mean_jupiter: {msg}")


def run(engine: Path, method: str, place: str, y0: int, y1: int, work: Path) -> tuple[list[tuple[int, Fraction]], dict[str, Any]]:
    """The search's (jdn, mean longitude) for every day from 31 Dec y0-1 to 31 Dec y1, checked."""
    q = query(y0, y1)
    qfile = work / f"q-{method}-{place}-{y0}-{y1}.json"
    qfile.write_text(json.dumps(q))
    cmd = [sys.executable, "-c", CHILD, str(engine), "search", "--preset", PRESET[method],
           "--observer", observer(place), "--query", str(qfile), "--jsonl", "-"]
    env = {**os.environ, "PYTHONPATH": str(engine), "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTHONPYCACHEPREFIX", None)
    first, last = jdn_of(q["window"]["from"]), jdn_of(q["window"]["to"])
    config = open_config(engine, PRESET[method], observer(place))
    run_ = config.run
    mean_key = run_.resolved.model.planets["jupiter"].mean
    want = {"config_hash": config.config_hash, "query_sha256": canonical_sha256(q), "reading_profile": PROFILE}
    out: list[tuple[int, Fraction]] = []
    head: dict[str, Any] = {}
    prev_dm: Fraction | None = None
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, env=env, text=True) as p:
        assert p.stdout is not None
        for line in p.stdout:
            r = json.loads(line)
            jdn = r["dates"]["jdn"]
            where = f"{method} {place} JDN {jdn}"
            if r["class"] != "match" or r["method_id"] != method or r["numeric"] != "exact":
                fail(f"{where}: not an exact match of {method} ({r['class']}, {r['method_id']}, {r['numeric']})")
            prov = r["provenance"]
            if prov["version"] != jyotirganita.__version__ or prov["observer"] != observer(place):
                fail(f"{where}: engine {prov['version']} at {prov['observer']}")
            cfg = {"config_hash": prov["config_hash"], "query_sha256": prov["search"]["query_sha256"],
                   "reading_profile": prov["search"]["reading_profile"],
                   "search_flags": sorted(f for f in r["flags"] if f.startswith("provisional:search."))}
            if {k: cfg[k] for k in want} != want:
                fail(f"{where}: configuration {[cfg[k] for k in want]}, not the one asked for {list(want.values())}")
            if not head:
                head = cfg
            elif cfg != head:
                fail(f"{where}: the configuration changed within the search")
            if jdn != first + len(out):
                fail(f"{where}: expected JDN {first + len(out)} (a day missing, doubled or out of order)")
            cs = r["constraints"]
            if len(cs) != 1 or not cs[0]["matched"]:
                fail(f"{where}: not the one matched constraint")
            e = cs[0]["evidence"]
            if e["body"] != "jupiter" or e["position"] != "mean":
                fail(f"{where}: evidence is {e['body']} {e['position']}, not jupiter mean")
            lon, dm = Fraction(e["longitude"]["exact"]), Fraction(e["daily_motion"]["exact"])
            if not 0 <= lon < 360 or e["index"] != int(lon // 30) + 1:
                fail(f"{where}: longitude {float(lon)} and rāśi index {e['index']} disagree")
            if prev_dm is not None and (lon - out[-1][1]) % 360 != prev_dm:
                fail(f"{where}: longitude is not the day before's plus its daily motion")
            if Fraction(run_.day(JDN(jdn)).mean[mean_key]) % 360 != lon:
                fail(f"{where}: longitude differs from the engine's day computation for that day")
            out.append((jdn, lon))
            prev_dm = dm
    if p.returncode != 0:
        fail(f"{method} {place} {y0}-{y1}: the search exited {p.returncode}")
    if len(out) != last - first + 1:
        fail(f"{method} {place} {y0}-{y1}: {len(out)} days, expected {last - first + 1}")
    return out, head


def main() -> None:
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("--engine", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--method", required=True)
    ap.add_argument("--place", required=True)
    ap.add_argument("--from", dest="y0", type=int, required=True)
    ap.add_argument("--to", dest="y1", type=int, required=True)
    a = ap.parse_args()
    if METHODS[a.method].get("preset", "").startswith("modern"):
        fail(f"{a.method}: the modern engine computes no mean longitude")
    if Path(jyotirganita.__file__).resolve().parent != (a.engine / "jyotirganita").resolve():
        fail(f"imported jyotirganita from {jyotirganita.__file__}, not from {a.engine}")
    if a.engine.resolve() != Path(SOURCE["path"]) or jyotirganita.__version__ != SOURCE["version"]:
        fail("the engine imported is not the engine checked")
    t0 = time.time()
    with tempfile.TemporaryDirectory() as work:  # the query file, outside the data folder
        days, head = run(a.engine, a.method, a.place, a.y0, a.y1, Path(work))
    by_jdn = dict(days)
    for y in range(a.y0, a.y1 + 1):
        f, l = year_span(y)
        doc = {
            "schema": 2,
            "element": ELEMENT,
            "method": a.method,
            "preset": PRESET[a.method],
            "observer": observer(a.place),
            "year": y,
            "engine": {"name": "jyotirganita", "version": jyotirganita.__version__, "source": SOURCE["source"],
                       "command": "search", "constraint": "planet_rasi jupiter, position mean, all twelve rasis"},
            **head,
            "units": {"mean_jupiter": "mean sidereal longitude at sunrise, arc-minutes completed"},
            "first_jdn": f,
            "days": [int(by_jdn[j] * 60) % 21600 for j in range(f, l + 1)],
        }
        p = a.out / a.method / a.place / f"{y}.{ELEMENT}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
        tmp.replace(p)
    digest = hashlib.sha256(json.dumps(head, sort_keys=True).encode()).hexdigest()[:12]
    print(f"{a.method} {a.place} {a.y0}-{a.y1}: {len(days) - 1} days, {time.time() - t0:.0f}s, config {digest}")


if __name__ == "__main__":
    main()
