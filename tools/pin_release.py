"""Pin a release of jyotirganita from PyPI for the build: tools/site.json's "release" block and
tools/requirements-run.txt.

Usage: python tools/pin_release.py <version>

Reads PyPI's listing of the release (https://pypi.org/pypi/jyotirganita/<version>/json), downloads
its wheel and the wheels of its dependencies for this platform and Python with pip, requires the
jyotirganita wheel's SHA-256 to be the one PyPI lists, and writes:
- site.json "release": the version, the wheel's name and SHA-256, record_sha256 (the SHA-256 of
  the wheel's RECORD entries for its package files, the form tools/engine_check.py checks), and the
  release's Zenodo DOI and publication date, found among the versions of site.json's "engine_concept_doi" by its version;
- requirements-run.txt: every wheel pinned by version and SHA-256, for
  `pip install --no-compile --require-hashes -r tools/requirements-run.txt`.
These are the build's only network steps besides the kernel fetch; nothing else is changed.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

here = Path(__file__).resolve().parent
version = sys.argv[1]
try:
    listing = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/jyotirganita/{version}/json"))
except urllib.error.HTTPError as e:
    raise SystemExit(f"jyotirganita {version}: PyPI answers {e.code}; is it released?") from None
wheels = [u for u in listing["urls"] if u["packagetype"] == "bdist_wheel"]
if len(wheels) != 1:
    raise SystemExit(f"jyotirganita {version}: {len(wheels)} wheels on PyPI, expected one")
wheel = wheels[0]
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--only-binary=:all:", "--dest", tmp,
                    f"jyotirganita=={version}"], check=True)
    files = sorted(Path(tmp).iterdir())
    got = next(f for f in files if f.name == wheel["filename"])
    sha = hashlib.sha256(got.read_bytes()).hexdigest()
    if sha != wheel["digests"]["sha256"]:
        raise SystemExit(f"{got.name}: SHA-256 {sha}, PyPI lists {wheel['digests']['sha256']}")
    z = zipfile.ZipFile(got)
    record = next(n for n in z.namelist() if n.endswith(".dist-info/RECORD"))
    rows = [r for r in csv.reader(io.StringIO(z.read(record).decode())) if r]
    entries = sorted((r[0], r[1]) for r in rows if r[0].startswith("jyotirganita/") and r[1])
    record_sha = hashlib.sha256("".join(f"{p},{h}\n" for p, h in entries).encode()).hexdigest()
    lines = []
    for f in files:
        if f.suffix != ".whl":
            raise SystemExit(f"{f.name}: not a wheel")
        name, ver = f.name.split("-")[:2]
        lines.append(f"{re.sub(r'[-_.]+', '-', name).lower()}=={ver} --hash=sha256:{hashlib.sha256(f.read_bytes()).hexdigest()}")
site_path = here / "site.json"
site = json.loads(site_path.read_text())
concept = site["engine_concept_doi"]
recid = concept.rsplit(".", 1)[1]
found, page = [], 1
while True:  # Zenodo serves at most 25 records a page to an anonymous request
    hits = json.load(urllib.request.urlopen(
        f"https://zenodo.org/api/records?q=conceptrecid:{recid}&all_versions=true&size=25&page={page}"))["hits"]["hits"]
    found += hits
    if len(hits) < 25:
        break
    page += 1
dois = sorted({(h["doi"], h["metadata"]["publication_date"]) for h in found
               if h["metadata"].get("version") == version and h.get("conceptdoi") == concept})
if len(dois) != 1:
    raise SystemExit(f"jyotirganita {version}: {len(dois)} Zenodo records under {concept}, expected one")
site["release"] = {"version": version, "wheel": wheel["filename"], "wheel_sha256": sha, "record_sha256": record_sha,
                   "record_entries": len(entries), "doi": dois[0][0], "published": dois[0][1], "pinned": datetime.now(UTC).date().isoformat()}
site_path.write_text(json.dumps(site, ensure_ascii=False, indent=2) + "\n")
(here / "requirements-run.txt").write_text(
    f"# The environment of the data build (Python {sys.version_info.major}.{sys.version_info.minor}, this platform): "
    f"jyotirganita {version} from PyPI and its\n# dependencies, each pinned by its wheel's SHA-256 "
    f"(tools/pin_release.py, {datetime.now(UTC).date().isoformat()}).\n"
    "# pip install --no-compile --require-hashes -r tools/requirements-run.txt\n" + "\n".join(lines) + "\n")
print(f"pinned jyotirganita {version}: wheel {sha[:12]}…, {len(entries)} package files, {len(lines)} wheels")
