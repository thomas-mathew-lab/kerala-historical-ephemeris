"""Add visitor counting to the copy of the site that GitHub Pages serves, and to that copy only.

Usage: python tools/pages_extras.py <site dir> --goatcounter <code>

Run by .github/workflows/pages.yml after the release archive and SHA256SUMS are checked. In <site dir>:
copies tools/goatcounter/count.v5.js beside index.html (its SHA-256 checked), adds the GoatCounter
script tag that sends page views to https://<code>.goatcounter.com/count, adds a "Visitor count" line to
About and cite, says in the two notes that speak of requests leaving the site that only fonts are meant,
and rewrites SHA256SUMS for the files changed or added. Each text replaced must occur exactly once, or
nothing is written. The release archive (and its copy on Zenodo) is not changed: it has no counter.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sys
from pathlib import Path

COUNT_JS = "count.v5.js"
COUNT_SHA256 = "9e4391f5c18cb24de433b6ef31d8b1f1c85ee41c6f0ad274b28664168063725a"
ABOUT = ("<dt>Visitor count</dt><dd>This online site counts page views with "
         "<a href=\"https://www.goatcounter.com/\">GoatCounter</a>, which sets no cookies and collects no "
         "personal data. The copy of the site archived on Zenodo has no counter.</dd>\n        ")


def once(text: str, old: str, new: str, where: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"{where}: expected one {old!r}, found {text.count(old)}")
    return text.replace(old, new)


def main() -> None:
    site = Path(sys.argv[1])
    code = sys.argv[sys.argv.index("--goatcounter") + 1]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,48}[a-z0-9]", code):
        raise SystemExit(f"not a GoatCounter code: {code!r}")
    js = Path(__file__).parent / "goatcounter" / COUNT_JS
    if hashlib.sha256(js.read_bytes()).hexdigest() != COUNT_SHA256:
        raise SystemExit(f"{js}: SHA-256 differs from the one recorded")
    page = (site / "index.html").read_text()
    page = once(page, "</body>", f'<script data-goatcounter="https://{code}.goatcounter.com/count" async '
                f'src="{COUNT_JS}"></script>\n</body>', "index.html")
    page = once(page, "<dt>Report an error</dt>", ABOUT + "<dt>Report an error</dt>", "index.html")
    page = once(page, ": no request leaves the site */", ": no font request leaves the site */", "index.html")
    fonts = once((site / "fonts" / "README.txt").read_text(),
                 "stored here so that the site requests nothing from elsewhere.",
                 "stored here so that the site loads no fonts from elsewhere.", "fonts/README.txt")
    sums = dict(reversed(line.split("  ", 1)) for line in (site / "SHA256SUMS").read_text().splitlines())
    (site / "index.html").write_text(page)
    (site / "fonts" / "README.txt").write_text(fonts)
    shutil.copyfile(js, site / COUNT_JS)
    for rel in ("index.html", "fonts/README.txt", COUNT_JS):
        sums[rel] = hashlib.sha256((site / rel).read_bytes()).hexdigest()
    (site / "SHA256SUMS").write_text("".join(f"{sums[k]}  {k}\n" for k in sorted(sums)))
    print(f"GoatCounter {code}: index.html, fonts/README.txt and SHA256SUMS updated, {COUNT_JS} added")


if __name__ == "__main__":
    main()
