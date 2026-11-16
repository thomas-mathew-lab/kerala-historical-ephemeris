"""Write the whole-period search index: one file per method, place and month rule, from the year files.

Usage: python tools/build_index.py <data dir> [--after <dir>] [--verify]

--verify writes nothing: it builds every index afresh in a scratch folder and requires each to equal,
byte for byte, the file held under <data>/index, and no other file to be there (tools/check_build.py
runs it).

Writes <data>/index/<method>/<place>/<rule>.bin for the rules held (aparahna_parts from the base
files, the others from the <year>.<rule>.json files). The index holds, for every day from the first
year held to the last, exactly the values the page's search tests, copied from the year files and
changed only in encoding:

- base file: weekday (the engine's index, 1-7), the nakṣatra and tithi at sunrise and those ending
  later in the day (the ids of the day's list, in order, 0 for none), the ids of the kṣaya flags of
  nakṣatra and tithi (in flag order, 0 for none), and each planet's rāśi (0-11, the arc-minutes of the
  year file divided by 1800, floored, as the page does);
- every file: the Kali, Śaka and Kollam years as runs (first day index, value), and the solar month
  (index in Kollam order from Siṃha, -1 for none) and day of month (-1 for none) of each day;
- the header: JDN of the first day, the number of days, and the Kali day's offset from the JDN
  (constant within a method; the tool stops if it is not);
- base file, where the method has <year>.mean_jupiter.json files (tools/mean_jupiter.py): mean
  Jupiter's rāśi at sunrise (0-11, the arc-minutes divided by 1800, floored), column "pjm"; every year
  must then have one, with the base file's days, by the same engine release.

With --after, <dir>/<method>/<place>/<last year + 1>.json (a base year file built by build_data.py
by the same engine (its commit or PyPI release), outside the site's range) gives the nakṣatra and tithi at sunrise on the
day after the last day held. The base header records them as "after_last", so that a search "any
time in the day" can see the element current at the next sunrise on the last day too. Without it, the
last day's next sunrise is unknown and the header says so.

A year value the year files give as a string ("not_in_preset", "not_in_range") or a Kollam cell with
no year is stored as the sentinel -32768, which no search value can equal.

File layout (little-endian): 4-byte header length, the header as UTF-8 JSON, padding to a multiple of
8, then the columns the header names, in order, each starting at a multiple of 8; the whole gzipped
(level 9, no name or time stamp, so a rebuild is byte-identical). The name stays .bin, so that a host
that refuses .gz files serves it; the page recognises the gzip header and decompresses.

After writing, every file is read back and every day compared with the year files; the tool exits 1 on
any difference. Run it after the last change to the year files and before tools/manifest.py, which
records each index file with its SHA-256.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import struct
import sys
import tempfile
from array import array
from pathlib import Path

KOLLAM_ORDER = ["simha", "kanya", "tula", "vrishchika", "dhanu", "makara", "kumbha", "mina", "mesha",
                "vrishabha", "mithuna", "karkata"]
RULES = ["aparahna_parts", "following_day", "sunset"]
NONE = -32768
N_LIST = 3  # nakṣatras or tithis listed in one day, at most
N_KSHAYA = 2  # kṣaya flags of one element in one day, at most
TYPES = {"u8": "B", "i8": "b", "i16": "h", "i32": "i"}


def year_value(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else NONE


def runs_of(values: list[int]) -> list[int]:
    out: list[int] = []
    for i, v in enumerate(values):
        if not out or out[-1] != v:
            out += [i, v]
    return out


def solar(kol) -> tuple[int, int, int]:
    if isinstance(kol, list):
        y = NONE if kol[0] is None else kol[0]
        return y, KOLLAM_ORDER.index(kol[1]), kol[2]
    return NONE, -1, -1


def years_of(folder: Path) -> list[int]:
    return sorted(int(f.stem) for f in folder.glob("*.json") if f.stem.isdigit())


def read_rule(folder: Path, years: list[int], rule: str):
    """Yield (year file doc, row) for every day, base or alternative file."""
    for y in years:
        p = folder / (f"{y}.json" if rule == RULES[0] else f"{y}.{rule}.json")
        if not p.exists():
            raise SystemExit(f"{p}: missing; the index needs every year under every rule held")
        d = json.loads(p.read_text())
        for r in d["days"]:
            yield d, r


MEAN = "mean_jupiter"
_mean: dict[tuple[Path, int], dict] = {}


def has_mean(folder: Path, years: list[int]) -> bool:
    """Whether the folder holds mean Jupiter files: for every year or for none (else a hard error)."""
    held = [y for y in years if (folder / f"{y}.{MEAN}.json").exists()]
    if held and held != years:
        raise SystemExit(f"{folder}: {MEAN} files for {len(held)} of {len(years)} years")
    return bool(held)


def mean_of(folder: Path, d: dict, jdn: int) -> int:
    """Mean Jupiter (arc-minutes) of day `jdn` of base year file `d`, from its mean Jupiter file, which
    must hold the base file's days, by the same engine release."""
    key = (folder, d["year"])
    if key not in _mean:
        _mean.clear()
        m = json.loads((folder / f"{d['year']}.{MEAN}.json").read_text())
        j0 = d["days"][0][d["cols"].index("jdn")]
        if (m["element"] != MEAN or m["method"] != d["method"] or m["observer"] != d["observer"]
                or m["year"] != d["year"] or m["first_jdn"] != j0 or len(m["days"]) != len(d["days"])
                or (m["engine"]["version"], m["engine"]["source"]) != (d["engine"]["version"], d["engine"]["source"])):
            raise SystemExit(f"{folder}/{d['year']}.{MEAN}.json: does not match its base year file")
        _mean[key] = m
    m = _mean[key]
    return m["days"][jdn - m["first_jdn"]]


def columns(folder: Path, years: list[int], rule: str):
    jdns: list[int] = []
    kali, saka, koly = [], [], []
    cols: dict[str, tuple[str, array]] = {"kolm": ("i8", array("b")), "kold": ("i8", array("b"))}
    base = rule == RULES[0]
    kd0 = None
    if base:
        cols["wd"] = ("u8", array("B"))
        for k in ("nak", "tit"):
            for j in range(N_LIST):
                cols[f"{k}{j}"] = ("u8", array("B"))
            for j in range(N_KSHAYA):
                cols[f"{k}k{j}"] = ("u8", array("B"))
        for j in range(9):
            cols[f"pl{j}"] = ("u8", array("B"))
    mean = base and has_mean(folder, years)
    if mean:
        cols["pjm"] = ("u8", array("B"))
    for d, r in read_rule(folder, years, rule):
        c = d["cols"]
        ix = {k: c.index(k) for k in c}
        jdn = r[ix["jdn"]]
        if jdns and jdn != jdns[-1] + 1:
            raise SystemExit(f"{folder} {rule}: day {jdn} does not follow {jdns[-1]}")
        jdns.append(jdn)
        kali.append(year_value(r[ix["kali_year"]]))
        saka.append(year_value(r[ix["saka_year"]]))
        y, m, dd = solar(r[ix["kollam"]])
        koly.append(y)
        cols["kolm"][1].append(m)
        cols["kold"][1].append(dd)
        if not base:
            continue
        off = r[ix["kali_day"]] - jdn
        if kd0 is None:
            kd0 = off
        elif off != kd0:
            raise SystemExit(f"{folder}: Kali day offset {off} on {jdn}, {kd0} before")
        cols["wd"][1].append(r[ix["weekday"]])
        flags = r[ix["flags"]] or []
        for k, el in (("nak", "nakshatra"), ("tit", "tithi")):
            ids = [e[0] for e in r[ix[el]]]
            ks = [int(x.split(".")[1]) for x in flags if x.startswith(f"kshaya:{el}.")]
            if len(ids) > N_LIST or len(ks) > N_KSHAYA:
                raise SystemExit(f"{folder} {jdn}: {len(ids)} {el} entries, {len(ks)} kṣaya flags; raise the limits")
            ids += [0] * (N_LIST - len(ids))
            ks += [0] * (N_KSHAYA - len(ks))
            for j in range(N_LIST):
                cols[f"{k}{j}"][1].append(ids[j])
            for j in range(N_KSHAYA):
                cols[f"{k}k{j}"][1].append(ks[j])
        for j in range(9):
            cols[f"pl{j}"][1].append(r[ix["planets"]][j] // 1800)
        if mean:
            cols["pjm"][1].append(mean_of(folder, d, jdn) // 1800)
    for name, vals in (("kali", kali), ("saka", saka), ("koly", koly)):
        cols[name + "_runs"] = ("i32", array("i", runs_of(vals)))
    return jdns, kd0, cols


def write(path: Path, head: dict, cols: dict[str, tuple[str, array]]) -> None:
    head = dict(head, cols=[[k, t, len(a)] for k, (t, a) in cols.items()])
    hb = json.dumps(head, separators=(",", ":")).encode()
    out = bytearray(struct.pack("<I", len(hb)) + hb)
    for _, (t, a) in cols.items():
        out += b"\0" * (-len(out) % 8)
        if sys.byteorder != "little":
            a = array(a.typecode, a)
            a.byteswap()
        out += a.tobytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", compresslevel=9, mtime=0, filename="") as gz:
        gz.write(bytes(out))


def read(path: Path) -> tuple[dict, dict[str, list[int]]]:
    b = gzip.decompress(path.read_bytes())
    (n,) = struct.unpack_from("<I", b, 0)
    head = json.loads(b[4:4 + n])
    pos, cols = 4 + n, {}
    for name, t, length in head["cols"]:
        pos += -pos % 8
        a = array(TYPES[t])
        a.frombytes(b[pos:pos + length * a.itemsize])
        if sys.byteorder != "little":
            a.byteswap()
        cols[name] = a.tolist()
        pos += length * a.itemsize
    return head, cols


def expand(runs: list[int], n: int) -> list[int]:
    out = []
    for k in range(0, len(runs), 2):
        end = runs[k + 2] if k + 2 < len(runs) else n
        out += [runs[k + 1]] * (end - runs[k])
    return out


def verify(path: Path, folder: Path, years: list[int], rule: str) -> int:
    head, cols = read(path)
    n = head["days"]
    yr = {k: expand(cols[k + "_runs"], n) for k in ("kali", "saka", "koly")}
    mean = rule == RULES[0] and has_mean(folder, years)
    bad = 0
    for i, (d, r) in enumerate(read_rule(folder, years, rule)):
        c = d["cols"]
        ix = {k: c.index(k) for k in c}
        want = [r[ix["jdn"]], year_value(r[ix["kali_year"]]), year_value(r[ix["saka_year"]]), *solar(r[ix["kollam"]])]
        got = [head["jd0"] + i, yr["kali"][i], yr["saka"][i], yr["koly"][i], cols["kolm"][i], cols["kold"][i]]
        if rule == RULES[0]:
            flags = r[ix["flags"]] or []
            for k, el in (("nak", "nakshatra"), ("tit", "tithi")):
                want += [e[0] for e in r[ix[el]]]
                want += [int(x.split(".")[1]) for x in flags if x.startswith(f"kshaya:{el}.")]
                got += [v for v in (cols[f"{k}{j}"][i] for j in range(N_LIST)) if v]
                got += [v for v in (cols[f"{k}k{j}"][i] for j in range(N_KSHAYA)) if v]
            want += [r[ix["weekday"]], r[ix["kali_day"]]] + [p // 1800 for p in r[ix["planets"]]]
            got += [cols["wd"][i], head["jd0"] + i + head["kali_day_offset"]] + [cols[f"pl{j}"][i] for j in range(9)]
            if mean:
                want.append(mean_of(folder, d, r[ix["jdn"]]) // 1800)
                got.append(cols["pjm"][i] if "pjm" in cols else None)
            elif "pjm" in cols:
                got.append(cols["pjm"][i])
        if want != got:
            bad += 1
            if bad <= 5:
                print(f"  {path}: day {want[0]}: year files {want}, index {got}")
    if i + 1 != n:
        raise SystemExit(f"{path}: {n} days in the index, {i + 1} in the year files")
    return bad


def main() -> None:
    data = Path(sys.argv[1])
    after_dir = Path(sys.argv[sys.argv.index("--after") + 1]) if "--after" in sys.argv else None
    verify_only = "--verify" in sys.argv
    tmp = tempfile.TemporaryDirectory() if verify_only else None
    scratch = Path(tmp.name) if tmp else None
    made: set[Path] = set()
    bad = 0
    for mdir in sorted(p for p in data.iterdir() if p.is_dir() and p.name not in ("names", "csv", "index")):
        for folder in sorted(p for p in mdir.iterdir() if p.is_dir()):
            years = years_of(folder)
            for rule in RULES:
                if rule != RULES[0] and not (folder / f"{years[0]}.{rule}.json").exists():
                    continue
                jdns, kd0, cols = columns(folder, years, rule)
                head = {"schema": 1, "method": mdir.name, "place": folder.name, "rule": rule,
                        "years": [years[0], years[-1]], "jd0": jdns[0], "days": len(jdns),
                        "kollam_order": KOLLAM_ORDER, "none": NONE}
                if kd0 is not None:
                    head["kali_day_offset"] = kd0
                if rule == RULES[0]:
                    head["after_last"] = None
                    nxt = after_dir / mdir.name / folder.name / f"{years[-1] + 1}.json" if after_dir else None
                    if nxt and nxt.exists():
                        d = json.loads(nxt.read_text())
                        last = json.loads((folder / f"{years[-1]}.json").read_text())
                        if d["engine"] != last["engine"] or d["config_hash"] != last["config_hash"]:
                            raise SystemExit(f"{nxt}: engine or configuration differs from {folder}/{years[-1]}.json")
                        if "derived" in d or "pre_era_solar" in d or d.get("set", {}) != last.get("set", {}):
                            raise SystemExit(f"{nxt}: not engine-made, or settings differ from {folder}/{years[-1]}.json")
                        c, r = d["cols"], d["days"][0]
                        if r[c.index("jdn")] != jdns[-1] + 1:
                            raise SystemExit(f"{nxt}: first day {r[c.index('jdn')]} does not follow {jdns[-1]}")
                        head["after_last"] = {"jdn": jdns[-1] + 1, "nak": r[c.index("nakshatra")][0][0],
                                              "tit": r[c.index("tithi")][0][0], "file": f"{mdir.name}/{folder.name}/{nxt.name}",
                                              "sha256": hashlib.sha256(nxt.read_bytes()).hexdigest()}
                    elif after_dir:
                        raise SystemExit(f"{nxt}: missing")
                path = data / "index" / mdir.name / folder.name / f"{rule}.bin"
                made.add(path)
                if verify_only:
                    fresh = scratch / mdir.name / folder.name / f"{rule}.bin"
                    write(fresh, head, cols)
                    same = path.exists() and path.read_bytes() == fresh.read_bytes()
                    bad += not same
                    print(f"{path}: {'same as a fresh build' if same else 'MISSING OR DIFFERENT from a fresh build'}")
                    continue
                write(path, head, cols)
                b = verify(path, folder, years, rule)
                bad += b
                print(f"{path}: {len(jdns)} days, {path.stat().st_size} bytes, {b} differences")
    if verify_only:
        extra = sorted(str(q) for q in (data / "index").rglob("*") if q.is_file() and q not in made)
        for q in extra:
            print(f"{q}: an index file no method, place and rule makes")
        bad += len(extra)
        tmp.cleanup()
    if bad:
        sys.exit(1)


if __name__ == "__main__":
    main()
