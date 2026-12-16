"""GPS tracks from GPX and FIT files.

A :class:`Track` is a list of fixes with latitude, longitude and, when the file has
it, a time. :func:`read_tracks` reads files and folders; :meth:`Track.to_xy` puts a
track in the metres of a street network for the map matcher.
"""

from __future__ import annotations

import struct
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

_EARTH_RADIUS = 6_371_000.0

#: Seconds between 1970-01-01 and the FIT epoch, 1989-12-31.
_FIT_EPOCH = 631_065_600


def _haversine(lat1, lon1, lat2, lon2) -> np.ndarray:
    """Return great-circle distances in metres between arrays of positions."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = (
        np.sin((p2 - p1) / 2) ** 2
        + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * _EARTH_RADIUS * np.arcsin(np.sqrt(a))


@dataclass(frozen=True)
class Track:
    """A GPS track.

    Attributes:
        lat: Latitudes in degrees, shape ``(m,)``.
        lon: Longitudes in degrees, shape ``(m,)``.
        time: Seconds since 1970-01-01 of each fix, shape ``(m,)``; ``None`` when the
            file has no times.
    """

    lat: np.ndarray
    lon: np.ndarray
    time: np.ndarray | None = None

    def to_xy(self, projection) -> np.ndarray:
        """Return the fixes in metres, shape ``(m, 2)``, with a network's projection."""
        return np.array(
            [
                projection.forward(la, lo)
                for la, lo in zip(self.lat, self.lon, strict=True)
            ]
        ).reshape(-1, 2)

    def length(self) -> float:
        """Return the length of the track in metres."""
        return float(
            _haversine(self.lat[:-1], self.lon[:-1], self.lat[1:], self.lon[1:]).sum()
        )

    def split(self, max_gap: float = 60.0, max_jump: float = 200.0) -> list[Track]:
        """Cut the track where the recording paused or the position jumped.

        A cut falls between two fixes more than ``max_gap`` seconds apart (needs
        times) or more than ``max_jump`` metres apart. Pieces of one fix are dropped.
        """
        if len(self) < 2:
            return []
        jump = (
            _haversine(self.lat[:-1], self.lon[:-1], self.lat[1:], self.lon[1:])
            > max_jump
        )
        if self.time is not None:
            jump |= np.diff(self.time) > max_gap
        cuts = np.flatnonzero(jump) + 1
        edges = np.concatenate([[0], cuts, [len(self)]])
        return [
            Track(
                self.lat[a:b],
                self.lon[a:b],
                None if self.time is None else self.time[a:b],
            )
            for a, b in zip(edges[:-1], edges[1:], strict=True)
            if b - a > 1
        ]

    def __len__(self) -> int:
        """Return the number of fixes."""
        return len(self.lat)


def _tag(element: ET.Element) -> str:
    """Return an XML tag without its namespace."""
    return element.tag.rsplit("}", 1)[-1]


def _seconds(text: str | None) -> float:
    """Return the seconds since 1970 of an ISO 8601 time, ``nan`` when it is missing."""
    if not text:
        return float("nan")
    return datetime.fromisoformat(text.strip().replace("Z", "+00:00")).timestamp()


def parse_gpx(text: str | bytes) -> list[Track]:
    """Return the track segments of a GPX document, one :class:`Track` each.

    Waypoints and routes are ignored; GPX 1.0 and 1.1 both work.
    """
    root = ET.fromstring(text)
    tracks = []
    for seg in (e for e in root.iter() if _tag(e) == "trkseg"):
        points = [e for e in seg if _tag(e) == "trkpt"]
        if len(points) < 2:
            continue
        lat = np.array([float(p.attrib["lat"]) for p in points])
        lon = np.array([float(p.attrib["lon"]) for p in points])
        times = np.array(
            [
                _seconds(next((c.text for c in p if _tag(c) == "time"), None))
                for p in points
            ]
        )
        tracks.append(Track(lat, lon, None if np.isnan(times).any() else times))
    return tracks


_FIT_SIZES = {
    0: 1,
    1: 1,
    2: 1,
    3: 2,
    4: 2,
    5: 4,
    6: 4,
    7: 1,
    8: 4,
    9: 8,
    10: 1,
    11: 2,
    12: 4,
    13: 1,
    14: 8,
    15: 8,
    16: 8,
}


def parse_fit(data: bytes) -> list[Track]:
    """Return the track of a FIT activity file: the ``record`` messages with a position.

    Only the latitude, longitude and timestamp fields of ``record`` messages (number
    20) are read; other messages are skipped. Positions are stored as semicircles.
    Compressed timestamp headers are supported; developer fields are skipped.
    """
    if len(data) < 12 or data[8:12] != b".FIT":
        raise ValueError("not a FIT file")
    size = data[0]
    end = size + struct.unpack_from("<I", data, 4)[0]
    pos = size
    defs: dict[int, tuple[str, int, list[tuple[int, ...]], int]] = {}
    lat, lon, time = [], [], []
    last_time = 0
    stamped = False
    while pos < end:
        header = data[pos]
        pos += 1
        if header & 0x80:  # compressed timestamp data message
            local = (header >> 5) & 0x03
            offset = header & 0x1F
            stamp = (last_time & ~0x1F) + offset
            if offset < last_time & 0x1F:
                stamp += 32
            last_time = stamp
        else:
            local = header & 0x0F
            stamp = None
        if not header & 0x80 and header & 0x40:  # definition message
            arch = data[pos + 1]
            order = ">" if arch else "<"
            number = struct.unpack_from(order + "H", data, pos + 2)[0]
            count = data[pos + 4]
            fields = [
                tuple(data[pos + 5 + 3 * k : pos + 8 + 3 * k]) for k in range(count)
            ]
            pos += 5 + 3 * count
            developer = 0
            if header & 0x20:
                n_dev = data[pos]
                developer = sum(data[pos + 2 + 3 * k] for k in range(n_dev))
                pos += 1 + 3 * n_dev
            defs[local] = (order, number, fields, developer)
            continue
        order, number, fields, developer = defs[local]
        row = {}
        for num, length, _base in fields:
            if number == 20 and num in (0, 1, 253) and length == 4:
                kind = "i" if num in (0, 1) else "I"
                row[num] = struct.unpack_from(order + kind, data, pos)[0]
            pos += length
        pos += developer
        if 253 in row:
            last_time = row[253]
            stamped = True
        if number == 20 and 0 in row and 1 in row:
            if row[0] == 0x7FFFFFFF or row[1] == 0x7FFFFFFF:
                continue
            lat.append(row[0] * 180.0 / 2**31)
            lon.append(row[1] * 180.0 / 2**31)
            time.append(last_time + _FIT_EPOCH)
    if len(lat) < 2:
        return []
    times = np.array(time, dtype=float) if stamped else None
    return [Track(np.array(lat), np.array(lon), times)]


def read_tracks(path: str | Path) -> list[Track]:
    """Return the tracks of a ``.gpx`` or ``.fit`` file, or of all such files in a folder.

    Folders are searched recursively and read in sorted order.
    """
    path = Path(path)
    if path.is_dir():
        files = sorted(
            p for p in path.rglob("*") if p.suffix.lower() in (".gpx", ".fit")
        )
        return [t for f in files for t in read_tracks(f)]
    suffix = path.suffix.lower()
    if suffix == ".gpx":
        return parse_gpx(path.read_bytes())
    if suffix == ".fit":
        return parse_fit(path.read_bytes())
    raise ValueError(f"unsupported track file {path.name}: use .gpx or .fit")


def split_tracks(
    tracks: Iterable[Track], max_gap: float = 60.0, max_jump: float = 200.0
) -> list[Track]:
    """Return the tracks cut at pauses and jumps, see :meth:`Track.split`."""
    return [piece for t in tracks for piece in t.split(max_gap, max_jump)]
