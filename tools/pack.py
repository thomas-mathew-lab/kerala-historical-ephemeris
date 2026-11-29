"""Pack the site for hosting: index.html and its fonts (site/fonts), the manifest and names as they are,
every year file gzipped, the search index (already gzipped) copied.

Usage: python tools/pack.py <data dir> <site dir> <out dir> --check <check_build report.json> [--release]

Writes into a new or empty <out>: index.html and data/... with each <method>/<place>/<year>[.<rule>].json
as <...>.json.gz (gzip level 9, no file name or time stamp in the header, so a repack is byte-identical).
Run tools/manifest.py <data dir> --gz first, so that the page asks for the .gz files; the manifest must say so.
Every gzip is read back and compared with its source, and SHA256SUMS lists every file shipped.
Before anything is written, the year files held must be exactly those the manifest lists (every method,
place and year, the base file, one per alternative month rule and, for a method the manifest marks
mean_jupiter, the mean Jupiter file), and the index files exactly those
it lists, one per method, place and month rule; the pack stops on a missing or an extra file.
The check report must be tools/check_build.py's on this data: no problems, the engine recompute run,
and the SHA-256 of the manifest it checked equal to this manifest's (run manifest.py, then check_build,
then pack, with nothing changed in between), and every file packed must have the SHA-256 the report
records for it (tools/digest.py), each file hashed from the bytes that are packed; the report is
copied beside the site as check_build.json. With
--release the page must hold none of the preview placeholders (PLACEHOLDERS below), and the manifest must cover
every method, place, year and month rule of tools/site.json, with mean Jupiter for exactly the methods it marks.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

from config import ALT_RULES, FIRST, LAST, MEAN_JUPITER, METHODS, PLACES
from digest import shipped

data, site, out = (Path(a) for a in sys.argv[1:4])
if "--check" not in sys.argv:
    raise SystemExit("give --check <check_build report.json>: the pack ships only a checked build")
check = json.loads(Path(sys.argv[sys.argv.index("--check") + 1]).read_text())
if check.get("problems") or not check.get("recompute_run"):
    raise SystemExit("the check report has problems or ran without the engine recompute")
if check.get("manifest_sha256") != hashlib.sha256((data / "manifest.json").read_bytes()).hexdigest():
    raise SystemExit("the check report is of another manifest: run check_build.py after manifest.py")
# every file shipped must be the file the check saw: the inventory now, and each file's bytes as it is packed
checked = check.get("data_files") or {}
now = {str(f.relative_to(data)) for f in shipped(data)}
if now != set(checked):
    raise SystemExit(f"the data files differ from those checked: {sorted(now ^ set(checked))[:5]}")


def as_checked(rel: str, b: bytes) -> bytes:
    if hashlib.sha256(b).hexdigest() != checked[rel]:
        raise SystemExit(f"{rel}: changed since check_build.py checked it")
    return b

# text the preview carries and a release must not
PLACEHOLDERS = ["to be given", "To be decided", "at release", "(preview)", "Preview of the full build",
                "Unpublished; no DOI", "(n.d.-", "Unpublished raw data",
                "unpublished and without a DOI"]
page = (site / "index.html").read_text()
left = [p for p in PLACEHOLDERS if p in page]
if left and "--release" in sys.argv:
    raise SystemExit(f"index.html still holds placeholders: {left}")
# a release names the data's DOI (a Zenodo DOI) in the page
if "--release" in sys.argv and not re.search(r'const DATA_DOI = "10\.5281/zenodo\.\d+";', page):
    raise SystemExit("index.html names no DOI for the data (DATA_DOI)")
if out.exists() and any(out.iterdir()):
    raise SystemExit(f"{out} is not empty: pack into a new directory")
manifest = json.loads((data / "manifest.json").read_text())
if not manifest.get("gz"):
    raise SystemExit("the manifest does not say gz: run tools/manifest.py --gz first")
# a release covers what tools/site.json sets, in full: every method, place, year and month rule, and mean
# Jupiter for exactly the methods it marks (the 1.0.0 archive shipped a build made before the mean Jupiter
# files under a page that offers them; found 24 Nov 2026). A preview may be a trial of a few years.
if "--release" in sys.argv:
    full = list(range(FIRST, LAST + 1))
    if [m["id"] for m in manifest["methods"]] != list(METHODS):
        raise SystemExit(f"manifest methods {[m['id'] for m in manifest['methods']]}, tools/site.json {list(METHODS)}")
    for m in manifest["methods"]:
        if sorted(m["places"]) != sorted(PLACES) or any(m["places"][pl] != full for pl in PLACES):
            raise SystemExit(f"manifest: {m['id']} does not hold every place {sorted(PLACES)} for every year {FIRST}-{LAST}")
        if sorted(m["month_rules"]) != sorted(["aparahna_parts", *ALT_RULES]):
            raise SystemExit(f"manifest: {m['id']} month rules {m['month_rules']}, tools/site.json {ALT_RULES} besides aparahna_parts")
    held = sorted(m["id"] for m in manifest["methods"] if m.get("mean_jupiter") is True)
    if held != MEAN_JUPITER:
        raise SystemExit(f"the manifest holds mean Jupiter for {held or 'no method'}, tools/site.json for {MEAN_JUPITER}: "
                         "add the mean Jupiter files (tools/mean_jupiter.py), then run build_index.py --after, "
                         "manifest.py --gz and check_build.py")
# the inventory: the files the manifest lists, no more and no fewer
want = set()
for m in manifest["methods"]:
    for pl, years in m["places"].items():
        for y in years:
            want.add(f"{m['id']}/{pl}/{y}.json")
            want |= {f"{m['id']}/{pl}/{y}.{r}.json" for r in m["month_rules"] if r != "aparahna_parts"}
            if m.get("mean_jupiter"):
                want.add(f"{m['id']}/{pl}/{y}.mean_jupiter.json")
        if set(manifest.get("index", {}).get(m["id"], {}).get(pl, {})) != set(m["month_rules"]):
            raise SystemExit(f"manifest: the index of {m['id']}/{pl} does not hold every month rule {m['month_rules']}")
have = {str(f.relative_to(data)) for f in data.glob("*/*/*.json") if f.parts[-3] not in ("names", "csv", "index")}
if want != have:
    raise SystemExit(f"year files and manifest differ: missing {sorted(want - have)[:5]}, extra {sorted(have - want)[:5]}")
out.mkdir(parents=True, exist_ok=True)
shutil.copy2(site / "index.html", out / "index.html")
# the page's fonts and their licences (site/fonts/README.txt), copied as they are
shutil.copytree(site / "fonts", out / "fonts")
(out / "data").mkdir(exist_ok=True)
for name in ("manifest.json", "names.json"):
    (out / "data" / name).write_bytes(as_checked(name, (data / name).read_bytes()))
n = size = 0
for f in sorted(data.glob("*/*/*.json")):
    if f.parts[-3] in ("names", "csv"):
        continue
    dest = out / "data" / f.relative_to(data)
    dest = dest.with_name(dest.name + ".gz")
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = as_checked(str(f.relative_to(data)), f.read_bytes())
    with dest.open("wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", compresslevel=9, mtime=0, filename="") as gz:
        gz.write(src)
    if gzip.decompress(dest.read_bytes()) != src:
        raise SystemExit(f"{dest}: does not read back as {f}")
    n += 1
    size += dest.stat().st_size
# the search index is gzipped already (tools/build_index.py); copied as it is and checked against the manifest
index = json.loads((data / "manifest.json").read_text()).get("index", {})
held = {str(f.relative_to(data)) for f in data.glob("index/*/*/*.bin")}
listed = {e["file"]: e for pl in index.values() for rules in pl.values() for e in rules.values()}
bound = [(m, pl, r, e["file"]) for m, pls in index.items() for pl, rules in pls.items() for r, e in rules.items()
         if e["file"] != f"index/{m}/{pl}/{r}.bin"]
if bound:
    raise SystemExit(f"manifest names the wrong index file for a method, place and rule: {bound[:3]}")
if held != set(listed):
    raise SystemExit(f"index files and manifest differ: {sorted(held ^ set(listed))[:5]}")
for rel, e in sorted(listed.items()):
    dest = out / "data" / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(as_checked(rel, (data / rel).read_bytes()))
    if hashlib.sha256(dest.read_bytes()).hexdigest() != e["sha256"]:
        raise SystemExit(f"{dest}: SHA-256 differs from the manifest")
    gzip.decompress(dest.read_bytes())
    size += dest.stat().st_size
sums = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out)}"
        for p in sorted(out.rglob("*")) if p.is_file()]
(out / "SHA256SUMS").write_text("\n".join(sums) + "\n")
shutil.copy2(Path(sys.argv[sys.argv.index("--check") + 1]), out.parent / "check_build.json")
print(f"{n} year files and {len(listed)} index files, {size / 1e6:.1f} MB gzipped; {len(sums)} files in SHA256SUMS"
      + (f"; a preview: the page holds placeholders {left}" if left else "; no placeholders"))
