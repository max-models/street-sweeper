import gzip
import struct
import zipfile

import numpy as np
import pytest

from street_sweeper.osm import LocalProjection
from street_sweeper.tracks import (
    Track,
    decode_polyline,
    parse_fit,
    parse_gpx,
    parse_tcx,
    parse_tracks,
    read_tracks,
    split_tracks,
)

GPX11 = """<?xml version="1.0"?>
<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">
  <wpt lat="1" lon="1"/>
  <trk><trkseg>
    <trkpt lat="48.1500" lon="11.5700"><time>2026-01-01T10:00:00Z</time></trkpt>
    <trkpt lat="48.1501" lon="11.5700"><time>2026-01-01T10:00:05Z</time></trkpt>
    <trkpt lat="48.1502" lon="11.5700"><time>2026-01-01T10:05:00Z</time></trkpt>
  </trkseg><trkseg><trkpt lat="48.2" lon="11.6"/></trkseg></trk>
</gpx>"""

GPX10 = """<gpx version="1.0" xmlns="http://www.topografix.com/GPX/1/0"><trk><trkseg>
<trkpt lat="48.15" lon="11.57"/><trkpt lat="48.16" lon="11.57"/></trkseg></trk></gpx>"""


def _fit(records, big=False, extra=b"", compressed=False):
    """Build a FIT file with ``record`` messages ``(lat, lon, time)`` in semicircles."""
    order = ">" if big else "<"
    body = b""
    # a message that must be skipped (number 21, one uint8 field)
    body += (
        bytes([0x41, 0, int(big)]) + struct.pack(order + "H", 21) + bytes([1, 0, 1, 2])
    )
    body += bytes([0x01, 7])
    # record definition with a developer field: lat, lon, timestamp
    fields = [(0, 4, 0x85), (1, 4, 0x85), (253, 4, 0x86)]
    body += bytes([0x62, 0, int(big)]) + struct.pack(order + "H", 20)
    body += bytes([len(fields)]) + b"".join(bytes(f) for f in fields)
    body += bytes([1, 0, 2, 0])  # one developer field of 2 bytes
    for lat, lon, t in records:
        body += bytes([0x02]) + struct.pack(order + "iiI", lat, lon, t) + b"\x00\x00"
    if compressed:
        # a definition without timestamp, then data with compressed headers
        body += bytes([0x43, 0, int(big)]) + struct.pack(order + "H", 20) + bytes([2])
        body += bytes([0, 4, 0x85, 1, 4, 0x85])
        last = records[-1][2]
        for k in (1, 2):
            offset = (last + k) & 0x1F
            body += bytes([0x80 | (3 << 5) | offset])
            body += struct.pack(order + "ii", records[-1][0] + 1000 * k, records[-1][1])
    body += extra
    header = bytes([12, 0x20]) + struct.pack("<HI", 100, len(body)) + b".FIT"
    return header + body + b"\x00\x00"


def _semi(deg):
    return round(deg * 2**31 / 180)


def test_gpx_versions():
    assert len(parse_gpx(GPX11)) == 1  # the one-point segment is dropped
    track = parse_gpx(GPX11)[0]
    assert len(track) == 3 and track.time is not None
    assert np.diff(track.time).tolist() == [5.0, 295.0]
    (plain,) = parse_gpx(GPX10)
    assert plain.time is None and len(plain) == 2


def test_split_and_length():
    track = parse_gpx(GPX11)[0]
    # 11 m in 295 s: the runner stood still, the run goes on
    assert [len(p) for p in track.split(max_gap=60)] == [3]
    pieces = track.split(max_gap=60, still=5.0)
    assert [len(p) for p in pieces] == [2]  # the gap cuts off a single fix
    assert split_tracks([track], max_gap=600)[0].length() == pytest.approx(
        22.2, abs=0.3
    )
    jump = parse_gpx(GPX10)[0]
    assert jump.split(max_jump=100) == []  # one 1.1 km jump leaves two single fixes
    assert Track(np.array([1.0]), np.array([1.0])).split() == []


def test_to_xy():
    projection = LocalProjection(48.15, 11.57)
    xy = parse_gpx(GPX10)[0].to_xy(projection)
    assert xy.shape == (2, 2) and xy[0] == pytest.approx([0, 0], abs=1e-6)
    assert xy[1, 1] == pytest.approx(1112, abs=2)


@pytest.mark.parametrize("big", [False, True])
def test_fit(big):
    records = [
        (_semi(48.15), _semi(11.57), 1_100_000_000),
        (_semi(48.1501), _semi(11.57), 1_100_000_005),
        (0x7FFFFFFF, 0x7FFFFFFF, 1_100_000_006),  # no position: skipped
        (_semi(48.1502), _semi(11.57), 1_100_000_010),
    ]
    (track,) = parse_fit(_fit(records, big=big))
    assert len(track) == 3
    assert track.lat[0] == pytest.approx(48.15, abs=1e-6)
    assert track.lon[2] == pytest.approx(11.57, abs=1e-6)
    assert np.diff(track.time).tolist() == [5.0, 5.0]
    assert track.time[0] == 1_100_000_000 + 631_065_600


def test_fit_compressed_timestamps():
    records = [
        (_semi(48.15), _semi(11.57), 1_100_000_026),
        (_semi(48.1501), _semi(11.57), 1_100_000_030),
    ]
    (track,) = parse_fit(_fit(records, compressed=True))
    assert len(track) == 4
    assert np.diff(track.time).tolist() == [4.0, 1.0, 1.0]


def test_fit_errors():
    with pytest.raises(ValueError, match="FIT"):
        parse_fit(b"not a fit file at all")
    assert parse_fit(_fit([(_semi(48.15), _semi(11.57), 1_100_000_000)])) == []


TCX = """
<?xml version="1.0"?><TrainingCenterDatabase xmlns="http://x"><Track>
<Trackpoint><Time>2026-01-01T10:00:00Z</Time><Position><LatitudeDegrees>48.15</LatitudeDegrees>
<LongitudeDegrees>11.57</LongitudeDegrees></Position></Trackpoint>
<Trackpoint><Time>2026-01-01T10:00:03Z</Time></Trackpoint>
<Trackpoint><Time>2026-01-01T10:00:05Z</Time><Position><LatitudeDegrees>48.16</LatitudeDegrees>
<LongitudeDegrees>11.57</LongitudeDegrees></Position></Trackpoint></Track><Track/>
</TrainingCenterDatabase>"""


def test_tcx():
    (track,) = parse_tcx(TCX)  # the point without a position is skipped
    assert track.lat.tolist() == [48.15, 48.16]
    assert np.diff(track.time).tolist() == [5.0]


def test_polyline():
    # the example of the format's description
    track = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    assert np.allclose(track.lat, [38.5, 40.7, 43.252])
    assert np.allclose(track.lon, [-120.2, -120.95, -126.453])
    assert len(decode_polyline("")) == 0
    for broken in ("_p~iF~ps|", "_p~iF", "é"):
        with pytest.raises(ValueError, match="polyline"):
            decode_polyline(broken)


def test_compressed_and_broken_files(monkeypatch):
    packed = gzip.compress(GPX10.encode())
    assert len(parse_tracks("Run.GPX.gz", packed)) == 1
    with pytest.raises(ValueError, match="not a valid"):
        parse_tracks("run.gpx.gz", b"nothing")
    with pytest.raises(ValueError, match="cut off"):
        parse_tracks("run.gpx.gz", packed[:40])
    with pytest.raises(ValueError, match="not a valid"):
        parse_tracks("run.fit", _fit([(1, 1, 1), (2, 2, 2)])[:40])
    with pytest.raises(ValueError, match=".gpx, .tcx or .fit"):
        parse_tracks("run.kml", b"")
    monkeypatch.setattr("street_sweeper.tracks.MAX_SIZE", 20)
    with pytest.raises(ValueError, match="not a valid"):
        parse_tracks("run.gpx.gz", packed)


def _folder(root):
    (root / "sub").mkdir(parents=True)
    (root / "a.gpx").write_text(GPX11)
    (root / "sub" / "b.GPX").write_text(GPX10)
    (root / "c.fit").write_bytes(
        _fit([(_semi(48.15), _semi(11.57), 1), (_semi(48.1501), _semi(11.57), 2)])
    )
    (root / "notes.txt").write_text("ignored")
    return root


def test_read_tracks(tmp_path):
    folder = _folder(tmp_path / "runs")
    assert len(read_tracks(folder)) == 3
    assert len(read_tracks(folder / "a.gpx")) == 1
    assert len(read_tracks(folder / "c.fit")) == 1
    with pytest.raises(ValueError, match="notes.txt"):
        read_tracks(folder / "notes.txt")
    with pytest.raises(FileNotFoundError, match="nowhere"):
        read_tracks(folder / "nowhere")
    (folder / "broken.gpx").write_text("<gpx")
    with pytest.raises(ValueError, match="broken.gpx"):
        read_tracks(folder)
    problems = []
    assert len(read_tracks(folder, on_error=problems.append)) == 3
    assert len(problems) == 1 and "broken.gpx" in problems[0]


@pytest.mark.parametrize("table", ["english", "other", None])
def test_strava_export(tmp_path, table):
    path = tmp_path / "export.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("export/activities/1.gpx.gz", gzip.compress(GPX10.encode()))
        archive.writestr("export/activities/2.tcx", TCX)
        archive.writestr("export/profile.jpg", b"")
        if table:
            kind, name = (
                ("Activity Type", "Filename")
                if table == "english"
                else ("Aktivitätsart", "Dateiname")
            )
            rows = f"Id,{kind},{name}\n1,Run,activities/1.gpx.gz\n"
            rows += "2,Ride,activities/2.tcx\n3,Run,\n"
            archive.writestr("export/activities.csv", "\ufeff" + rows)
    assert len(read_tracks(path)) == (1 if table == "english" else 2)
    assert len(read_tracks(path, sports=("Ride",))) == (1 if table == "english" else 2)


def test_not_an_archive(tmp_path):
    (tmp_path / "x.zip").write_text("no")
    with pytest.raises(ValueError, match="archive"):
        read_tracks(tmp_path / "x.zip")
