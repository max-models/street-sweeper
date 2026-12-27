"""The command line."""

import json
from unittest import mock

import pytest

from street_sweeper import main as module
from street_sweeper.gpx import route_to_gpx
from street_sweeper.main import main
from street_sweeper.osm import DATA, sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.strava import StravaError
from street_sweeper.tracks import parse_gpx


@pytest.fixture(scope="module")
def run_file(tmp_path_factory):
    """A run of 3 km in Munich, as a GPX file."""
    graph = sample_streets()
    home = graph.nearest_node((700.0, 600.0))
    route = plan_route(graph, home, home, 3000.0, method="greedy")
    path = tmp_path_factory.mktemp("runs") / "run.gpx"
    path.write_text(route_to_gpx(graph, route))
    return path


def test_command_required():
    with pytest.raises(SystemExit):
        main([])


def test_plan_loops(tmp_path, capsys, run_file):
    out = tmp_path / "routes"
    main(
        ["plan", "--distance", "3", "4", "--iterations", "5", "-o", str(out)]
        + ["--tracks", str(run_file), "--avoid-busy", "--directions"]
    )
    text = capsys.readouterr().out
    assert sorted(p.name for p in out.iterdir()) == ["run-1.gpx", "run-2.gpx"]
    (track,) = parse_gpx((out / "run-1.gpx").read_text())
    assert track.length() < 3010.0
    assert "0.00 km  Start on" in text and "streets run: 11% before" in text


def test_plan_one_route(tmp_path, capsys):
    home, stop = ["48.150", "11.565"], ["48.152", "11.572"]
    main(
        ["plan", "--home", *home, "--stop", *stop, "--iterations", "5"]
        + ["-o", str(tmp_path)]
    )
    assert len(list(tmp_path.iterdir())) == 1
    (track,) = parse_gpx((tmp_path / "run-1.gpx").read_text())
    assert track.lat[-1] == pytest.approx(48.152, abs=1e-3)


def test_plan_everything(tmp_path, capsys):
    main(
        ["plan", "--everything", "--distance", "12", "--map", str(DATA / "munich.json")]
        + ["-o", str(tmp_path)]
    )
    text = capsys.readouterr().out
    assert "every street in 3 runs (at least 3 are needed)" in text
    assert "100% after" in text
    main(["plan", "--everything", "--distance", "1", "-o", str(tmp_path)])
    assert "too far away" in capsys.readouterr().out


def test_no_empty_runs(tmp_path, capsys):
    main(["plan", "--distance", "0.2", "--runs", "2", "-o", str(tmp_path)])
    assert not list(tmp_path.iterdir())
    assert "no new streets within this distance" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("arguments", "text"),
    [
        (["--map", "atlantis"], "atlantis is no file"),
        (["--home", "0", "0"], "not on the map"),
        (["--everything", "--distance", "2", "3"], "takes one --distance"),
        (["--stop", "48.15", "11.57", "--distance", "2", "3"], "takes one --distance"),
        (["--tracks", "nowhere"], "no such file"),
        (["--distance", "0"], None),
    ],
)
def test_plan_errors(arguments, text, tmp_path):
    with pytest.raises(SystemExit) as error:
        main(["plan", "-o", str(tmp_path), *arguments])
    assert error.value.code == 2 if text is None else text in str(error.value)


def test_progress(capsys, run_file, tmp_path):
    main(["progress", str(run_file)])
    some = capsys.readouterr().out
    assert " of 45 streets done" in some
    (tmp_path / "broken.gpx").write_text("<gpx")
    main(["progress", str(run_file), str(tmp_path), "--all"])
    text = capsys.readouterr()
    assert len(text.out.splitlines()) == 46 > len(some.splitlines())
    assert "skipped broken.gpx" in text.err


def test_fetch(tmp_path, capsys, monkeypatch):
    asked = []

    def fetch(box, path, title, footpaths, progress):
        progress("asking a server")
        asked.append((box, title, footpaths))
        (tmp_path / "map.json").write_text((DATA / "munich.json").read_text())
        return tmp_path / "map.json"

    monkeypatch.setattr(module, "fetch_streets", fetch)
    main(["fetch", "map.json", "--around", "48", "11", "--radius", "500"])
    main(
        [
            "fetch",
            "map.json",
            "--box",
            "1",
            "2",
            "3",
            "4",
            "--title",
            "T",
            "--footpaths",
        ]
    )
    assert asked[0][0][0] == pytest.approx(48 - 500 / 111_195, abs=1e-6)
    assert asked[1] == ([1.0, 2.0, 3.0, 4.0], "T", True)
    assert "21.9 km of streets" in capsys.readouterr().out


class FakeStrava:
    """Notes what the command asks for."""

    connected = False
    calls = []

    @classmethod
    def from_environment(cls, store):
        cls.calls = [str(store)]
        return cls()

    def login(self, show, port):
        show("https://strava.example")
        self.calls.append(("login", port))

    def logout(self):
        self.calls.append("logout")

    def sync(self, folder, box, progress):
        progress("a run")
        self.calls.append((folder, box))
        return 1


def test_strava(monkeypatch, capsys, home, tmp_path):
    monkeypatch.setattr(module, "Strava", FakeStrava)
    monkeypatch.setattr(module.webbrowser, "open", lambda url: True)
    main(["strava", "login"])
    assert FakeStrava.calls == [str(home / "strava.json"), ("login", 8765)]
    main(["strava", "sync", "--map", "munich"])  # logs in first
    folder, box = FakeStrava.calls[-1]
    assert folder == home / "runs"
    assert box == pytest.approx([48.1445, 11.56, 48.1555, 11.579], abs=2e-3)
    main(["strava", "sync", "-o", str(tmp_path)])
    assert FakeStrava.calls[-1] == (tmp_path, None)
    main(["strava", "logout"])
    assert FakeStrava.calls[-1] == "logout"
    text = capsys.readouterr().out
    assert "https://strava.example" in text and "1 new runs" in text


def test_strava_error(monkeypatch):
    monkeypatch.setattr(FakeStrava, "logout", mock.Mock(side_effect=StravaError("no")))
    monkeypatch.setattr(module, "Strava", FakeStrava)
    with pytest.raises(SystemExit, match="street-sweeper: no"):
        main(["strava", "logout"])


def test_serve(home, tmp_path, run_file):
    data = json.loads((DATA / "munich.json").read_text())
    (home / "maps").mkdir()
    (home / "maps" / "area-1.json").write_text(json.dumps({**data, "title": "Mine"}))
    with mock.patch("uvicorn.run") as run:
        main(
            ["serve", "--port", "9999", "--tracks", str(run_file)]
            + ["--map", str(DATA / "venice.json")]
        )
    assert run.call_args.kwargs["port"] == 9999
    from fastapi.testclient import TestClient

    client = TestClient(run.call_args.args[0])
    maps = client.get("/api/maps").json()["maps"]
    assert [m["title"] for m in maps[:3]] == [
        "Venice, San Polo and San Marco",
        "Mine",
        "Munich, Maxvorstadt",
    ]
    assert client.get("/api/maps/area-1").json()["run"]


def test_serve_needs_the_web_extra(monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "uvicorn", None)
    with pytest.raises(SystemExit, match="uv add"):
        main(["serve"])


def test_home_folder(monkeypatch):
    monkeypatch.delenv("STREET_SWEEPER_HOME")
    assert module.home_folder().name == ".street-sweeper"
