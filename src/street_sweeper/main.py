"""Plan runs that cover the streets you have not run yet."""

from __future__ import annotations

import argparse
import os
import sys
import webbrowser
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import scope_profiler as sp

from street_sweeper._profiling import PROFILE_TAGS
from street_sweeper.gpx import route_to_gpx
from street_sweeper.matching import Matcher
from street_sweeper.osm import (
    SAMPLES,
    bbox_around,
    fetch_streets,
    load_streets,
    sample_streets,
)
from street_sweeper.planner import (
    Node,
    Segment,
    StreetGraph,
    plan_loops,
    plan_route,
    scaled_effort,
)
from street_sweeper.postman import cover_everything
from street_sweeper.strava import Strava, StravaError
from street_sweeper.streets import directions, street_progress
from street_sweeper.tracks import Track, read_tracks, split_tracks


def home_folder() -> Path:
    """Return the folder for maps, runs and the Strava login of this user.

    ``~/.street-sweeper``, or the environment variable ``STREET_SWEEPER_HOME``.
    """
    return Path(
        os.environ.get("STREET_SWEEPER_HOME") or Path.home() / ".street-sweeper"
    )


def _warn(text: str) -> None:
    print(f"skipped {text}", file=sys.stderr)


def _note(text: str) -> None:
    print(text, file=sys.stderr)


def _load_map(name: str) -> StreetGraph:
    """Return the map with the name of a sample, or in a file."""
    if name in SAMPLES:
        return sample_streets(name)
    if not Path(name).exists():
        raise ValueError(
            f"{name} is no file and none of the maps {', '.join(SAMPLES)}; "
            "download one with `street-sweeper fetch`"
        )
    return load_streets(name)


def _load_tracks(paths: Sequence[str]) -> list[Track]:
    """Return the runs in files, folders and Strava archives."""
    return [t for p in paths for t in read_tracks(p, on_error=_warn)]


def _covered(graph: StreetGraph, tracks: Sequence[Track]) -> set[Segment]:
    """Return the streets of a map that runs follow."""
    xy = [t.to_xy(graph.projection) for t in split_tracks(tracks)]
    return Matcher(graph).covered(xy)


def _place(graph: StreetGraph, at: Sequence[float] | None) -> Node:
    """Return the intersection at ``(lat, lon)``, by default the middle of the map."""
    corners = np.array([graph.positions[n] for n in graph.nodes])
    low, high = corners.min(axis=0), corners.max(axis=0)
    if at is None:
        return graph.nearest_node((low + high) / 2)
    xy = graph.projection.forward(at[0], at[1])
    if (xy < low - 500).any() or (xy > high + 500).any():
        raise ValueError(f"{at[0]}, {at[1]} is not on the map")
    return graph.nearest_node(xy)


def _fetch(args: argparse.Namespace) -> None:
    """Download the streets of an area."""
    box = args.box or bbox_around(args.around[0], args.around[1], args.radius)
    path = fetch_streets(box, args.output, args.title, args.footpaths, progress=_note)
    graph = load_streets(path)
    print(f"{path}: {graph.length(graph.edges) / 1000:.1f} km of streets")


def _plan(args: argparse.Namespace) -> None:
    """Plan runs, print them and write them as GPX files."""
    graph = _load_map(args.map)
    covered = _covered(graph, _load_tracks(args.tracks)) if args.tracks else set()
    home = _place(graph, args.home)
    metres = [1000 * d for d in args.distance]
    busy = dict.fromkeys(("primary", "secondary", "tertiary"), 0.1)
    settings = {
        "iterations": scaled_effort(graph, 300)
        if args.iterations is None
        else args.iterations,
        "weights": graph.weights(**busy) if args.avoid_busy else None,
    }
    if args.everything:
        if len(metres) > 1:
            raise ValueError("--everything takes one --distance")
        cover = cover_everything(graph, home, metres[0], covered)
        routes = cover.routes
        print(f"every street in {len(routes)} runs (at least {cover.bound} are needed)")
        if cover.unreachable:
            far = graph.length(cover.unreachable) / 1000
            print(f"{far:.1f} km of streets are too far away for this distance")
    elif args.stop:
        if len(metres) > 1:
            raise ValueError("--stop takes one --distance")
        stop = _place(graph, args.stop)
        routes = [plan_route(graph, home, stop, metres[0], covered, **settings)]
    else:
        budgets = metres * args.runs if len(metres) == 1 else metres
        routes = plan_loops(graph, home, budgets, covered, rounds=1, **settings)
        routes = [r for r in routes if r.gain > 0]
        if len(routes) < len(budgets):
            print("no new streets within this distance for more runs")
    args.output.mkdir(parents=True, exist_ok=True)
    for k, route in enumerate(routes, start=1):
        path = args.output / f"run-{k}.gpx"
        name = f"Run {k}: {route.length / 1000:.1f} km"
        path.write_text(route_to_gpx(graph, route, name, turns=True), encoding="utf-8")
        print(f"{name}, {route.gain / 1000:.1f} km of new streets -> {path}")
        if args.directions:
            for step in directions(graph, route.nodes):
                print(f"  {step.at / 1000:5.2f} km  {step.text}")
    before = graph.length(covered)
    after = before + sum(r.gain for r in routes)
    total = graph.length(graph.edges)
    print(f"streets run: {before / total:.0%} before, {after / total:.0%} after")


def _progress(args: argparse.Namespace) -> None:
    """Print how much of each street is run."""
    graph = _load_map(args.map)
    covered = _covered(graph, _load_tracks(args.tracks))
    streets = street_progress(graph, covered)
    for street in sorted(streets, key=lambda s: (-s.share, s.name)):
        if street.run or args.all:
            print(f"{street.share:4.0%}  {street.length / 1000:5.2f} km  {street.name}")
    done = sum(s.done for s in streets)
    run, total = graph.length(covered), graph.length(graph.edges)
    print(
        f"{done} of {len(streets)} streets done, "
        f"{run / 1000:.1f} of {total / 1000:.1f} km ({run / total:.0%})"
    )


def _strava(args: argparse.Namespace) -> None:
    """Log in to Strava, download runs, or log out."""
    strava = Strava.from_environment(home_folder() / "strava.json")
    if args.action == "logout":
        strava.logout()
        print("logged out")
        return
    if args.action == "login" or not strava.connected:

        def show(url: str) -> None:
            print(f"allow the access at\n{url}")
            webbrowser.open(url)

        strava.login(show, args.port)
        print("logged in")
    if args.action == "sync":
        folder = args.output or home_folder() / "runs"
        box = None
        if args.map:
            graph = _load_map(args.map)
            corners = np.array([graph.positions[n] for n in graph.nodes])
            low = graph.projection.inverse(corners.min(axis=0))
            high = graph.projection.inverse(corners.max(axis=0))
            box = [*low.tolist(), *high.tolist()]
        added = strava.sync(folder, box, print)
        print(f"{added} new runs in {folder}")


def _serve(args: argparse.Namespace) -> None:
    """Start the web app."""
    try:
        import uvicorn

        from street_sweeper.web import create_app, map_file, sample_maps
    except ImportError as error:
        raise ValueError(
            'the web app needs the "web" extra: uv add "street-sweeper[web]"'
        ) from error
    runs = _load_tracks(args.tracks)
    folder = home_folder() / "maps"
    maps = {f"file-{k}": map_file(p, runs) for k, p in enumerate(args.map, start=1)}
    for path in sorted(folder.glob("area-*.json")):
        maps[path.stem] = map_file(path, runs)
    maps.update(sample_maps(runs))
    print(f"open http://{args.host}:{args.port}")
    app = create_app(maps, folder, runs)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


def _kilometres(text: str) -> float:
    value = float(text)
    if not 0.2 <= value <= 100:
        raise argparse.ArgumentTypeError("a distance is 0.2 to 100 km")
    return value


def _parser() -> argparse.ArgumentParser:
    """Return the parser of the command line."""
    parser = argparse.ArgumentParser(prog="street-sweeper", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, run: Callable, text: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=text, description=text)
        command.set_defaults(run=run)
        return command

    maps = f"a map file, or one of {', '.join(SAMPLES)}"
    tracks = "a GPX, TCX or FIT file, a folder of them, or a Strava archive"

    serve = add("serve", _serve, "start the web app, an interactive map")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--map", action="append", default=[], help="a map file to add")
    serve.add_argument("--tracks", action="append", default=[], help=tracks)

    plan = add("plan", _plan, "plan runs and write them as GPX files")
    plan.add_argument("--map", default="munich", help=maps)
    plan.add_argument(
        "--home",
        nargs=2,
        type=float,
        metavar=("LAT", "LON"),
        help="where the runs start and end; the middle of the map by default",
    )
    plan.add_argument(
        "--stop",
        nargs=2,
        type=float,
        metavar=("LAT", "LON"),
        help="plan one run that ends here instead of at home",
    )
    plan.add_argument(
        "--distance",
        nargs="+",
        type=_kilometres,
        default=[5.0],
        metavar="KM",
        help="longest distance of a run; several plan one loop each",
    )
    plan.add_argument("--runs", type=int, default=3, help="number of loops")
    plan.add_argument(
        "--everything", action="store_true", help="as many loops as every street takes"
    )
    plan.add_argument("--tracks", action="append", default=[], help=tracks)
    plan.add_argument("--avoid-busy", action="store_true", help="prefer quiet streets")
    plan.add_argument("--directions", action="store_true", help="print the turns")
    plan.add_argument(
        "--iterations", type=int, help="search effort (300, fewer on a large map)"
    )
    plan.add_argument(
        "-o", "--output", type=Path, default=Path("routes"), help="folder for the files"
    )

    progress = add("progress", _progress, "show how much of each street is run")
    progress.add_argument("tracks", nargs="+", help=tracks)
    progress.add_argument("--map", default="munich", help=maps)
    progress.add_argument("--all", action="store_true", help="also streets never run")

    fetch = add("fetch", _fetch, "download the map of an area from OpenStreetMap")
    fetch.add_argument("output", help="the map file to write")
    area = fetch.add_mutually_exclusive_group(required=True)
    area.add_argument("--around", nargs=2, type=float, metavar=("LAT", "LON"))
    area.add_argument(
        "--box", nargs=4, type=float, metavar=("SOUTH", "WEST", "NORTH", "EAST")
    )
    fetch.add_argument("--radius", type=float, default=700.0, help="metres")
    fetch.add_argument("--title", default="", help="name of the map")
    fetch.add_argument(
        "--footpaths", action="store_true", help="count paths and steps as streets"
    )

    strava = add("strava", _strava, "download your runs from Strava")
    strava.add_argument("action", choices=("login", "sync", "logout"))
    strava.add_argument("--map", help="only runs that touch this map: " + maps)
    strava.add_argument("-o", "--output", type=Path, help="folder for the runs")
    strava.add_argument("--port", type=int, default=8765, help="port for the login")
    return parser


@sp.profile("street_sweeper.main", tags=PROFILE_TAGS)
def main(argv: list[str] | None = None) -> None:
    """Run the ``street-sweeper`` command."""
    args = _parser().parse_args(argv)
    try:
        args.run(args)
    except (ValueError, OSError, StravaError) as error:
        raise SystemExit(f"street-sweeper: {error}") from None
