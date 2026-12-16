import numpy as np
import pytest

from street_sweeper.matching import Matcher, match_tracks
from street_sweeper.osm import sample_streets
from street_sweeper.planner import covered_segments, plan_loops
from street_sweeper.synthetic import track_along


@pytest.fixture(scope="module")
def graph():
    return sample_streets()


@pytest.fixture(scope="module")
def runs(graph):
    home = graph.nodes[len(graph.nodes) // 2]
    return plan_loops(
        graph, home, 3, 4000, set(), rounds=1, iterations=20, method="greedy"
    )


def _points(graph, route):
    return np.vstack(
        [
            graph.curve(a, b)[:-1]
            for a, b in zip(route.nodes[:-1], route.nodes[1:], strict=True)
        ]
    )


def _score(graph, found, truth):
    hit = graph.length(found & truth)
    return hit / max(graph.length(found), 1.0), hit / graph.length(truth)


def test_matches_a_noisy_run(graph, runs):
    rng = np.random.default_rng(3)
    for route in runs:
        track = track_along(_points(graph, route), 5.0, 8.0, rng)
        precision, recall = _score(graph, match_tracks(graph, [track]), route.segments)
        assert precision > 0.85 and recall > 0.9
        nearest = _score(graph, covered_segments(graph, [track]), route.segments)
        assert precision > nearest[0]


def test_no_noise_is_exact(graph, runs):
    route = runs[0]
    track = track_along(_points(graph, route), 5.0, 0.0)
    precision, recall = _score(graph, match_tracks(graph, [track]), route.segments)
    assert precision > 0.97 and recall > 0.93


def test_covered_length_adds_runs(graph, runs):
    matcher = Matcher(graph)
    tracks = [track_along(_points(graph, r), 5.0, 3.0) for r in runs]
    one = matcher.covered_length(tracks[:1])
    both = matcher.covered_length(tracks[:2])
    assert sum(both.values()) >= sum(one.values())
    assert all(both[k] <= graph.elen[k] + 1e-6 for k in both)


def test_far_fixes_break_the_chain(graph, runs):
    matcher = Matcher(graph)
    track = track_along(_points(graph, runs[0]), 5.0, 2.0)
    far = track.copy()
    far[len(far) // 2 : len(far) // 2 + 5] += 5000.0
    chains = matcher.match(far)
    assert len(chains) == 2
    assert matcher.match(np.full((4, 2), 1e5)) == []


def test_impossible_route_breaks_the_chain(graph, runs):
    matcher = Matcher(graph, max_detour=0.0, min_step=0.0)
    track = track_along(_points(graph, runs[0]), 5.0, 6.0)
    assert len(matcher.match(track)) > 1


def test_standing_still_adds_nothing(graph, runs):
    matcher = Matcher(graph)
    track = track_along(_points(graph, runs[0]), 5.0, 0.0)
    pause = np.vstack([track[:40], np.repeat(track[40:41], 30, axis=0), track[40:]])
    assert matcher.covered([pause]) == matcher.covered([track])


def test_same_street_and_junction_routes(graph):
    matcher = Matcher(graph)
    k = int(np.argmax(graph.elen))
    a, b = matcher.candidates(graph.curve(*graph.edges[k])[3])[0], None
    b = matcher.candidates(graph.curve(*graph.edges[k])[-3])[0]
    assert a.edge == b.edge
    length = matcher.route_lengths([a], [b])[0, 0]
    assert length == pytest.approx(abs(a.offset - b.offset))
