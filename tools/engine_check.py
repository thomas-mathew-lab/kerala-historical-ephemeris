"""Which engine a build runs, checked before jyotirganita is imported (tools/build_data.py, tools/check_build.py).

The data are built from the release of jyotirganita on PyPI that tools/site.json pins (its
"release" block, written by tools/pin_release.py): the version, the wheel's SHA-256 as PyPI lists
it, and record_sha256, the SHA-256 of that wheel's RECORD entries for its package files ("path,hash"
lines for jyotirganita/..., sorted, each ending in a newline), which fix every file's hash. The
environment is installed from tools/requirements-run.txt, written with it.

This module imports nothing of jyotirganita, so that the check runs before any of its code does.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import sys
from importlib.metadata import distribution
from pathlib import Path

from config import RELEASE

RELEASE_VERSION = RELEASE["version"]
RELEASE_RECORD = RELEASE["record_sha256"]
RELEASE_SOURCE = f"PyPI jyotirganita=={RELEASE_VERSION}"
KERNEL_FOLDER = "jyotirganita/data/ephemerides/"  # fetched kernels, which the engine checks itself


def engine_arg(argv: list[str]) -> Path:
    """The --engine argument of a command line, read before argparse runs; given exactly once
    (the caller then requires argparse's value to be this one, engine_source's "path")."""
    found = [Path(argv[i + 1]) for i, a in enumerate(argv[:-1]) if a == "--engine"]
    found += [Path(a.split("=", 1)[1]) for a in argv if a.startswith("--engine=")]
    if len(found) != 1:
        raise SystemExit("give --engine exactly once")
    return found[0]


def engine_source(engine: Path) -> dict:
    """The engine at `engine`, checked; refuses anything else.

    The pinned release (tools/site.json): its version; the installed RECORD's package entries those
    of the PyPI wheel (record_sha256); every package file present with its hash and no other file
    (fetched kernels excepted); the installed package, and the one an import would load, the one in
    `engine`; jyotirganita not imported yet; no bytecode written, no cache folder elsewhere
    (PYTHONPYCACHEPREFIX) and none in the package, so that the source checked is the code that runs."""
    engine = engine.resolve()
    if "jyotirganita" in sys.modules:
        raise SystemExit("jyotirganita was imported before its check")
    if not sys.dont_write_bytecode or sys.pycache_prefix is not None:
        raise SystemExit("run with PYTHONDONTWRITEBYTECODE=1 and without PYTHONPYCACHEPREFIX")
    dist = distribution("jyotirganita")
    if dist.version != RELEASE_VERSION:
        raise SystemExit(f"installed jyotirganita {dist.version}, not the release {RELEASE_VERSION}")
    pkg = engine / "jyotirganita"
    spec = importlib.util.find_spec("jyotirganita")  # where an import would load it from, without running it
    if (Path(dist.locate_file("jyotirganita/__init__.py")).resolve().parent != pkg
            or spec is None or spec.origin is None or Path(spec.origin).resolve().parent != pkg):
        raise SystemExit(f"the installed jyotirganita, or the one an import would load, is not {pkg}")
    caches = sorted(str(q) for q in pkg.rglob("*") if q.suffix == ".pyc" or q.name == "__pycache__")
    if caches:
        raise SystemExit(f"bytecode caches in {pkg} (install with pip --no-compile, or delete them): {caches[:3]}")
    entries = sorted((str(f), f.hash) for f in dist.files or [] if str(f).startswith("jyotirganita/") and f.hash)
    listed = "".join(f"{f},{h.mode}={h.value}\n" for f, h in entries)
    if hashlib.sha256(listed.encode()).hexdigest() != RELEASE_RECORD:
        raise SystemExit("the installed RECORD is not the PyPI wheel's (RELEASE_RECORD)")
    for f, h in entries:
        got = base64.urlsafe_b64encode(hashlib.new(h.mode, (engine / f).read_bytes()).digest()).rstrip(b"=").decode()
        if got != h.value:
            raise SystemExit(f"{f}: differs from the release's RECORD")
    names = {f for f, _ in entries}
    extra = sorted(r for q in pkg.rglob("*") if q.is_file()
                   and (r := q.relative_to(engine).as_posix()) not in names and not r.startswith(KERNEL_FOLDER))
    if extra:
        raise SystemExit(f"files in the package that the release does not hold: {extra[:5]}")
    return {"path": str(engine), "version": RELEASE_VERSION, "source": RELEASE_SOURCE, "record_checked": len(entries)}
