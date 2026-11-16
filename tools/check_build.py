"""Checks of a full data build: inventory, engine, settings, days, index, fresh recomputes.

Usage: python tools/check_build.py <data dir> <engine> <python> <out report.json> --after <dir>
           [--sample N] [--seed S] [--no-recompute] [--years A-B] [--cache <dir>]

The methods, places, years, month rules and settings are those of tools/site.json; --years checks a
trial build of years A to B instead (tools/jobs.py --first A --last B).

<engine> is the site-packages folder of an environment where the pinned PyPI release is installed
(with <python> that environment's interpreter), identified and checked as tools/build_data.py does
(tools/engine_check.py, before any engine code runs). Every file's engine record must be that.
JYOTIRGANITA_KERNEL_DIR, when set, is passed to the recomputes, which run with PYTHONDONTWRITEBYTECODE=1.
--after is the folder of the year after the last (tools/jobs.py's $AFTER), which the index reads.

1. the inventory is exact: every method at every place, every year, each with its
   alternative month-rule files, which hold the same days as the base file, and no other year
   file, folder or file in the data folder (besides names, the index, the CSVs, the manifest and the
   engine facts);
   every year file names the engine of <engine> (its PyPI release and version);
   one config_hash and parameters_sha256 per method, place and run of settings ("set");
2. every day from the first to the last year is present once, in order, across files, and each year
   file runs 1 January to 31 December of its year;
3. a seeded sample is recomputed with build_data.py (default rule and both alternative rules) and must
   be identical, the alternative files too: one year per method and place, the boundary years at
   every place for every method, and N random files more.
4. the settings are prescribed, not read from the files: each base file's preset, observer and "set"
   must be those of tools/site.json for its method and year, and the recomputes of check 3 use them;
5. every year file, base and alternative, is engine-made: a config_hash and the engine of <engine>,
   and no "derived" or "pre_era_solar" mark (which earlier builds used); the ledger lists the files
   that are not;
6. the search index: every index file the manifest lists exists with its SHA-256, one per method, place
   and month rule, and each base index names the element at the next sunrise after the last day; every
   index equals, byte for byte, a fresh build from the year files and --after (build_index.py
   --verify), and each --after file is engine-made by the same engine with the prescribed settings and
   the configuration of its folder's last year;
7. what the page states besides the days: data/facts.json equals a fresh tools/engine_facts.py from
   <engine>, and the manifest's facts, engine (with the DOI of tools/site.json) and per-method day and
   seam-day counts equal those and a recount of the default-rule files (a day's flags with those every day of
   its file carries);
8. what the page shows that the stored files do not hold, against engine runs of the sampled files of check 3:
   in each alternative month-rule run, every column the alternative file leaves out equals the base file's
   (flags differ only by the month rule's provisional marker), and the Kollam years the page shows under a Kanyā
   year start (index.html kolY), under the default and each alternative month rule, equal the engine's runs with
   conventions.era.kollam.year_start=kanya. These cover the sampled files only (the boundary years at every place
   for every method, and N more): a full proof would need every file rerun, which is the build itself.
9. mean Jupiter (the methods tools/site.json marks mean_jupiter; tools/mean_jupiter.py): every base file has
   its <year>.mean_jupiter.json, with the base file's days, by the same engine, one configuration per method
   and place, values 0-21599 that step by 4 or 5 arc-minutes a day across the whole period, and the manifest
   marks the method; each sampled file of check 3 is rerun with tools/mean_jupiter.py and must equal the stored
   one (its query hash aside, which names the span searched), and its first, middle and last days must equal
   a second route through the engine (its day computation's mean longitude, not the search).
The report records the SHA-256 of the manifest and of every data file a pack ships (tools/digest.py),
so that tools/pack.py packs only the files checked. Exits 1 if any problem is found.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from config import ALT_RULES, MEAN_JUPITER, PLACES, PRESET, RELEASE, SEAM_FLAGS, SITE, expected_set, observer
from config import FIRST as SITE_FIRST
from config import LAST as SITE_LAST
from digest import file_hashes

data, engine, py, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
here = Path(__file__).resolve().parent
N = int(sys.argv[sys.argv.index("--sample") + 1]) if "--sample" in sys.argv else 12
SEED = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 20261101
if "--after" not in sys.argv:
    raise SystemExit("give --after <dir> (the year after the last, which the index reads)")
AFTER = Path(sys.argv[sys.argv.index("--after") + 1])
NO_RECOMPUTE = "--no-recompute" in sys.argv
METHODS, FIRST, LAST, RULES = sorted(PRESET), SITE_FIRST, SITE_LAST, ALT_RULES
if "--years" in sys.argv:
    FIRST, LAST = (int(x) for x in sys.argv[sys.argv.index("--years") + 1].split("-"))


ALT_COLS = ["jdn", "kali_year", "saka_year", "kollam"]
MEAN = "mean_jupiter"  # tools/mean_jupiter.py
# the base files' columns, as build_data.py defines them (read from its source, not imported)
BASE_COLS = next(ast.literal_eval(n.value) for n in ast.parse((Path(__file__).parent / "build_data.py").read_text()).body
                 if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "COLS")
# first year, pre-era, era start, Gregorian reform, British switch, each change of settings, last
BOUNDARY = sorted({FIRST, 700, 823, 824, 825, 1582, 1752, 1753, LAST}
                  | {int(y) + d for v in SITE["methods"].values() for y in v.get("set_from_year", {}) for d in (-1, 0)})
ENV = {"PYTHONPATH": str(engine), "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
       **{k: os.environ[k] for k in ["JYOTIRGANITA_KERNEL_DIR"] if k in os.environ}}
# the engine as build_data.py identifies and records it (engine_check.engine_source, run under <python>
# before any jyotirganita code)
_id = subprocess.run([py, "-c", ("import json, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
                                 "import engine_check; print(json.dumps(engine_check.engine_source(Path(sys.argv[2]))))"),
                      str(here), str(engine)], capture_output=True, text=True, env=ENV, check=False)
if _id.returncode:
    raise SystemExit(f"cannot identify the engine at {engine}: {_id.stderr.strip()}")
_src = json.loads(_id.stdout)
IDENT = {"version": _src["version"], "source": _src["source"]}
TAG = IDENT["source"]


def same_engine(e: dict) -> bool:
    """The file's engine record names this engine: its PyPI release and version, and no commit."""
    return all(e.get(k) == IDENT.get(k) for k in ("version", "commit", "source"))


report: dict = {"engine": _src, "seed": SEED, "sample": N, "boundary_years": BOUNDARY, "methods": {}, "problems": []}
for m in METHODS:
    for pl in PLACES:
        for y in range(FIRST, LAST + 1):
            for nm in [f"{y}.json"] + [f"{y}.{r}.json" for r in RULES] + ([f"{y}.{MEAN}.json"] if m in MEAN_JUPITER else []):
                if not (data / m / pl / nm).exists():
                    report["problems"].append(f"missing {m}/{pl}/{nm}")
# nothing else: the year files are exactly those prescribed, beside the names, index, CSVs and manifest
_want = {f"{m}/{pl}/{y}{r}.json" for m in METHODS for pl in PLACES for y in range(FIRST, LAST + 1)
         for r in ["", *(f".{x}" for x in RULES), *([f".{MEAN}"] if m in MEAN_JUPITER else [])]}
_extra = sorted(q.relative_to(data).as_posix() for q in data.rglob("*")
                if not q.is_dir() and q.relative_to(data).as_posix() not in _want
                and q.relative_to(data).parts[0] not in ("names", "index", "csv")
                and q.relative_to(data).as_posix() not in ("manifest.json", "names.json", "facts.json"))
_extra += sorted(q.name for q in data.iterdir() if q.is_dir() and q.name not in (*METHODS, "names", "index", "csv"))
report["problems"] += [f"not part of the build: {x}" for x in _extra]


def jdn_julian(y: int, m: int, d: int) -> int:
    a = (14 - m) // 12
    yy, mm = y + 4800 - a, m + 12 * a - 3
    return d + (153 * mm + 2) // 5 + 365 * yy + yy // 4 - 32083


def year_span(y: int) -> tuple[int, int]:
    """JDN of 1 January and 31 December of civil year y (Julian to 1752, Gregorian after)."""
    g = lambda yy, m, d: date(yy, m, d).toordinal() + 1721425
    return (jdn_julian(y, 1, 1) if y <= 1752 else g(y, 1, 1)), (jdn_julian(y, 12, 31) if y < 1752 else g(y, 12, 31))


files = []
for mdir in sorted(p for p in data.iterdir() if p.is_dir() and p.name in PRESET):
    for pdir in sorted(p for p in mdir.iterdir() if p.is_dir()):
        years = sorted(int(f.stem) for f in pdir.glob("*.json") if f.stem.isdigit())
        prints: dict = {}
        last = None
        days = 0
        for y in years:
            d = json.loads((pdir / f"{y}.json").read_text())
            want = expected_set(mdir.name, y)
            files.append((mdir.name, pdir.name, y, want))
            if d.get("set", {}) != want or d.get("preset") != PRESET[mdir.name] or d.get("observer") != observer(pdir.name):
                report["problems"].append(f"{pdir}/{y}: preset, observer or settings {d.get('set', {})} are not the prescribed {want}")
            if not same_engine(d["engine"]):
                report["problems"].append(f"{pdir}/{y}: engine {d['engine']}, not {IDENT}")
            key = json.dumps(d.get("set", {}), sort_keys=True)
            prints.setdefault(key, set()).add((d["config_hash"], d["parameters_sha256"]))
            if d["cols"] != BASE_COLS or any(len(r) != len(BASE_COLS) for r in d["days"]):
                report["problems"].append(f"{pdir}/{y}: columns differ from build_data.COLS")
            j = [r[0] for r in d["days"]]
            if last is not None and j[0] != last + 1:
                report["problems"].append(f"{pdir}/{y}: starts at JDN {j[0]}, previous file ended {last}")
            if any(b - a != 1 for a, b in zip(j, j[1:])):
                report["problems"].append(f"{pdir}/{y}: days not consecutive")
            if (j[0], j[-1]) != year_span(y):
                report["problems"].append(f"{pdir}/{y}: runs {j[0]}–{j[-1]}, not 1 January–31 December")
            for r in RULES:
                q = pdir / f"{y}.{r}.json"
                if q.exists():
                    alt = json.loads(q.read_text())
                    if "derived" not in alt:
                        prints.setdefault(f"{r} {key}", set()).add((alt.get("config_hash"), None))
                    if (alt["cols"] != ALT_COLS or any(len(x) != len(ALT_COLS) for x in alt["days"])
                            or [x[0] for x in alt["days"]] != j or not same_engine(alt["engine"]) or alt.get("month_rule") != r):
                        report["problems"].append(f"{q}: days, engine or rule differ from the base file")
            last = j[-1]
            days += len(j)
        for key, s in prints.items():
            if len(s) != 1:
                report["problems"].append(f"{pdir}: {len(s)} fingerprints under set {key}")
        report["methods"][f"{mdir.name}/{pdir.name}"] = {
            "years": [years[0], years[-1]], "files": len(years), "days": days,
            "fingerprints": {k: sorted(v)[0][0][:16] for k, v in prints.items()}}

# 5. every year file is engine-made
required: dict = {}  # (method, place, year, rule) -> reasons
for m in METHODS:
    for pl in PLACES:
        for y in range(FIRST, LAST + 1):
            for rule in ["aparahna_parts", *RULES]:
                if (data / m / pl / (f"{y}.json" if rule == "aparahna_parts" else f"{y}.{rule}.json")).exists():
                    required[(m, pl, y, rule)] = ["every file"]
ledger, made_n = [], 0
for (m, pl, y, rule), why in sorted(required.items()):
    f = data / m / pl / (f"{y}.json" if rule == "aparahna_parts" else f"{y}.{rule}.json")
    d = json.loads(f.read_text())
    made = "derived" not in d and "pre_era_solar" not in d and bool(d.get("config_hash"))
    ok = made and same_engine(d["engine"])
    entry = {"method": m, "place": pl, "year": y, "rule": rule, "reasons": sorted(set(why)),
             "engine_made": made, "engine": d["engine"].get("source") or d["engine"].get("commit"),
             "config_hash": (d.get("config_hash") or "")[:16], "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
    if not ok:  # every file is a case; only the failures are listed (data_files holds every hash)
        ledger.append(entry)
    made_n += ok
    if not ok:
        report["problems"].append(f"{f}: {', '.join(sorted(set(why)))}: not engine-made by {TAG}")
report["ledger"] = ledger
report["ledger_summary"] = {"mode": "every file", "cases": len(required),
                            "engine_made": made_n}

# 6. the search index
man = json.loads((data / "manifest.json").read_text())
for m in METHODS:
    for pl in PLACES:
        rules = man.get("index", {}).get(m, {}).get(pl, {})
        if set(rules) != {"aparahna_parts", *RULES}:
            report["problems"].append(f"index {m}/{pl}: rules {sorted(rules)}")
        for rule, e in rules.items():
            if e["file"] != f"index/{m}/{pl}/{rule}.bin":
                report["problems"].append(f"manifest: index {m}/{pl}/{rule} names {e['file']}")
            f = data / e["file"]
            if not f.exists() or hashlib.sha256(f.read_bytes()).hexdigest() != e["sha256"]:
                report["problems"].append(f"index {e['file']}: missing or SHA-256 differs from the manifest")
            elif rule == "aparahna_parts":
                import gzip, struct
                b = gzip.decompress(f.read_bytes())
                head = json.loads(b[4:4 + struct.unpack_from("<I", b, 0)[0]])
                if not head.get("after_last"):
                    report["problems"].append(f"index {e['file']}: no element for the day after the last")
# the year after the last, which the index reads: engine-made by this engine, prescribed, as its folder
for m in METHODS:
    for pl in PLACES:
        f = AFTER / m / pl / f"{LAST + 1}.json"
        if not f.exists():
            report["problems"].append(f"missing {f}")
            continue
        d, last_d = json.loads(f.read_text()), json.loads((data / m / pl / f"{LAST}.json").read_text())
        if ("derived" in d or "pre_era_solar" in d or not same_engine(d["engine"]) or d.get("config_hash") != last_d["config_hash"]
                or d.get("set", {}) != expected_set(m, LAST + 1) or d.get("preset") != PRESET[m] or d.get("observer") != observer(pl)):
            report["problems"].append(f"{f}: not engine-made by {TAG} with the prescribed settings and its folder's configuration")
_extra = sorted(q.relative_to(AFTER).as_posix() for q in AFTER.rglob("*.json")
                if q.parts[-1] == f"{LAST + 1}.json" and q.relative_to(AFTER).parts[0] not in METHODS)
report["problems"] += [f"not part of the build: {AFTER}/{x}" for x in _extra]
# every index equals a fresh build from the year files and the year after
_ix = subprocess.run([sys.executable, str(here / "build_index.py"), str(data), "--after", str(AFTER), "--verify"],
                     capture_output=True, text=True, check=False)
report["problems"] += [x for x in _ix.stdout.splitlines() if "same as a fresh build" not in x]
if _ix.returncode and not [x for x in _ix.stdout.splitlines() if "same as a fresh build" not in x]:
    report["problems"].append(f"build_index.py --verify failed: {_ix.stderr.strip()[-300:]}")
report["index_verified"] = sum("same as a fresh build" in x for x in _ix.stdout.splitlines())

# 9. mean Jupiter beside the year files of the methods site.json marks
for _m in man.get("methods", []):
    if bool(_m.get(MEAN)) != (_m["id"] in MEAN_JUPITER):
        report["problems"].append(f"manifest: {_m['id']} {MEAN} {_m.get(MEAN)}, tools/site.json {_m['id'] in MEAN_JUPITER}")
report["mean_jupiter_files"] = 0
for m in MEAN_JUPITER:
    if m not in METHODS:
        continue
    for pl in PLACES:
        prev, hashes = None, set()
        for y in range(FIRST, LAST + 1):
            f, b = data / m / pl / f"{y}.{MEAN}.json", data / m / pl / f"{y}.json"
            if not f.exists() or not b.exists():
                continue
            d, base = json.loads(f.read_text()), json.loads(b.read_text())
            hashes.add(d.get("config_hash"))
            v = d.get("days", [])
            if (d.get("element") != MEAN or d.get("method") != m or d.get("observer") != observer(pl) or d.get("year") != y
                    or d.get("preset") != PRESET[m] or not same_engine(d.get("engine", {}))
                    or d.get("first_jdn") != base["days"][0][0] or len(v) != len(base["days"])):
                report["problems"].append(f"{f}: element, method, place, year, engine or days differ from {b.name}")
                continue
            steps = [(q - p) % 21600 for p, q in zip([prev, *v], v) if p is not None]
            if any(not isinstance(x, int) or not 0 <= x < 21600 for x in v) or any(st not in (4, 5) for st in steps):
                report["problems"].append(f"{f}: a value out of range or a daily step not 4 or 5 arc-minutes")
            prev = v[-1]
            report["mean_jupiter_files"] += 1
        if len(hashes) > 1:
            report["problems"].append(f"{m}/{pl} {MEAN}: {len(hashes)} configurations")

# 7. the engine facts and the counts the page states
with tempfile.TemporaryDirectory() as _tmp:
    _p = subprocess.run([py, str(here / "engine_facts.py"), "--engine", str(engine), "--out", _tmp],
                        capture_output=True, text=True, env=ENV, check=False)
    _fresh = json.loads((Path(_tmp) / "facts.json").read_text()) if not _p.returncode else None
_held = json.loads((data / "facts.json").read_text()) if (data / "facts.json").exists() else None
if _fresh is None:
    report["problems"].append(f"engine_facts.py failed: {_p.stderr.strip()[-300:]}")
elif _held != _fresh:
    report["problems"].append("facts.json: missing or not what tools/engine_facts.py writes from this engine")
elif (man.get("facts") != {k: _fresh[k] for k in ("places", "civil", "kollam_era_jdn", "kollam_kanya_epoch_jdn", "delta_t", "excluded_methods")}
      or man.get("engine") != {**_fresh["engine"], "doi": RELEASE["doi"], "published": RELEASE["published"]}):
    report["problems"].append("manifest: facts or engine not those of facts.json and tools/site.json")
for _m in man.get("methods", []):
    _days = _seams = 0
    for pl in PLACES:
        for y in range(FIRST, LAST + 1):
            _f = json.loads((data / _m["id"] / pl / f"{y}.json").read_text())
            _fl = _f["cols"].index("flags")
            _days += len(_f["days"])
            _every = set(_f["flags_every_day"])  # flags every day of the file carries, held once
            _seams += sum(1 for d in _f["days"] if set(SEAM_FLAGS) & (_every | set(d[_fl] or [])))
    if (_m.get("days"), _m.get("seam_days")) != (_days, _seams):
        report["problems"].append(f"manifest: {_m['id']} days/seam days {_m.get('days')}/{_m.get('seam_days')}, recount {_days}/{_seams}")
report["facts_checked"] = _fresh is not None and _held == _fresh

rng = random.Random(SEED)
by = {(f[0], f[1], f[2]): f for f in files}
pick = [rng.choice([f for f in files if f[0] == m and f[1] == pl]) for m in METHODS for pl in PLACES]
pick += [by[(m, pl, y)] for m in METHODS for pl in PLACES for y in BOUNDARY if (m, pl, y) in by]
pick = [f for i, f in enumerate(pick) if f[:3] not in {g[:3] for g in pick[:i]}]
rest = [f for f in files if f not in pick]
sample = pick + rng.sample(rest, min(N, len(rest)))


# check 8 compares engine runs with what the page shows from the stored files: the columns an alternative file
# leaves out must be the base file's (in flags, only the month rule's own provisional marker may differ), and the
# page's Kollam year under a Kanyā start (index.html kolY) must be the engine's under
# conventions.era.kollam.year_start=kanya
KANYA_SET = "conventions.era.kollam.year_start=kanya"
KANYA_EPOCH_JDN = None  # from data/facts.json, below


def rule_marker(x: str) -> bool:
    """A provisional marker of the month rule run (the default's or an alternative's)."""
    return x.startswith("provisional:") and ("month_rule" in x or x[len("provisional:"):] in RULES)


def left_out_problems(base: dict, full: dict) -> list[str]:
    """The days on which a column the alternative file leaves out differs from the base file's."""
    if full["cols"] != base["cols"] or len(full["days"]) != len(base["days"]):
        return ["columns or days of the full run differ from the base file's"]
    every, bad = set(base["flags_every_day"]), []
    for x, y in zip(full["days"], base["days"]):
        for i, c in enumerate(base["cols"]):
            if c in ALT_COLS:
                continue
            if c == "flags":
                diff = set(x[i] or []) ^ (every | set(y[i] or []))
                if any(not rule_marker(f) for f in diff):
                    bad.append(f"{y[0]} flags {sorted(f for f in diff if not rule_marker(f))}")
            elif x[i] != y[i]:
                bad.append(f"{y[0]} {c}")
    return bad


def kanya_of(kol, jdn: int):
    """The Kollam cell the page shows under a Kanyā start (index.html kolY, the year current): a day before the
    Kanyā start's epoch is before the era (no year); otherwise the Siṃha month counts in the year before, and
    no year is below 0 (the engine's year count from that epoch, core/eras.py era_year)."""
    if not isinstance(kol, list) or kol[0] is None:
        return kol
    y, m, d = kol
    if jdn < KANYA_EPOCH_JDN:
        return [None, m, d]
    return [max(0, y - 1), m, d] if m == "simha" else kol


def recompute(t):
    method, place, y, st = t
    sets = [x for k, v in st.items() for x in ("--set", f"{k}={v}")]
    res = []
    base_file = data / method / place / f"{y}.json"
    with tempfile.TemporaryDirectory() as tmp:
        # the default rule and each alternative, then each again with the Kanyā year start
        for rule, kanya in [(r, False) for r in (None, *RULES)] + [(r, True) for r in (None, *RULES)]:
            stored = base_file if rule is None else data / method / place / f"{y}.{rule}.json"
            if not stored.exists():
                continue
            label = ("kanya " if kanya else "") + (rule or "default")
            out_dir = Path(tmp) / label.replace(" ", "_")
            cmd = [py, str(here / "build_data.py"), "--engine", str(engine), "--out", str(out_dir),
                   "--preset", PRESET[method], "--observer", observer(place), "--year", str(y), *sets]
            full = Path(tmp) / f"{rule}.full.json"
            if rule:
                cmd += ["--month-rule", rule]
            if kanya:
                cmd += ["--set", KANYA_SET]
            elif rule:
                cmd += ["--full-out", str(full)]
            p = subprocess.run(cmd, capture_output=True, text=True, env=ENV, check=False)
            fresh = out_dir / method / place / stored.name
            if p.returncode or not fresh.exists():
                res.append((label, "FAIL", p.stderr.strip().splitlines()[-1:]))
                continue
            if kanya:
                b, k = json.loads(stored.read_text()), json.loads(fresh.read_text())
                c, ck = b["cols"].index("kollam"), k["cols"].index("kollam")
                bad = [f"{x[0]} page {kanya_of(x[c], x[0])} engine {z[ck]}" for x, z in zip(b["days"], k["days"])
                       if kanya_of(x[c], x[0]) != z[ck]] if len(b["days"]) == len(k["days"]) else ["days differ"]
                res.append((label, "same" if not bad else "DIFFERENT", bad[:3]))
                continue
            same = json.loads(stored.read_text()) == json.loads(fresh.read_text())
            res.append((label, "same" if same else "DIFFERENT", []))
            if rule:
                bad = left_out_problems(json.loads(base_file.read_text()), json.loads(full.read_text()))
                res.append((f"{rule} columns left out", "same" if not bad else "DIFFERENT", bad[:3]))
        if method in MEAN_JUPITER:
            res += mean_recompute(method, place, y, Path(tmp))
    return t, res


# the second route of check 9: the engine's day computation (its run's DayResult.mean), not the search
ROUTE2 = (
    "import json, sys\n"
    "from fractions import Fraction\n"
    "from pathlib import Path\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import engine_check\n"
    "engine_check.engine_source(Path(sys.argv[2]))\n"
    "from jyotirganita import open_config\n"
    "from jyotirganita.core.types import JDN\n"
    "run = open_config(Path(sys.argv[2]), sys.argv[3], sys.argv[4]).run\n"
    "key = run.resolved.model.planets['jupiter'].mean\n"
    "print(json.dumps({j: int((Fraction(run.day(JDN(j)).mean[key]) % 360) * 60) % 21600 for j in json.loads(sys.argv[5])}))\n"
)


def mean_recompute(method: str, place: str, y: int, tmp: Path) -> list:
    stored = data / method / place / f"{y}.{MEAN}.json"
    if not stored.exists():
        return [(MEAN, "FAIL", ["no stored file"])]
    out_dir = tmp / MEAN
    p = subprocess.run([py, str(here / "mean_jupiter.py"), "--engine", str(engine), "--out", str(out_dir), "--method", method,
                        "--place", place, "--from", str(y), "--to", str(y)], capture_output=True, text=True, env=ENV, check=False)
    fresh = out_dir / method / place / stored.name
    if p.returncode or not fresh.exists():
        return [(MEAN, "FAIL", p.stderr.strip().splitlines()[-1:])]
    a, b = json.loads(stored.read_text()), json.loads(fresh.read_text())
    a.pop("query_sha256", None)
    b.pop("query_sha256", None)
    res = [(MEAN, "same" if a == b else "DIFFERENT", [])]
    v, j0 = a["days"], a["first_jdn"]
    days = [j0, j0 + len(v) // 2, j0 + len(v) - 1]
    q = subprocess.run([py, "-c", ROUTE2, str(here), str(engine), PRESET[method], observer(place), json.dumps(days)],
                       capture_output=True, text=True, env=ENV, check=False)
    if q.returncode:
        return res + [(f"{MEAN} second route", "FAIL", q.stderr.strip().splitlines()[-1:])]
    got = {int(k): x for k, x in json.loads(q.stdout).items()}
    bad = [f"{j} stored {v[j - j0]} engine {got[j]}" for j in days if got.get(j) != v[j - j0]]
    return res + [(f"{MEAN} second route", "same" if not bad else "DIFFERENT", bad)]


try:
    KANYA_EPOCH_JDN = json.loads((data / "facts.json").read_text())["kollam_kanya_epoch_jdn"]
except (OSError, ValueError, KeyError):
    report["problems"].append("facts.json: no kollam_kanya_epoch_jdn, so the Kanyā check (8) cannot run")
    NO_RECOMPUTE = True
# --cache <dir>: each sampled file's recompute results are kept there, so that a check cut by a time limit resumes
# where it stopped; a kept result is used only while its key holds: the SHA-256 of the stored files compared (the
# base file and its alternatives), of build_data.py and of this file, the engine and the settings
CACHE = Path(sys.argv[sys.argv.index("--cache") + 1]) if "--cache" in sys.argv else None
_TOOLS_SHA = {n: hashlib.sha256((here / n).read_bytes()).hexdigest() for n in ("build_data.py", "check_build.py", "mean_jupiter.py")}


def recompute_cached(t):
    if CACHE is None:
        return recompute(t)
    method, place, y, st = t
    stored = sorted((data / method / place).glob(f"{y}.*json")) + [data / method / place / f"{y}.json"]
    key = {"files": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in stored if f.exists()},
           "tools": _TOOLS_SHA, "engine": IDENT, "set": st, "kanya_epoch": KANYA_EPOCH_JDN}
    f = CACHE / f"{method}_{place}_{y}.json"
    try:
        held = json.loads(f.read_text())
        if held["key"] == key:
            return t, [tuple(x) for x in held["results"]]
    except (OSError, ValueError, KeyError):
        pass
    t, res = recompute(t)
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"key": key, "results": res}, ensure_ascii=False))
    return t, res


with ThreadPoolExecutor(4) as ex:
    report["recomputed"] = [] if NO_RECOMPUTE else [{"method": t[0], "place": t[1], "year": t[2], "results": r}
                                                     for t, r in ex.map(recompute_cached, sample)]
for r in report["recomputed"]:
    for rule, verdict, tail in r["results"]:
        if verdict != "same":
            report["problems"].append(f"recompute {r['method']}/{r['place']}/{r['year']} {rule}: {verdict} {tail}")
# what tools/pack.py binds the pack to: this manifest, every data file it packs (year files, index, names) by
# SHA-256, and whether the engine recompute ran
report["manifest_sha256"] = hashlib.sha256((data / "manifest.json").read_bytes()).hexdigest()
report["data_files"] = file_hashes(data)
report["data_sha256"] = hashlib.sha256(json.dumps(report["data_files"], sort_keys=True).encode()).hexdigest()
report["recompute_run"] = not NO_RECOMPUTE
out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
print(f"{len(files)} files; {len(report['problems'])} problems; {len(required)} cases ({report['ledger_summary']['mode']}), "
      f"{report['ledger_summary']['engine_made']} engine-made by {TAG}; recomputed {0 if NO_RECOMPUTE else len(sample)} files")
for p in report["problems"][:20]:
    print(" ", p)
if report["problems"]:
    sys.exit(1)
