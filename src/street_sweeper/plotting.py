"""Matplotlib helpers that draw street networks and planned routes.

Matplotlib is imported when a function is called; install it with the ``docs`` extra.
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np

from street_sweeper.planner import Node, Route, Segment, StreetGraph

#: Colours of the planned routes, in order.
ROUTE_COLOURS = ("#d1495b", "#2e86ab", "#edae49", "#6a994e", "#7b4ea3")


def draw_streets(
    ax, graph: StreetGraph, covered: Iterable[Segment] = (), title: str = ""
) -> None:
    """Draw the streets, dark for the ones in ``covered`` and light for the others."""
    done = set(covered)
    for edge in graph.edges:
        (x0, y0), (x1, y1) = (graph.positions[n] for n in edge)
        colour, width = ("0.35", 4) if edge in done else ("0.85", 3)
        ax.plot(
            [x0, x1], [y0, y1], color=colour, lw=width, zorder=1, solid_capstyle="round"
        )
    ax.set_aspect("equal")
    ax.set(xlabel="x (m)", ylabel="y (m)", title=title)


def draw_route(
    ax,
    graph: StreetGraph,
    route: Route,
    colour: str,
    width: float = 3.0,
    label: str = "",
) -> None:
    """Draw a route over the streets; a route that stays at its start draws nothing."""
    if len(route.nodes) < 2:
        return
    xy = np.vstack(
        [
            graph.curve(a, b)
            for a, b in zip(route.nodes[:-1], route.nodes[1:], strict=True)
        ]
    )
    ax.plot(
        xy[:, 0],
        xy[:, 1],
        color=colour,
        lw=width,
        alpha=0.85,
        zorder=2,
        label=label,
        solid_capstyle="round",
    )


def mark(ax, graph: StreetGraph, node: Node, text: str, marker: str = "o") -> None:
    """Mark an intersection with a labelled point."""
    x, y = graph.positions[node]
    ax.plot(x, y, marker, color="k", ms=11, zorder=4)
    ax.annotate(text, (x, y), textcoords="offset points", xytext=(8, 8), weight="bold")


def attribution(ax) -> None:
    """Credit the OpenStreetMap contributors in the corner of a map."""
    ax.text(
        0.99,
        0.01,
        "Map data (c) OpenStreetMap contributors, ODbL",
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        bbox={"facecolor": "white", "alpha": 0.7, "edgecolor": "none", "pad": 1.5},
        fontsize=7,
        color="0.4",
    )
