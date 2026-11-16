"""Merge the names, write <data dir>/manifest.json and one CSV per year per place.

Usage: python tools/manifest.py <data dir> [--no-csv] [--csv-dir DIR] [--gz]

The manifest also carries what the page states besides the days, each read from the engine or
counted from its files, never typed into the page: the engine (version, source, and the release's
DOI from tools/site.json), the engine facts of tools/engine_facts.py (data/facts.json: the places'
longitudes, the civil clocks, the Kollam epoch), and per method the days and the seam days of its
default-rule files (a seam day: a tithi or nakṣatra seam, config.SEAM_FLAGS), and whether it has mean
Jupiter files (tools/mean_jupiter.py: for every place and year of the method, or for none).

Reads one year at a time (the full build is about 1.6 GB of JSON). --gz marks the
manifest for gzipped year files (pack them with tools/pack.py); --csv-dir writes the
CSVs elsewhere (they are not part of the site, nor of the archive regenerate.py makes). Every method and place must have a search
index for every month rule its year files hold (tools/build_index.py).

CSV: data/csv/<place>/<year>.csv, one line per day per method, carrying what the
page shows (no yoga or karaṇa, by the owner's choice of 30 Oct 2026), with both
the clock time and the nāḻikā of every time, and both calendar dates.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

from config import ALT_RULES, LABELS, METHODS, PLACES, PRESET, RELEASE, SEAM_FLAGS

ORDER = list(METHODS)  # the methods in the order of tools/site.json
MEAN = "mean_jupiter"  # tools/mean_jupiter.py
PLANETS = ["sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"]

data = Path(sys.argv[1])
NO_CSV = "--no-csv" in sys.argv
GZ = "--gz" in sys.argv
CSV_DIR = Path(sys.argv[sys.argv.index("--csv-dir") + 1]) if "--csv-dir" in sys.argv else data / "csv"

names: dict = {}
# one names file per preset and place (tools/build_data.py writes it with each whole year); the page reads every
# name from the merged file, the weekday and rāśi tables among them
_want = {f"{PRESET[m]}-{pl}.json" for m in METHODS for pl in PLACES}
_have = {f.name for f in (data / "names").glob("*.json")}
if _want - _have:
    raise SystemExit(f"names: no {sorted(_want - _have)} in {data / 'names'}")
for f in sorted((data / "names").glob("*.json")):
    names.update(json.loads(f.read_text()))
for _k in ("_weekday", "_rasi"):
    if not names.get(_k):
        raise SystemExit(f"names: no {_k} table in {data / 'names'}")
(data / "names.json").write_text(json.dumps(names, ensure_ascii=False, indent=0))

methods = []


def load(mid: str, place: str, year: int) -> dict | None:
    q = data / mid / place / f"{year}.json"
    return json.loads(q.read_text()) if q.exists() else None


def load_alt(mid: str, place: str, year: int, rule: str) -> dict | None:
    q = data / mid / place / f"{year}.{rule}.json"
    return json.loads(q.read_text()) if q.exists() else None


for mid in ORDER:
    mdir = data / mid
    if not mdir.is_dir():
        continue
    places, head, rules = {}, None, set()
    settings: list[dict] = []
    days = seams = 0
    mean_held = set()
    for pdir in sorted(p for p in mdir.iterdir() if p.is_dir()):
        years = sorted(int(f.stem) for f in pdir.glob("*.json") if f.stem.isdigit())
        places[pdir.name] = years
        mj = sorted(int(f.name.split(".")[0]) for f in pdir.glob(f"*.{MEAN}.json"))
        if mj and mj != years:
            raise SystemExit(f"{pdir}: {MEAN} files for {len(mj)} of its {len(years)} years")
        mean_held.add(bool(mj))
        for y in mj:
            e = json.loads((pdir / f"{y}.{MEAN}.json").read_text())["engine"]
            b = json.loads((pdir / f"{y}.json").read_text())["engine"]
            if (e["version"], e["source"]) != (b["version"], b["source"]):
                raise SystemExit(f"{pdir / f'{y}.{MEAN}.json'}: engine {e['version']}, the year file's {b['version']}")
        rules |= {r for r in ALT_RULES if any(True for _ in pdir.glob(f"*.{r}.json"))}
        first_place = not settings
        for y in years:
            f = json.loads((pdir / f"{y}.json").read_text())
            head = head or f
            if f["engine"] != head["engine"]:
                raise SystemExit(f"{pdir / f'{y}.json'}: engine {f['engine']}, not {head['engine']}")
            fl = f["cols"].index("flags")
            days += len(f["days"])
            # a day's flags are its own and the file's flags_every_day (tools/build_data.py moves a flag every day
            # carries there)
            every = set(f["flags_every_day"])
            seams += sum(1 for d in f["days"] if set(SEAM_FLAGS) & (every | set(d[fl] or [])))
            if first_place:
                # runs of years under one configuration (the modern method switches its ΔT in 2015)
                st = f.get("set", {})
                if settings and settings[-1]["set"] == st and settings[-1]["years"][1] == y - 1:
                    settings[-1]["years"][1] = y
                else:
                    settings.append({"years": [y, y], "set": st})
    if len(mean_held) > 1:
        raise SystemExit(f"{mid}: {MEAN} files at some places and not at others")
    methods.append({"id": mid, "label": LABELS.get(mid, mid), "status": head["status"],
                    "preset": head["preset"], "engine": head["engine"], "places": places,
                    "settings": settings, "days": days, "seam_days": seams, MEAN: mean_held == {True},
                    "month_rules": ["aparahna_parts"] + [r for r in ALT_RULES if r in rules]})
# the whole-period search index (tools/build_index.py), one file per method, place and month rule
index = {}
for f in sorted((data / "index").glob("*/*/*.bin")):
    m, pl, rule = f.parts[-3], f.parts[-2], f.stem
    index.setdefault(m, {}).setdefault(pl, {})[rule] = {"file": str(f.relative_to(data)), "bytes": f.stat().st_size,
                                                       "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
for m in methods:
    for pl in m["places"]:
        have = set(index.get(m["id"], {}).get(pl, {}))
        if have != set(m["month_rules"]):
            raise SystemExit(f"index for {m['id']}/{pl}: rules {sorted(have)}, the year files have {m['month_rules']}")
facts = json.loads((data / "facts.json").read_text())  # tools/engine_facts.py
engine = {**facts["engine"], "doi": RELEASE["doi"], "published": RELEASE["published"]}
if not facts.get("delta_t"):
    # the Methods and Period covered sections describe the modern method's change of ΔT model and fill its numbers
    raise SystemExit("facts.json: no change of ΔT model in the settings; the page's text describes one, so revise it first")
if facts["engine"]["version"] != RELEASE["version"]:
    raise SystemExit(f"facts.json: engine {facts['engine']['version']}, tools/site.json pins {RELEASE['version']}")
for m in methods:
    if {k: m["engine"].get(k) for k in ("version", "source")} != facts["engine"]:
        raise SystemExit(f"{m['id']}: year files of engine {m['engine']}, facts.json of {facts['engine']}")
    # the build ships validated methods only (README, Regenerating the data)
    if m["status"] != "validated":
        raise SystemExit(f"{m['id']}: graded {m['status']!r}, not validated: the build ships validated methods only")
(data / "manifest.json").write_text(json.dumps({"schema": 3, "gz": GZ, "engine": engine,
                                               "facts": {k: facts[k] for k in ("places", "civil", "kollam_era_jdn", "kollam_kanya_epoch_jdn", "delta_t", "excluded_methods")},
                                               "methods": methods, "index": index},
                                               ensure_ascii=False, indent=1))


def latin(i: str) -> str:
    return names[i]["latin"][0] if i in names else i


def hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def nv(v: int) -> str:
    return f"{v // 60}-{v % 60:02d}"


def ymd(t: list[int]) -> str:
    return f"{t[0]:04d}-{t[1]:02d}-{t[2]:02d}"


def ends(lst: list) -> tuple[str, str, str]:
    return (";".join(latin(e[1]) for e in lst), ";".join(hm(e[2]) for e in lst), ";".join(nv(e[3]) for e in lst))


def kdate(k) -> str:
    return f"{k[0]} {names[k[1]]['latin'][-1]} {k[2]}" if isinstance(k, list) else (k or "")


HEAD = ["place", "method", "method_status", "jdn", "julian_date", "gregorian_date", "civil_calendar",
        "weekday", "kali_year_elapsed", "saka_year_elapsed", "kollam_year", "kali_day", "kollam_month",
        "kollam_day", "kollam_date_rule_following_day", "kollam_date_rule_sunset",
        "sankranti_rasi_entered", "sankranti_lmt", "sankranti_nalika_after_sunrise",
        "nakshatra", "nakshatra_end_lmt", "nakshatra_end_nalika_after_sunrise",
        "tithi", "tithi_end_lmt", "tithi_end_nalika_after_sunrise", "sunrise_lmt",
        "sunrise_nalika_after_midnight", "sunset_lmt", "sunset_nalika_after_sunrise"]
HEAD += [f"{p}_{k}" for p in PLANETS for k in ("rasi", "degree", "minute")]
HEAD += [f"jupiter_mean_{k}" for k in ("rasi", "degree", "minute")]
HEAD += ["flags", "engine_version", "engine_source", "config_hash"]

keys = sorted({(p, y) for m in methods for p, ys in m["places"].items() for y in ys})
for place, year in [] if NO_CSV else keys:
    out = CSV_DIR / place / f"{year}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for m in methods:
        f = load(m["id"], place, year)
        if not f:
            continue
        c = {k: i for i, k in enumerate(f["cols"])}
        alt = {}
        for r in ALT_RULES:
            a = load_alt(m["id"], place, year, r)
            if a:
                ak = a["cols"].index("kollam")
                alt[r] = {x[0]: x[ak] for x in a["days"]}
        mf = data / m["id"] / place / f"{year}.{MEAN}.json"
        mj = json.loads(mf.read_text()) if m[MEAN] else None
        for d in f["days"]:
            jd = d[c["jdn"]]
            civil = "julian" if jd < 2361222 else "gregorian"  # 2361222 = 14 Sept 1752 Gregorian
            kol = d[c["kollam"]]
            t, n = ends(d[c["tithi"]]), ends(d[c["nakshatra"]])
            sk = d[c["sankranti"]]
            row = [place, m["label"], f["status"], jd, ymd(d[c["julian"]]), ymd(d[c["gregorian"]]), civil,
                   names[names["_weekday"][d[c["weekday"]] - 1]]["latin"][-1], d[c["kali_year"]], d[c["saka_year"]],
                   kol[0] if isinstance(kol, list) else kol, d[c["kali_day"]],
                   names[kol[1]]["latin"][-1] if isinstance(kol, list) else "", kol[2] if isinstance(kol, list) else "",
                   *(kdate(alt[r].get(jd)) if r in alt else "" for r in ALT_RULES),
                   latin(names["_rasi"][sk[0] - 1]) if sk else "", hm(sk[1]) if sk else "", nv(sk[2]) if sk else "", *n, *t,
                   hm(d[c["sunrise"]][0]), nv(d[c["sunrise"]][1]), hm(d[c["sunset"]][0]), nv(d[c["sunset"]][1])]
            for am in d[c["planets"]]:
                row += [latin(names["_rasi"][am // 1800]), (am % 1800) // 60, am % 60]
            if mj:
                am = mj["days"][jd - mj["first_jdn"]]
                row += [latin(names["_rasi"][am // 1800]), (am % 1800) // 60, am % 60]
            else:
                row += ["", "", ""]
            row += [" ".join(f["flags_every_day"] + d[c["flags"]]), f["engine"]["version"],
                    f["engine"].get("source") or f["engine"]["commit"][:12], f["config_hash"][:16]]
            rows.append((jd, ORDER.index(m["id"]), row))
    rows.sort(key=lambda r: (r[0], r[1]))
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(HEAD)
        w.writerows(r[2] for r in rows)
    if year % 100 == 0:
        print(out, len(rows), out.stat().st_size)
