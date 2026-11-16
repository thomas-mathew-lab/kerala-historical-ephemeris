"""Write the job lists of a full data build: every year file of every method, place and month rule.

Usage: python tools/jobs.py <out dir> [--shares N] [--first 500] [--last 2025]

Writes <out dir>/share<k>.txt (k = 1..N, default 8), one shell command per line, and
<out dir>/jobs.json (every job with its files and estimated cost). Each command runs
tools/build_data.py for a run of consecutive years of one method, place and month rule, with the
settings tools/site.json prescribes for its method and year (tools/check_build.py checks them in
every file), or tools/mean_jupiter.py for a run of years of a method tools/site.json marks
mean_jupiter, at one place.
A command reads four variables: $PY (the interpreter of the environment made from
tools/requirements-run.txt, where the pinned jyotirganita release is installed), $ENGINE (that environment's
site-packages folder), $OUT (the data folder) and
$AFTER (the folder for the year after the last, which tools/build_index.py --after reads); and
JYOTIRGANITA_KERNEL_DIR for the modern method's kernel. Run the commands from the repository's root.

The year after the last (its first day only, base files only) is built into $AFTER, outside the data folder.
The shares are balanced by an estimated cost per year file (seconds on one CPU, measured with the
public 1.0.0 on 2 Nov 2026); a command can be run again whole, since every year file it writes is
written again the same.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from config import ALT_RULES, MEAN_JUPITER, PLACES, PRESET, expected_set, observer
from config import FIRST as SITE_FIRST
from config import LAST as SITE_LAST

RULES = [None, *ALT_RULES]  # None: the default (aparāhṇa) rule, the base file
COST = {"parahita": 5, "aryabhatiya": 6, "suryasiddhanta": 15, "modern_de": 62}  # s per year file
START = {"parahita": 10, "aryabhatiya": 10, "suryasiddhanta": 10, "modern_de": 18}  # s per command
CHUNK = {"parahita": 25, "aryabhatiya": 25, "suryasiddhanta": 20, "modern_de": 5}  # years per command
# mean Jupiter (tools/mean_jupiter.py): s per year, measured for Parahita with 4 commands at a time (4 Nov 2026),
# and years per command
MEAN_COST, MEAN_START, MEAN_CHUNK = 13, 5, 25

out = Path(sys.argv[1])
SHARES = int(sys.argv[sys.argv.index("--shares") + 1]) if "--shares" in sys.argv else 8
FIRST = int(sys.argv[sys.argv.index("--first") + 1]) if "--first" in sys.argv else SITE_FIRST
LAST = int(sys.argv[sys.argv.index("--last") + 1]) if "--last" in sys.argv else SITE_LAST


def settings(method: str, y: int) -> list[str]:
    return [f"{k}={v}" for k, v in expected_set(method, y).items()]


def command(method: str, place: str, rule: str | None, years: list[int], dest: str, days: int | None = None) -> str:
    sets = " ".join(f"--set {s}" for s in settings(method, years[0]))
    return " ".join(x for x in [
        f"PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$ENGINE $PY tools/build_data.py --engine $ENGINE --out {dest}",
        f"--preset {PRESET[method]} --observer {observer(place)}", " ".join(f"--year {y}" for y in years),
        f"--days {days}" if days else "", f"--month-rule {rule}" if rule else "", sets] if x)


jobs = []
for m in PRESET:
    for pl in PLACES:
        for rule in RULES:
            # runs of consecutive years with the same settings, cut into commands of CHUNK[m] years
            runs: list[list[int]] = []
            for y in range(FIRST, LAST + 1):
                if runs and settings(m, y) == settings(m, runs[-1][-1]) and len(runs[-1]) < CHUNK[m]:
                    runs[-1].append(y)
                else:
                    runs.append([y])
            for ys in runs:
                name = [f"{m}/{pl}/{y}.json" if rule is None else f"{m}/{pl}/{y}.{rule}.json" for y in ys]
                jobs.append({"cmd": command(m, pl, rule, ys, "$OUT"), "files": name,
                             "cost": START[m] + COST[m] * len(ys)})
        # the year after the last: its first day only, which the index reads (a whole year can run past
        # the end of a series the engine holds, such as the IERS ΔT, and is refused)
        jobs.append({"cmd": command(m, pl, None, [LAST + 1], "$AFTER", days=1), "files": [f"after/{m}/{pl}/{LAST + 1}.json"],
                     "cost": START[m] + COST[m]})
        # mean Jupiter beside the year files, for the methods tools/site.json marks
        for a in range(FIRST, LAST + 1, MEAN_CHUNK) if m in MEAN_JUPITER else []:
            b = min(a + MEAN_CHUNK - 1, LAST)
            jobs.append({"cmd": (f"PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$ENGINE $PY tools/mean_jupiter.py --engine $ENGINE "
                                 f"--out $OUT --method {m} --place {pl} --from {a} --to {b}"),
                         "files": [f"{m}/{pl}/{y}.mean_jupiter.json" for y in range(a, b + 1)],
                         "cost": MEAN_START + MEAN_COST * (b - a + 1)})

# longest first, each to the share with the least cost so far
load = [0] * SHARES
share: list[list[dict]] = [[] for _ in range(SHARES)]
for j in sorted(jobs, key=lambda j: -j["cost"]):
    k = load.index(min(load))
    share[k].append(j)
    load[k] += j["cost"]
out.mkdir(parents=True, exist_ok=True)
for k, js in enumerate(share, 1):
    (out / f"share{k}.txt").write_text("".join(j["cmd"] + "\n" for j in js))
files = sum(len(j["files"]) for j in jobs)
(out / "jobs.json").write_text(json.dumps({"first": FIRST, "last": LAST, "shares": SHARES, "files": files,
                                           "share_cost_s": load, "jobs": jobs}, indent=0))
print(f"{len(jobs)} commands, {files} year files; {SHARES} shares, each about {max(load) / 3600:.1f} CPU-hours "
      f"(about {max(load) / 4 / 3600:.1f} h with 4 commands at a time on 4 CPUs)")
