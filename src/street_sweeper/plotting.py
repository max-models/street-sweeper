"""Matplotlib helpers that draw street networks and planned routes as maps.

Every kind of street is one line with gaps, so a map stays light as a web figure.
Matplotlib itself is not imported here: the functions draw on the axes they are given.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

import numpy as np

from street_sweeper.planner import Node, Route, Segment, StreetGraph

#: Colours of the planned routes, in order; they differ in lightness as well.
ROUTE_COLOURS = (
    "#d1495b",
    "#2e86ab",
    "#e09f3e",
    "#5a9367",
    "#7b4ea3",
    "#1b998b",
    "#b5651d",
    "#e377a2",
)

#: Colours of the streets: still to run, and done.
TODO, DONE = "#c9ced6", "#6b7480"


def _joined(lines: Iterable[np.ndarray]) -> np.ndarray:
    """Return lines as one array with a gap (nan) after each."""
    gap = np.full((1, 2), np.nan)
    parts = [part for line in lines for part in (line, gap)]
    return np.vstack(parts) if parts else np.empty((0, 2))


def _beside(line: np.ndarray, offset: float) -> np.ndarray:
    """Return a line moved ``offset`` metres to its right."""
    step = np.gradient(line, axis=0)
    step /= np.maximum(np.linalg.norm(step, axis=1), 1e-9)[:, None]
    return line + offset * np.column_stack([step[:, 1], -step[:, 0]])


def draw_streets(
    ax,
    graph: StreetGraph,
    covered: Iterable[Segment] = (),
    title: str = "",
    labels: tuple[str, str] = ("", ""),
) -> None:
    """Draw the streets as a map without axes, darker where they are done.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        Where to draw.
    graph : StreetGraph
        The street network.
    covered : iterable of tuple
        The segments that are done.
    title : str
        Title of the map.
    labels : tuple of str
        Legend entries of the streets still to run and of those done.
    """
    done = set(covered)
    for edges, colour, width, label in (
        ([e for e in graph.edges if e not in done], TODO, 2.2, labels[0]),
        ([e for e in graph.edges if e in done], DONE, 3.2, labels[1]),
    ):
        if edges:
            xy = _joined(graph.curve(*e) for e in edges)
            ax.plot(*xy.T, color=colour, lw=width, zorder=1, label=label or None)
    ax.set_aspect("equal")
    ax.set_axis_off()
    if title:
        ax.set_title(title)


def draw_route(
    ax,
    graph: StreetGraph,
    route: Route,
    colour: str,
    width: float = 2.5,
    label: str = "",
    arrows: float = 400.0,
    offset: float = 4.0,
) -> None:
    """Draw a route over the streets; a route that stays at its start draws nothing.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        Where to draw.
    graph : StreetGraph
        The street network.
    route : Route
        The route.
    colour : str
        Its colour.
    width : float
        Line width in points.
    label : str
        Its legend entry.
    arrows : float
        Metres between the arrows that show the direction; 0 for none.
    offset : float
        Metres to the right of the street, so both ways of a street show.
    """
    if len(route.nodes) < 2:
        return
    xy = np.vstack(
        [
            _beside(graph.curve(a, b), offset)
            for a, b in zip(route.nodes[:-1], route.nodes[1:], strict=True)
        ]
    )
    ax.plot(*xy.T, color=colour, lw=width, zorder=2, label=label or None)
    if arrows <= 0:
        return
    along = np.concatenate(
        [[0.0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    )
    heads = []
    for at in np.arange(arrows / 2, along[-1], arrows):
        k = min(int(np.searchsorted(along, at, side="right")), len(xy) - 1)
        step = xy[k] - xy[k - 1]
        size = float(np.linalg.norm(step))
        if size < 1.0:
            continue
        ahead = step / size
        side = np.array([-ahead[1], ahead[0]])
        tip = xy[k - 1] + (at - along[k - 1]) * ahead
        heads.append(
            np.array([tip - 22 * ahead + 12 * side, tip, tip - 22 * ahead - 12 * side])
        )
    if heads:
        ax.plot(*_joined(heads).T, color=colour, lw=width, zorder=3)


def draw_routes(ax, graph: StreetGraph, routes: Sequence[Route], **kwargs) -> None:
    """Draw several routes in the colours of :data:`ROUTE_COLOURS`, with a legend.

    The routes lie side by side where they share a street. Keyword arguments go to
    :func:`draw_route`.
    """
    for k, route in enumerate(routes):
        draw_route(
            ax,
            graph,
            route,
            ROUTE_COLOURS[k % len(ROUTE_COLOURS)],
            label=f"run {k + 1}: {route.length / 1000:.1f} km",
            offset=4.0 + 3.0 * (k % 4),
            **kwargs,
        )
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.03), ncols=3, frameon=False)


def draw_track(ax, xy: np.ndarray, colour: str = "#2e86ab", label: str = "") -> None:
    """Draw the fixes of a GPS track, in metres, as a thin line."""
    ax.plot(*xy.T, color=colour, lw=0.8, alpha=0.6, zorder=2, label=label or None)


def mark(ax, graph: StreetGraph, node: Node, text: str, marker: str = "o") -> None:
    """Mark an intersection with a labelled point."""
    x, y = graph.positions[node]
    ax.plot(x, y, marker, color="black", ms=9, zorder=4)
    ax.annotate(
        text,
        (x, y),
        textcoords="offset points",
        xytext=(8, 8),
        weight="bold",
        bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "none", "pad": 1.5},
        zorder=5,
    )


def attribution(ax) -> None:
    """Credit the OpenStreetMap contributors in the corner of a map."""
    ax.text(
        0.99,
        0.0,
        "Map data © OpenStreetMap contributors, ODbL",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=7,
        color="0.5",
    )
