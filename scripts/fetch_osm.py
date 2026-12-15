"""Download the walkable streets of a bounding box from OpenStreetMap into a JSON file.

Usage: python scripts/fetch_osm.py SOUTH WEST NORTH EAST OUTPUT [--url OVERPASS_URL]

The file keeps the ways of the Overpass answer (node ids and coordinates), nothing else.
The data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import argparse
import json
import urllib.parse
import urllib.request

HIGHWAYS = (
    "primary|secondary|tertiary|unclassified|residential|living_street|pedestrian|"
    "footway|path|cycleway|track"
)


def query(south: float, west: float, north: float, east: float) -> str:
    """Return the Overpass query for the walkable ways of a bounding box."""
    return (
        "[out:json][timeout:60];"
        f'way["highway"~"^({HIGHWAYS})$"]["footway"!~"^(sidewalk|crossing)$"]'
        f'["access"!~"^(private|no)$"]({south},{west},{north},{east});out geom;'
    )


def main() -> None:
    """Fetch the streets and write them to the output file."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("south", "west", "north", "east"):
        parser.add_argument(name, type=float)
    parser.add_argument("output")
    parser.add_argument(
        "--url", default="https://overpass.kumi.systems/api/interpreter"
    )
    args = parser.parse_args()
    data = urllib.parse.urlencode(
        {"data": query(args.south, args.west, args.north, args.east)}
    ).encode()
    with urllib.request.urlopen(args.url, data, timeout=120) as response:
        answer = json.load(response)
    ways = [
        {
            "id": w["id"],
            "highway": w["tags"]["highway"],
            "name": w["tags"].get("name", ""),
            "nodes": w["nodes"],
            "lat": [p["lat"] for p in w["geometry"]],
            "lon": [p["lon"] for p in w["geometry"]],
        }
        for w in answer["elements"]
        if w["type"] == "way"
    ]
    out = {
        "bbox": [args.south, args.west, args.north, args.east],
        "attribution": "(c) OpenStreetMap contributors, ODbL",
        "ways": ways,
    }
    with open(args.output, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"{len(ways)} ways -> {args.output}")


if __name__ == "__main__":
    main()
