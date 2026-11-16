"""Make the release archive of a packed site, reproducibly: one tar with its SHA-256.

Usage: python tools/archive.py <packed dir> <out dir> [--check <earlier out dir>]

<packed dir> holds `site/` as tools/pack.py wrote it. The tar holds `site/` and everything under it,
in sorted order, every entry with owner and group 0, mode 0644 (directories 0755), modification time
2026-01-01T00:00:00Z and no user or group names (PAX format), so the same packed files always give
the same bytes. Writes kerala-historical-ephemeris-<version>.tar, the version read from the page's
VERSION, and kerala-historical-ephemeris-<version>.tar.sha256. Before the tar is written, the packed
site's SHA256SUMS is checked against its files. With --check, the new tar must equal the one in the
earlier out dir byte for byte (a second pack and archive of the same data reproduces the first).
"""

from __future__ import annotations

import hashlib
import io
import re
import sys
import tarfile
from pathlib import Path

MTIME = 1767225600  # 2026-01-01T00:00:00Z


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    earlier = Path(sys.argv[sys.argv.index("--check") + 1]) if "--check" in sys.argv else None
    site = src / "site"
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    sums = (site / "SHA256SUMS").read_text().splitlines()
    listed = {}
    for line in sums:
        h, name = line.split("  ", 1)
        listed[name] = h
    files = sorted(p for p in site.rglob("*") if p.is_file() and p.name != "SHA256SUMS")
    names = {str(p.relative_to(site)) for p in files}
    if names != set(listed) - {"SHA256SUMS"}:
        raise SystemExit(f"SHA256SUMS and the files differ: {sorted(names ^ (set(listed) - {'SHA256SUMS'}))[:5]}")
    for p in files:
        if hashlib.sha256(p.read_bytes()).hexdigest() != listed[str(p.relative_to(site))]:
            raise SystemExit(f"{p}: SHA-256 differs from SHA256SUMS")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        entries = sorted([site, *site.rglob("*")], key=lambda p: str(p.relative_to(src)))
        for p in entries:
            ti = tar.gettarinfo(str(p), arcname=str(p.relative_to(src)))
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ""
            ti.mtime = MTIME
            ti.mode = 0o755 if p.is_dir() else 0o644
            ti.pax_headers = {}
            if p.is_file():
                with p.open("rb") as fh:
                    tar.addfile(ti, fh)
            else:
                tar.addfile(ti)
    data = buf.getvalue()
    found = re.findall(r'^const VERSION = "([0-9][0-9A-Za-z.+-]*)";$', (site / "index.html").read_text(), re.M)
    if len(found) != 1:
        raise SystemExit("index.html: no single const VERSION line")
    name = f"kerala-historical-ephemeris-{found[0]}.tar"
    (out / name).write_bytes(data)
    (out / f"{name}.sha256").write_text(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
    print(f"{name}: {len(data) / 1e6:.1f} MB; sha256 {hashlib.sha256(data).hexdigest()}")
    if earlier:
        # the earlier tar itself, byte for byte, not only its checksum
        if (earlier / name).read_bytes() != data:
            raise SystemExit(f"{earlier / name}: differs from this archive")
        if (earlier / f"{name}.sha256").read_text() != (out / f"{name}.sha256").read_text():
            raise SystemExit(f"{earlier}: its recorded SHA-256 differs")
        print(f"identical to {earlier / name}, compared byte for byte")

if __name__ == "__main__":
    main()
