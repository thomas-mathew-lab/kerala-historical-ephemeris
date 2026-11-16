"""Regenerate the site's data from a release of jyotirganita on PyPI: one command.

Usage:
  python tools/regenerate.py all [<version>]      every step below on this machine
  python tools/regenerate.py pin <version>        pin the release (tools/pin_release.py)
  python tools/regenerate.py setup                the environment and the kernel
  python tools/regenerate.py jobs [--shares N]    the job lists (tools/jobs.py)
  (all, jobs and finish take --years A-B for a trial build of a few years)
  python tools/regenerate.py run [--share K]      run the jobs (all, or share K of N); resumes
  python tools/regenerate.py finish [--release]   engine facts, index, manifest, check, pack, archive (twice)

Everything is written under build/ in the repository (git-ignored): build/venv (the pinned
environment, tools/requirements-run.txt, installed without bytecode), build/kernels (the DE441
kernel, fetched and verified by the engine's own fetch-kernel), build/jobs, build/data and
build/after (the year files and the year after the last), build/check.json, build/pack/site (the
site to host) and build/archive, build/archive2 (the release archive, made twice and compared byte
for byte).

`all <version>` pins the version first when it differs from tools/site.json's, then runs every step;
the whole build takes about 350 CPU-hours by the cost estimate of tools/jobs.py (1.0.0, 2 Nov 2026),
so on one 4-CPU machine about 90 hours. To spread it over N machines: `jobs --shares N` once, `run --share K` on machine K (each
with its own `setup`), then gather every machine's build/data and build/after into one and run
`finish`. A run that stops is resumed by running it again: the commands whose year files are all
written by the pinned release with the prescribed settings (each file's config hash is the
engine's for its run, tools/config_hashes.py) are skipped; a file of an older release or other
settings is rebuilt, and a command cut midway is rerun whole (it writes the same files).

Each step only runs the tools: the values are jyotirganita's, written by tools/build_data.py
(unit and rounding conversions only, stated there), and tools/check_build.py recomputes a sample
from the engine. The steps stop at the first failure.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
B = ROOT / "build"
VENV, KERNELS, JOBS, DATA, AFTER = B / "venv", B / "kernels", B / "jobs", B / "data", B / "after"
PY = VENV / "bin" / "python"
sys.path.insert(0, str(TOOLS))
from config import RELEASE


def site_packages() -> Path:
    return Path(subprocess.run([str(PY), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
                               capture_output=True, text=True, check=True, env=env()).stdout.strip())


def env() -> dict[str, str]:
    """The environment of every step: no bytecode written (tools/engine_check.py requires it), the kernel folder."""
    e = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONPYCACHEPREFIX")}
    return {**e, "PYTHONDONTWRITEBYTECODE": "1", "JYOTIRGANITA_KERNEL_DIR": str(KERNELS)}


def sh(*cmd: str | Path, **kw) -> None:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, env=kw.pop("env", env()), cwd=ROOT, **kw)


def pin(version: str) -> None:
    sh(sys.executable, TOOLS / "pin_release.py", version)


def setup() -> None:
    if not PY.exists():
        sh(sys.executable, "-m", "venv", VENV)
    sh(PY, "-m", "pip", "install", "-q", "--no-compile", "--require-hashes", "-r", TOOLS / "requirements-run.txt")
    KERNELS.mkdir(parents=True, exist_ok=True)
    sh(VENV / "bin" / "jyotirganita", "fetch-kernel", "de441")


def jobs(shares: int, years: str | None) -> None:
    span = ["--first", years.split("-")[0], "--last", years.split("-")[1]] if years else []
    sh(sys.executable, TOOLS / "jobs.py", JOBS, "--shares", str(shares), *span)


def config_hashes() -> dict[str, str]:
    """The engine's config hash of every run of the build (tools/config_hashes.py, under the pinned
    environment), kept in build/jobs/config_hashes.json with the SHA-256 of tools/site.json it was made from."""
    import hashlib
    site = hashlib.sha256((TOOLS / "site.json").read_bytes()).hexdigest()
    f = JOBS / "config_hashes.json"
    try:
        held = json.loads(f.read_text())
        if held.get("site_json_sha256") == site:
            return held["hashes"]
    except (OSError, ValueError, KeyError):
        pass
    sh(PY, TOOLS / "config_hashes.py", "--engine", site_packages(), "--out", f)
    doc = json.loads(f.read_text())
    f.write_text(json.dumps({**doc, "site_json_sha256": site}, indent=1) + "\n")
    return doc["hashes"]


def remaining(lines: list[str]) -> list[str]:
    """The commands whose year files are not all written by the pinned release with the prescribed settings.

    A file counts as written only when it parses, names the engine of tools/site.json's release (read afresh
    here, so that after `all <version>` pins a new release every older file is rebuilt) and carries the
    config hash the engine gives that run (tools/config_hashes.py: the method's preset, the place, the month
    rule and the settings prescribed for its year), so that a file of an older release, other settings or
    another rule is rebuilt; a base file must also name the prescribed preset, observer and settings. A command
    cut midway is rerun whole (it writes the same files). tools/check_build.py checks all of it again."""
    import importlib

    import config
    importlib.reload(config)  # tools/site.json as it is now, after a pin in this same process
    version = config.RELEASE["version"]
    source = f"PyPI jyotirganita=={version}"
    hashes = config_hashes()
    files = {j["cmd"]: j["files"] for j in json.loads((JOBS / "jobs.json").read_text())["jobs"]}

    def first_of(method: str, year: int) -> int:
        st, y = config.expected_set(method, year), year
        while y - 1 >= config.FIRST and config.expected_set(method, y - 1) == st:
            y -= 1
        return y

    def done(f: str) -> bool:
        after = f.startswith("after/")
        rel = f[len("after/"):] if after else f
        p = (AFTER if after else DATA) / rel
        try:
            d = json.loads(p.read_text())
            method, place, name = rel.split("/")
            year, _, rule = name[: -len(".json")].partition(".")
            eng = d["engine"]
            if ((eng.get("version"), eng.get("source")) != (version, source) or int(d["year"]) != int(year)
                    or not isinstance(d.get("days"), list)
                    or d.get("config_hash") != hashes.get(f"{method}/{place}/{rule or 'default'}/{first_of(method, int(year))}")):
                return False
            if rule == "mean_jupiter":  # tools/mean_jupiter.py
                return (d.get("element") == rule and d.get("method") == method and d.get("observer") == config.observer(place)
                        and len(d["days"]) > 0)
            if rule:
                return d.get("month_rule") == rule
            return (d.get("preset") == config.PRESET[method] and d.get("observer") == config.observer(place)
                    and d.get("set", {}) == config.expected_set(method, int(year)))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return False

    return [c for c in lines if not all(done(f) for f in files[c])]


def run(share: int | None) -> None:
    meta = json.loads((JOBS / "jobs.json").read_text())
    names = [f"share{share}.txt"] if share else [f"share{k}.txt" for k in range(1, meta["shares"] + 1)]
    lines = [c for n in names for c in (JOBS / n).read_text().splitlines()]
    todo = remaining(lines)
    print(f"{len(todo)} of {len(lines)} commands to run", flush=True)
    e = {**env(), "PY": str(PY), "ENGINE": str(site_packages()), "OUT": str(DATA), "AFTER": str(AFTER)}
    p = subprocess.run(["xargs", "-P", str(os.cpu_count() or 4), "-I{}", "sh", "-c", "{}"],
                       input="".join(c + "\n" for c in todo), text=True, env=e, cwd=ROOT, check=False)
    left = remaining(lines)
    if p.returncode or left:
        raise SystemExit(f"{len(left)} commands not finished (xargs exit {p.returncode}); run again to resume")


def finish(release: bool, years: str | None) -> None:
    import shutil
    for d in ("pack", "pack2", "archive", "archive2"):
        shutil.rmtree(B / d, ignore_errors=True)
    eng = site_packages()
    sh(PY, TOOLS / "engine_facts.py", "--engine", eng, "--out", DATA)
    sh(PY, TOOLS / "build_index.py", DATA, "--after", AFTER)
    sh(PY, TOOLS / "manifest.py", DATA, "--gz", "--no-csv")
    # the recompute results are kept in build/recompute (check_build.py --cache), so a finish cut short resumes
    sh(PY, TOOLS / "check_build.py", DATA, eng, PY, B / "check.json", "--after", AFTER, "--cache", B / "recompute",
       *(["--years", years] if years else []))
    for k, (pk, ar) in enumerate([(B / "pack", B / "archive"), (B / "pack2", B / "archive2")]):
        sh(PY, TOOLS / "pack.py", DATA, ROOT / "site", pk / "site", "--check", B / "check.json",
           *(["--release"] if release else []))
        sh(PY, TOOLS / "archive.py", pk, ar, *(["--check", B / "archive"] if k else []))


def main() -> None:
    a = sys.argv[1:]
    if not a:
        raise SystemExit(__doc__)
    step = a[0]
    opt = lambda name, default=None: a[a.index(name) + 1] if name in a else default
    if step == "pin":
        pin(a[1])
    elif step == "setup":
        setup()
    elif step == "jobs":
        jobs(int(opt("--shares", 1)), opt("--years"))
    elif step == "run":
        run(int(opt("--share")) if "--share" in a else None)
    elif step == "finish":
        finish("--release" in a, opt("--years"))
    elif step == "all":
        if len(a) > 1 and not a[1].startswith("--") and a[1] != RELEASE["version"]:
            pin(a[1])
            # the pinned release is read again by every later step (each runs its tools afresh)
        setup()
        jobs(1, opt("--years"))
        run(None)
        finish("--release" in a, opt("--years"))
    else:
        raise SystemExit(f"unknown step {step!r}\n{__doc__}")


if __name__ == "__main__":
    main()
