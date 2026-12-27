"""Turn a set of streets into a route that is pleasant to run.

The planner decides which streets a route uses and how often. The order in which they are
run is still free: any walk that uses the same streets the same number of times is as long
and covers as much. :func:`tidy` drops streets that a walk repeats for nothing, and
:func:`smooth` picks the order with the fewest and gentlest turns, so a route goes straight
on where it can and turns around only at dead ends.

A walk is a list of node indices. In between it is a bag of street *ends*: street ``k`` has
the ends ``2k`` and ``2k + 1``, and pairing the ends at every intersection makes closed
circuits, which are then joined into one.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from street_sweeper.planner import StreetGraph

#: Cost of turning around; a right angle costs 1 and going straight on nothing.
U_TURN = 5.0

#: Largest number of street ends at an intersection that are paired optimally.
_EXACT_ENDS = 8


def _headings(graph: StreetGraph, arcs: Sequence[tuple[int, int]]) -> np.ndarray:
    """Return the compass angle of each street end, seen from its intersection."""
    out = np.zeros(2 * len(arcs))
    for k, (a, b) in enumerate(arcs):
        if a < 0 or b < 0 or a == b:
            continue
        curve = graph.curve(graph.nodes[a], graph.nodes[b])
        for end, line in ((2 * k, curve), (2 * k + 1, curve[::-1])):
            # look some metres ahead: the first bend of a street says little
            step = np.linalg.norm(line - line[0], axis=1)
            j = int(np.argmax(step >= min(15.0, step.max())))
            dx, dy = line[j] - line[0]
            out[end] = math.atan2(dy, dx)
    return out


def turn_cost(arrive: float, leave: float) -> float:
    """Return the cost of a turn between two streets, by their angles at the corner.

    Both angles point away from the corner. Straight on costs 0, a right angle 1 and
    turning around :data:`U_TURN`.
    """
    # 0 when straight on, pi when turning around
    turn = math.pi - abs(math.remainder(arrive - leave, 2 * math.pi))
    quarter = turn / (math.pi / 2)
    if quarter <= 1:
        return quarter * quarter
    return 1 + (U_TURN - 1) * (quarter - 1) ** 2


def _pair(ends: list[int], cost) -> list[tuple[int, int]]:
    """Pair up street ends at the lowest total cost (greedily when there are many)."""
    if len(ends) > _EXACT_ENDS:
        options = sorted(
            (cost(a, b), a, b) for i, a in enumerate(ends) for b in ends[i + 1 :]
        )
        used: set[int] = set()
        pairs = []
        for _, a, b in options:
            if a not in used and b not in used:
                used |= {a, b}
                pairs.append((a, b))
        return pairs

    def best(rest: tuple[int, ...]) -> tuple[float, list[tuple[int, int]]]:
        if not rest:
            return 0.0, []
        a, others = rest[0], rest[1:]
        found = (math.inf, [])
        for i, b in enumerate(others):
            value, pairs = best(others[:i] + others[i + 1 :])
            value += cost(a, b)
            if value < found[0]:
                found = (value, [(a, b), *pairs])
        return found

    return best(tuple(ends))[1]


def order_arcs(
    graph: StreetGraph,
    arcs: Sequence[tuple[int, int]],
    rng: np.random.Generator | None = None,
    noise: float = 0.0,
) -> list[int]:
    """Return a closed walk through all ``arcs`` with few and gentle turns.

    Parameters
    ----------
    graph : StreetGraph
        The street network, for the angles of the streets.
    arcs : sequence of tuple
        Pairs of node indices, one per time a street is run. They must hang together
        and meet every node an even number of times. A pair that is not a street is a
        jump, whose turns are free.
    rng, noise
        Vary the cost of each turn at random by up to ``noise``, for other walks.

    Returns:
        The ends in walking order: ``2k`` when arc ``k`` is run from its first node to
        its second, ``2k + 1`` when it is run back.
    """
    heading = _headings(graph, arcs)
    street = [graph.edge_id.get((a, b)) for a, b in arcs]
    at: dict[int, list[int]] = defaultdict(list)
    for k, (a, b) in enumerate(arcs):
        at[a].append(2 * k)
        at[b].append(2 * k + 1)

    def cost(a: int, b: int) -> float:
        if street[a // 2] is None or street[b // 2] is None:
            value = 0.0
        elif street[a // 2] == street[b // 2]:
            value = U_TURN
        else:
            value = turn_cost(heading[a], heading[b])
        if rng is not None and noise > 0:
            value += noise * rng.random()
        return value

    mate: dict[int, int] = {}
    for ends in at.values():
        for a, b in _pair(ends, cost):
            mate[a], mate[b] = b, a

    # label the circuits: from an end cross the street, then take the paired end
    circuit = [-1] * (2 * len(arcs))
    circuits = 0
    for first in range(2 * len(arcs)):
        if circuit[first] >= 0:
            continue
        end = first
        while circuit[end] < 0:
            circuit[end] = circuit[end ^ 1] = circuits
            end = mate[end ^ 1]
        circuits += 1

    # join circuits that meet at an intersection, cheapest detour first
    root = list(range(circuits))

    def find(c: int) -> int:
        while root[c] != c:
            root[c] = root[root[c]]
            c = root[c]
        return c

    while circuits > 1:
        best = None
        for ends in at.values():
            if len({find(circuit[e]) for e in ends}) < 2:
                continue
            pairs = [(e, mate[e]) for e in ends if e < mate[e]]
            for i, (a, b) in enumerate(pairs):
                for c, d in pairs[i + 1 :]:
                    if find(circuit[a]) == find(circuit[c]):
                        continue
                    old = cost(a, b) + cost(c, d)
                    for x, y in (((a, c), (b, d)), ((a, d), (b, c))):
                        extra = cost(*x) + cost(*y) - old
                        if best is None or extra < best[0]:
                            best = (extra, x, y)
        if best is None:
            raise ValueError("the streets of a walk must hang together")
        _, x, y = best
        for a, b in (x, y):
            mate[a], mate[b] = b, a
        root[find(circuit[x[0]])] = find(circuit[x[1]])
        circuits -= 1

    walk, end = [], 0
    for _ in arcs:
        walk.append(end)
        end = mate[end ^ 1]
    return walk


def drop_repeats(
    graph: StreetGraph,
    count: Counter[int],
    keep: np.ndarray,
    through: Iterable[int],
) -> None:
    """Take streets that are run twice for nothing out of a walk.

    Parameters
    ----------
    graph : StreetGraph
        The street network.
    count : collections.Counter
        How often each segment is run; changed in place.
    keep : numpy.ndarray
        Whether a segment must stay in the walk, per segment of the graph.
    through : iterable of int
        Nodes the walk must still visit: its start and end.
    """
    through = set(through)
    for k in [k for k, n in count.items() if n > 2]:
        count[k] = 2 - count[k] % 2
    # what is run once, or needed, joins up the walk; a repeat stays only if it links
    # parts that nothing shorter does (a minimum spanning tree)
    root: dict[int, int] = {}

    def find(n: int) -> int:
        while root.setdefault(n, n) != n:
            root[n] = root[root[n]]
            n = root[n]
        return n

    beside: dict[int, set[int]] = defaultdict(set)
    spare = []
    for k, n in count.items():
        a, b = graph.ends[k].tolist()
        if n == 2 and not keep[k]:
            spare.append((float(graph.elen[k]), k, a, b))
        elif n:
            root[find(a)] = find(b)
            beside[a].add(k)
            beside[b].add(k)
    links = {}
    for _, k, a, b in sorted(spare):
        if find(a) == find(b):
            count[k] = 0
        else:
            root[find(a)] = find(b)
            links[k] = (a, b)
            beside[a].add(k)
            beside[b].add(k)
    # links that lead nowhere go, from the tip of a dead end backwards
    tips = [n for n in beside if len(beside[n]) == 1 and n not in through]
    while tips:
        tip = tips.pop()
        if not beside[tip]:
            continue
        (k,) = beside[tip]
        if k not in links:
            continue
        count[k] = 0
        for node in links.pop(k):
            beside[node].discard(k)
            if len(beside[node]) == 1 and node not in through:
                tips.append(node)


def tidy(graph: StreetGraph, walk: Sequence[int], keep: np.ndarray) -> list[int]:
    """Return a walk with the same ends that runs the streets of ``keep`` it had.

    Streets that the walk repeats for nothing are left out, and the rest is put in the
    order with the fewest turns. The walk is never longer than before.

    Parameters
    ----------
    graph : StreetGraph
        The street network.
    walk : sequence of int
        Node indices of the route.
    keep : numpy.ndarray
        Whether the walk is there for a segment, per segment of the graph.
    """
    if len(walk) < 3:
        return list(walk)
    s, t = walk[0], walk[-1]
    count = Counter(
        graph.edge_id[pair] for pair in zip(walk[:-1], walk[1:], strict=True)
    )
    drop_repeats(graph, count, keep, (s, t))
    arcs: list[tuple[int, int]] = []
    for k, n in sorted(count.items()):
        arcs += [tuple(graph.ends[k].tolist())] * n
    if not arcs:
        return [s]
    # two jumps, from the end to the outside and back to the start, close the walk;
    # it starts with the jump into s and ends with the jump out of t
    path = order_arcs(graph, [(-1, s), (t, -1), *arcs])[1:-1]
    nodes = [s]
    for end in path:
        a, b = arcs[end // 2 - 2]
        nodes.append(b if end % 2 == 0 else a)
    return nodes


def count_turns(graph: StreetGraph, walk: Sequence[int]) -> tuple[int, int]:
    """Return how many turns a walk takes, and how many of them turn around.

    A bend of more than 45 degrees at an intersection is a turn; turning around is
    going back on the same street.
    """
    arcs = list(zip(walk[:-1], walk[1:], strict=True))
    heading = _headings(graph, arcs)
    turns = around = 0
    for k in range(len(arcs) - 1):
        if arcs[k] == arcs[k + 1][::-1]:
            around += 1
            turns += 1
            continue
        angle = abs(
            math.remainder(heading[2 * k + 1] - heading[2 * k + 2], 2 * math.pi)
        )
        turns += math.pi - angle > math.pi / 4
    return turns, around
