"""GPS tracks from GPX, TCX and FIT files, and from a Strava export.

A :class:`Track` is a list of fixes with latitude, longitude and, when the file has
it, a time. :func:`read_tracks` reads files, folders and the archive that Strava sends
when you ask for your data; :meth:`Track.to_xy` puts a track in the metres of a street
network for the map matcher.
"""

from __future__ import annotations

import csv
import gzip
import io
import struct
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from functools import partial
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
        return projection.forward(self.lat, self.lon).T

    def length(self) -> float:
        """Return the length of the track in metres."""
        return float(
            _haversine(self.lat[:-1], self.lon[:-1], self.lat[1:], self.lon[1:]).sum()
        )

    def split(
        self, max_gap: float = 60.0, max_jump: float = 200.0, still: float = 30.0
    ) -> list[Track]:
        """Cut the track where the runner moved on while the recording was off.

        A cut falls between two fixes more than ``max_jump`` metres apart, or more than
        ``max_gap`` seconds (needs times) and ``still`` metres apart. A stop at a
        traffic light is no cut: the run goes on where it stopped. Pieces of one fix
        are dropped.
        """
        if len(self) < 2:
            return []
        step = _haversine(self.lat[:-1], self.lon[:-1], self.lat[1:], self.lon[1:])
        jump = step > max_jump
        if self.time is not None:
            jump |= (np.diff(self.time) > max_gap) & (step > still)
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


def parse_tcx(text: str | bytes) -> list[Track]:
    """Return the tracks of a TCX document, one per ``Track`` element."""
    # some exports start with blanks, which XML does not allow
    root = ET.fromstring(text.strip())
    tracks = []
    for element in (e for e in root.iter() if _tag(e) == "Track"):
        rows = []
        for point in (e for e in element if _tag(e) == "Trackpoint"):
            found = {_tag(e): e.text for e in point.iter()}
            if "LatitudeDegrees" in found and "LongitudeDegrees" in found:
                lat = float(found["LatitudeDegrees"] or "nan")
                lon = float(found["LongitudeDegrees"] or "nan")
                rows.append((lat, lon, _seconds(found.get("Time"))))
        if len(rows) < 2:
            continue
        lat, lon, time = np.array(rows).T
        tracks.append(Track(lat, lon, None if np.isnan(time).any() else time))
    return tracks


def decode_polyline(text: str) -> Track:
    """Return the track of an encoded polyline, the format of the Strava API.

    Each coordinate is the difference to the last one in units of 1e-5 degrees, in
    groups of five bits per character.
    """
    values, value, shift = [], 0, 0
    for char in text:
        bits = ord(char) - 63
        if not 0 <= bits < 64:
            raise ValueError("not an encoded polyline")
        value |= (bits & 0x1F) << shift
        shift += 5
        if bits < 0x20:
            values.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
    if shift or len(values) % 2:
        raise ValueError("the encoded polyline is cut off")
    points = np.cumsum(np.array(values, dtype=float).reshape(-1, 2), axis=0) * 1e-5
    return Track(points[:, 0], points[:, 1])


#: The parser of each kind of track file.
PARSERS: dict[str, Callable[[bytes], list[Track]]] = {
    ".gpx": parse_gpx,
    ".tcx": parse_tcx,
    ".fit": parse_fit,
}


#: Largest size of a compressed file once it is unpacked, in bytes.
MAX_SIZE = 200_000_000


def is_track_file(name: str) -> bool:
    """Return whether a file name is a track file, compressed with gzip or not."""
    return Path(name.lower().removesuffix(".gz")).suffix in PARSERS


def parse_tracks(name: str, data: bytes) -> list[Track]:
    """Return the tracks in the bytes of a file; its name says the format.

    Parameters
    ----------
    name : str
        The file name: ``.gpx``, ``.tcx`` or ``.fit``, or one of them with ``.gz``.
    data : bytes
        The contents of the file.

    Raises:
        ValueError: If the format is not known or the file is broken.
    """
    if not is_track_file(name):
        raise ValueError(f"{name}: use .gpx, .tcx or .fit files, or .gz of them")
    try:
        if name.lower().endswith(".gz"):
            with gzip.open(io.BytesIO(data)) as file:
                data = file.read(MAX_SIZE + 1)
            if len(data) > MAX_SIZE:
                raise ValueError("too large")
        return PARSERS[Path(name.lower().removesuffix(".gz")).suffix](data)
    except (ValueError, SyntaxError, IndexError, KeyError, struct.error, OSError) as e:
        raise ValueError(f"{name}: not a valid track file") from e
    except EOFError as e:
        raise ValueError(f"{name}: the file is cut off") from e


def _export_runs(table: str, sports: tuple[str, ...]) -> set[str] | None:
    """Return the track files of the activities of some sports in ``activities.csv``.

    ``None`` when the table has other headings, as in an export in another language.
    """
    rows = csv.DictReader(io.StringIO(table.removeprefix("\ufeff")))
    if not {"Filename", "Activity Type"} <= set(rows.fieldnames or ()):
        return None
    return {
        row["Filename"]
        for row in rows
        if row["Filename"] and row["Activity Type"] in sports
    }


def _files(path: Path) -> dict[str, Callable[[], bytes]]:
    """Return how to read each file in a folder or archive, by its name in there."""
    if path.is_dir():
        found = [p for p in path.rglob("*") if p.is_file()]
        return {p.relative_to(path).as_posix(): p.read_bytes for p in found}
    if not zipfile.is_zipfile(path):
        raise ValueError(f"{path.name}: not a valid archive")
    archive = zipfile.ZipFile(path)
    return {n: partial(archive.read, n) for n in archive.namelist()}


#: The activity types of a Strava export that count as runs.
RUNS = ("Run", "Trail Run", "Virtual Run", "Walk", "Hike")


def read_tracks(
    path: str | Path,
    sports: tuple[str, ...] = RUNS,
    on_error: Callable[[str], None] | None = None,
) -> list[Track]:
    """Return the tracks of a file, of all files in a folder, or of a Strava export.

    A folder or ``.zip`` archive is searched for ``.gpx``, ``.tcx`` and ``.fit`` files,
    also compressed with gzip. If it holds the ``activities.csv`` of a Strava export
    (Settings, My Account, Download or Delete Your Account, Request Your Archive), only
    the activities of ``sports`` are read. The table of an export in another language
    than English is not understood; then every activity counts.

    Parameters
    ----------
    path : str or pathlib.Path
        The file, folder or archive.
    sports : tuple of str
        The activity types to read from a Strava export.
    on_error : callable, optional
        Called with a message for each broken file in a folder or archive, which is
        then skipped; without it the first broken file raises an error.

    Raises:
        ValueError: If a file is broken or of an unknown format.
        FileNotFoundError: If there is no such file.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"no such file or folder: {path}")
    if not path.is_dir() and path.suffix.lower() != ".zip":
        return parse_tracks(path.name, path.read_bytes())
    files = _files(path)
    tracks = []
    tables = [n for n in files if n.rsplit("/", 1)[-1] == "activities.csv"]
    wanted: set[str] | None = None
    if tables:
        root = tables[0].removesuffix("activities.csv")
        table = files[tables[0]]().decode("utf-8")
        listed = _export_runs(table, sports)
        wanted = None if listed is None else {root + name for name in listed}
    for name in sorted(files):
        if not is_track_file(name) or (wanted is not None and name not in wanted):
            continue
        try:
            tracks += parse_tracks(name, files[name]())
        except ValueError as error:
            if on_error is None:
                raise
            on_error(str(error))
    return tracks


def split_tracks(
    tracks: Iterable[Track], max_gap: float = 60.0, max_jump: float = 200.0
) -> list[Track]:
    """Return the tracks cut at pauses and jumps, see :meth:`Track.split`."""
    return [piece for t in tracks for piece in t.split(max_gap, max_jump)]
