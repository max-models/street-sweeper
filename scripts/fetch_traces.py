"""Download public GPS traces of a bounding box from OpenStreetMap into GPX files.

Usage: python scripts/fetch_traces.py SOUTH WEST NORTH EAST OUTPUT_DIR [--pages N]

Uses the public trackpoints API (no account needed): each page holds up to 5000 points
of public traces, written to ``OUTPUT_DIR/trackpoints-<page>.gpx``. The traces are
contributed by OpenStreetMap users under the terms of OpenStreetMap
(https://www.openstreetmap.org/copyright): keep them outside the repository, and
publish matched street ids, not tracks. The API asks for modest use, so the script
waits a second between pages.
"""

import argparse
import time
import urllib.request
from pathlib import Path

URL = (
    "https://api.openstreetmap.org/api/0.6/trackpoints?bbox={w},{s},{e},{n}&page={page}"
)


def main() -> None:
    """Fetch the pages and write them to the output folder."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("south", "west", "north", "east"):
        parser.add_argument(name, type=float)
    parser.add_argument("output")
    parser.add_argument("--pages", type=int, default=5, help="most pages to fetch")
    args = parser.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    for page in range(args.pages):
        url = URL.format(
            w=args.west, s=args.south, e=args.east, n=args.north, page=page
        )
        request = urllib.request.Request(url, headers={"User-Agent": "street-sweeper"})
        with urllib.request.urlopen(request, timeout=120) as response:
            body = response.read()
        points = body.count(b"<trkpt")
        if not points:
            break
        (out / f"trackpoints-{page}.gpx").write_bytes(body)
        print(f"page {page}: {points} points")
        time.sleep(1.0)


if __name__ == "__main__":
    main()
