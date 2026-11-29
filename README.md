# Kerala Historical Ephemeris

*Daily calendar elements and planetary positions from traditional Indian and modern astronomy, 500–2025 CE*

A static site: for every day from 500 to 2025 CE at Thrissur, Kozhikode and Thiruvananthapuram, the
Kollam date, era years, tithi, nakṣatra, saṅkrānti, sunrise and sunset, and the planets at sunrise,
by Parahita, Āryabhaṭīya, Sūrya-siddhānta and modern astronomy, all computed by
[jyotirganita](https://github.com/thomas-mathew-lab/jyotirganita), installed from PyPI. The site only
shows what the engine computed; no astronomy is computed in the page. The page converts dates
between the calendars and the day number, applies the display options (era years elapsed or current,
Kali day from 0 or 1, Kollam year from Siṃha or Kanyā, the official clock) and shows differences
between methods.

For the methods `tools/site.json` marks
`mean_jupiter` (Parahita, Āryabhaṭīya and Sūrya-siddhānta), the day view, the month view's planets and the search also give mean Jupiter, at the place's mean sunrise for Parahita and
the Āryabhaṭīya (the deśāntara applied, no cara or bhujāntara) and at the method's own computed sunrise
for the Sūrya-siddhānta, from the
engine's own search (`tools/mean_jupiter.py`). How much these choices of
instant change the longitude is not worked out here.

`site/index.html` is the whole site, with its fonts in `site/fonts/`. The places' longitudes, civil clocks, Kollam epochs,
ΔT change, IERS series' end, seam counts, and engine version and DOI are filled from the build's
manifest, which takes them from the engine or counts them in the year files. Other numerical
statements, including fixed dates and examples in the prose, are written into the page and
require review against each release. The page also holds a few calendar constants of its own (the Kali epoch day, the
1752 and 1582 change days, the era-year offsets), used for input limits and to narrow a search. The data (54,936 year files, 18,312 under each of the three month rules, and 13,734 mean Jupiter files; packed with the search index,
about 550 MB) are not kept in git: they are built from the pinned release with the tools below and
are given out with the site. When a GitHub release is published, `.github/workflows/pages.yml` puts the
site on GitHub Pages from the archive in the data's Zenodo record, after checking the archive and every
file against their SHA-256.

## Citing

Version 1.1.0, 2026. The data are archived on Zenodo, https://doi.org/10.5281/zenodo.24644053 (this version);
https://doi.org/10.5281/zenodo.24264111 identifies all versions and leads to the latest.

Mathew, T., & Mathew, B. (2026). *Kerala Historical Ephemeris: Daily calendar elements and planetary
positions from traditional Indian and modern astronomy, 500–2025 CE* (Version 1.1.0) [Data set]. Zenodo.
https://doi.org/10.5281/zenodo.24644053

Please also cite the library that computes the values:

Mathew, T. (2026). *jyotirganita: A Python library for traditional and modern Indian calendrical
astronomy* (Version 1.0.0) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.23861572

The data and jyotirganita citations are also in `CITATION.cff`. All four citations, including one
of all versions and one for the site's code, are on the page under About and cite. Authors: Dr Thomas Mathew, St. Stephen's College, Uzhavoor, and Fr. Byju Mathew,
B. C. M. College Kottayam (Autonomous).

## Regenerating the data

`tools/site.json` holds every choice of the build: the jyotirganita release (pinned by
`tools/pin_release.py`), the years, the places, the month rules, and each method's engine preset and
settings. One command builds everything under `build/` (git-ignored):

```sh
python3 tools/regenerate.py all                # the release pinned in tools/site.json
python3 tools/regenerate.py all 1.0.0          # pin this PyPI release first, then build
python3 tools/regenerate.py all --years 1868-1868   # a trial build of one year
```

`all` runs these steps, which can also be run one at a time (a step cut short is resumed by running it again):

| step | does |
|---|---|
| `pin <version>` | `tools/pin_release.py`: reads PyPI's listing of the release, downloads its wheel and its dependencies, requires the wheel's SHA-256 to be PyPI's, finds the release's Zenodo DOI, and writes site.json's release block and `tools/requirements-run.txt` (every wheel pinned by SHA-256) |
| `setup` | `build/venv` from `tools/requirements-run.txt` (`pip --require-hashes --no-compile`), and the DE441 kernel into `build/kernels` with the engine's own `fetch-kernel` |
| `jobs [--shares N]` | the job lists (`tools/jobs.py`) |
| `run [--share K]` | runs the jobs on every CPU; run it again to resume after a stop |
| `finish [--release]` | engine facts, search index, manifest, check, pack and archive, the last two twice and compared byte for byte; the site to host is `build/pack/site` |

The full build takes about 350 CPU-hours by the cost estimate of `tools/jobs.py` (jyotirganita 1.0.0, November 2026). To spread it over N
machines: `jobs --shares N` once, then `setup` and `run --share K` on machine K, gather every
machine's `build/data` and `build/after` into one, and run `finish`.

After pinning a new release, read the page's prose that describes the methods (the Methods, Sunrise
and Time sections and the works cited) against that release's documentation, including its fixed
numerical statements and examples. Only the named manifest-fed fields above are filled from the
build; the remaining prose is the site's own.

`tools/manifest.py` refuses a build in which a method is not graded validated by the engine. A validated
method can still rest on readings the library marks provisional; the page lists them under Computed by
jyotirganita. This checks the engine's grade; the build checks below test consistency with the
engine and sampled recomputations. Neither check demonstrates agreement with dated historical records.

Serve the packed site with any static server: `python3 -m http.server -d build/pack/site`.

## Tools

| tool | does |
|---|---|
| `tools/site.json`, `tools/config.py` | the build's choices, read by every tool |
| `tools/engine_check.py` | before any engine code runs: the installed jyotirganita is the pinned PyPI release file for file (its RECORD and every file's hash), loaded from the given folder, with no bytecode caches |
| `tools/build_data.py` | one year file per method, place and year from the engine (`--set` for engine settings, `--month-rule` for an alternative month rule); unit and rounding conversions only, stated there |
| `tools/mean_jupiter.py` | mean Jupiter beside each year file (`<year>.mean_jupiter.json`), at the place's mean sunrise for Parahita and the Āryabhaṭīya and at the method's own sunrise for the Sūrya-siddhānta, for the methods `tools/site.json` marks `mean_jupiter`: the release's day records hold true planets only, so the values are copied from its public `search` (a `planet_rasi` condition on Jupiter with `position: mean`, all twelve rāśis, which reports the mean longitude of every day), each day compared with the engine's day computation for that day (which ties each search line to its own day, catching a dropped, doubled or shifted row; the same engine value read a second way, not a second computation), the configuration asked for, and the day before's longitude plus its daily motion |
| `tools/config_hashes.py` | the engine's config hash of every run of the build (method, place, month rule, settings), which `regenerate.py run` requires of a year file before it skips its command |
| `tools/jobs.py` | the commands of a whole build (every method, place, year and month rule, and the year after the last for the index), with the prescribed settings, split into shares of about equal cost |
| `tools/engine_facts.py` | `data/facts.json`: the places' longitudes, the civil clocks, the Kollam epochs (Siṃha and Kanyā year starts) and the modern method's change of ΔT model (the year, each model's range end, the difference), from the engine's own records and runs |
| `tools/build_index.py` | the whole-period search index (one gzipped file per method, place and month rule, about 3.5 MB in all), read back against every year file |
| `tools/manifest.py` | the manifest (the engine, its facts, per-method seam counts, the index files with their SHA-256), the merged names, and optionally one CSV per place and year |
| `tools/check_build.py` | every file present once and engine-made by the pinned release with the prescribed settings, every day once, the index rebuilt byte for byte, the facts and counts recomputed, and seeded fresh recomputes (the boundary years at every place), in which the columns an alternative month-rule file leaves out are compared with the base file and the page's Kollam years under a Kanyā start, under every month rule, with the engine's (these engine comparisons cover the sampled files only) |
| `tools/pack.py` | the site folder with gzipped year files and the index, ready to host; checks the inventory against the manifest and needs a clean check_build report of that manifest (`--check`); `--release` refuses a page with preview placeholders |
| `tools/archive.py` | the release archive of a packed site: `kerala-historical-ephemeris-<version>.tar` with fixed metadata, and its SHA-256 file, reproducible (`--check` compares it with an earlier archive byte for byte) |
| `tools/pages_extras.py` | run by the Pages workflow on the served copy only: adds GoatCounter visitor counting (`tools/goatcounter/count.v5.js`, stored with the repository) and a line about it under About and cite; the release archive has no counter |
| `tools/digest.py` | the SHA-256 of every data file a pack ships, recorded by check_build and checked by pack |

## Licences

The Kerala Historical Ephemeris data and text are licensed under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
Credit Thomas Mathew and Byju Mathew, identify the version used, link to
the licence and indicate any changes.

The site's code is licensed under the
[Apache License 2.0 (Apache-2.0)](https://www.apache.org/licenses/LICENSE-2.0).

jyotirganita and other third-party materials retain their own licences.
The full licence texts are in `LICENSE` (Apache-2.0) and `LICENSE-CC-BY-4.0` (CC BY 4.0).
Data and text are the year files, the search index, and the wording of the page and of this README. Code is the page's markup, styles and script and everything under `tools/`.
The fonts in `site/fonts/` (Literata, Source Sans 3, Noto Sans Malayalam) keep their own licence, the
SIL Open Font License 1.1; `site/fonts/README.txt` names their source and the licence files.
