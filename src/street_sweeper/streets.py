"""Streets by name: how much of each is done, and directions along a route.

The planner works on segments between intersections. A runner thinks in streets, so
:func:`street_progress` adds the segments of a street up, and :func:`directions` describes
a route as a list of turns with street names.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

from street_sweeper.planner import Node, Segment, StreetGraph, segment

#: Share of a street that must be run for the street to count as done.
DONE = 0.9

#: What a street without a name is called in directions.
UNNAMED = "the path"


@dataclass(frozen=True)
class Street:
    """How much of one street is done.

    Attributes:
        name: Name of the street.
        length: Length on the map in metres, both carriageways if it has two.
        run: Length that is run in metres.
        segments: The segments of the street.
    """

    name: str
    length: float
    run: float
    segments: frozenset[Segment]

    @property
    def share(self) -> float:
        """Share of the street that is run, from 0 to 1."""
        return self.run / self.length if self.length else 0.0

    @property
    def done(self) -> bool:
        """Whether the street counts as done: at least :data:`DONE` of it is run."""
        return self.share >= DONE


def street_progress(
    graph: StreetGraph, covered: Iterable[Segment] = ()
) -> list[Street]:
    """Return the progress on every named street of the map, in alphabetical order.

    Parameters
    ----------
    graph : StreetGraph
        The street network, with ``names``.
    covered : iterable of tuple
        The segments that are run.
    """
    done = set(covered)
    by_name: dict[str, list[Segment]] = {}
    for edge in graph.edges:
        if edge in graph.names:
            by_name.setdefault(graph.names[edge], []).append(edge)
    return [
        Street(
            name,
            graph.length(edges),
            graph.length(e for e in edges if e in done),
            frozenset(edges),
        )
        for name, edges in sorted(by_name.items())
    ]


@dataclass(frozen=True)
class Step:
    """One line of the directions of a route.

    Attributes:
        text: What to do, e.g. ``"Turn left onto Theresienstraße"``.
        at: Distance from the start in metres.
        length: Distance to the next step in metres.
        node: The intersection where it happens.
    """

    text: str
    at: float
    length: float
    node: Node


def _heading(line: np.ndarray) -> float:
    """Return the angle in which a line leaves its first point, over some metres."""
    step = np.linalg.norm(line - line[0], axis=1)
    k = int(np.argmax(step >= min(15.0, step.max())))
    dx, dy = line[k] - line[0]
    return math.atan2(dy, dx)


def _turn(angle: float) -> str:
    """Return the words for a turn of ``angle`` radians, positive to the left."""
    size, side = abs(math.degrees(angle)), "left" if angle > 0 else "right"
    if size < 30:
        return "Continue"
    if size < 60:
        return f"Bear {side}"
    if size < 135:
        return f"Turn {side}"
    return f"Turn sharp {side}"


def directions(
    graph: StreetGraph, nodes: Sequence[Node], ignore: float = 20.0
) -> list[Step]:
    """Return the directions along a route.

    A new step starts where the route turns, turns around or goes on to a street with
    another name.

    Parameters
    ----------
    graph : StreetGraph
        The street network, with ``names``.
    nodes : sequence
        The intersections of the route in order, e.g. ``route.nodes``.
    ignore : float
        Stretches shorter than this many metres get no step of their own, such as the
        few metres across a wide junction.
    """
    if len(nodes) < 2:
        return []
    # legs: name, start, length, first node, the lines at both ends, turned around before
    legs: list[dict] = []
    at = 0.0
    for a, b in zip(nodes[:-1], nodes[1:], strict=True):
        line = graph.curve(a, b)
        key = segment(a, b)
        name = graph.names.get(key, UNNAMED)
        around = bool(legs) and legs[-1]["last"] == (b, a)
        leg = legs[-1] if legs else None
        angle = 0.0
        if leg is not None and not around:
            angle = math.remainder(
                _heading(line) - (_heading(leg["line"][::-1]) + math.pi), 2 * math.pi
            )
        if leg is None or around or name != leg["name"] or abs(angle) >= math.pi / 4:
            leg = {"name": name, "at": at, "length": 0.0, "node": a, "around": around}
            leg["first"] = line
            legs.append(leg)
        leg["line"], leg["last"] = line, (a, b)
        leg["length"] += graph.lengths[key]
        at += graph.lengths[key]
    total = at

    kept: list[dict] = []
    for k, leg in enumerate(legs):
        after = legs[k + 1] if k + 1 < len(legs) else None
        short = leg["length"] < ignore and not leg["around"]
        if kept and short and after is not None and not after["around"]:
            continue
        kept.append(leg)

    steps: list[tuple[str, float, Node]] = []
    for k, leg in enumerate(kept):
        if k == 0:
            text = f"Start on {leg['name']}"
        elif leg["around"]:
            text = f"Turn around on {leg['name']}"
        else:
            back = _heading(kept[k - 1]["line"][::-1]) + math.pi
            turn = _turn(math.remainder(_heading(leg["first"]) - back, 2 * math.pi))
            same = leg["name"] == kept[k - 1]["name"]
            if same and turn == "Continue":
                continue
            text = f"{turn} {'to stay on' if same else 'onto'} {leg['name']}"
        steps.append((text, leg["at"], leg["node"]))
    ends = [at for _, at, _ in steps[1:]] + [total]
    return [
        Step(text, at, end - at, node)
        for (text, at, node), end in zip(steps, ends, strict=True)
    ]
