"""Matplotlib helpers."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

from street_sweeper.planner import plan_loops, plan_route  # noqa: E402
from street_sweeper.plotting import (  # noqa: E402
    attribution,
    draw_route,
    draw_routes,
    draw_streets,
    draw_track,
    mark,
)
from street_sweeper.synthetic import street_network  # noqa: E402


@pytest.fixture
def ax():
    fig, ax = plt.subplots()
    yield ax
    plt.close(fig)


@pytest.fixture(scope="module")
def graph():
    return street_network(n=4, seed=1)


def test_streets_are_two_lines(ax, graph):
    route = plan_route(graph, (0, 0), (3, 3), 1200.0, iterations=5)
    draw_streets(ax, graph, route.segments, title="t", labels=("to run", "done"))
    todo, done = ax.lines
    assert [line.get_label() for line in ax.lines] == ["to run", "done"]
    # one gap per street
    assert np.isnan(done.get_xdata()).sum() == len(route.segments)
    assert np.isnan(todo.get_xdata()).sum() == len(graph.edges) - len(route.segments)


def test_a_map_without_done_streets_is_one_line(ax, graph):
    draw_streets(ax, graph)
    attribution(ax)
    assert len(ax.lines) == 1
    assert "OpenStreetMap" in ax.texts[0].get_text()


def test_route_with_arrows_and_mark(ax, graph):
    route = plan_route(graph, (0, 0), (3, 3), 1200.0, iterations=5)
    draw_route(ax, graph, route, "red", label="r", arrows=200.0)
    line, heads = ax.lines
    assert line.get_label() == "r"
    assert np.isnan(heads.get_xdata()).sum() == round(route.length / 200.0)
    # the route lies beside the street, not on it
    x, y = line.get_xdata()[0], line.get_ydata()[0]
    assert np.hypot(*(np.array([x, y]) - graph.positions[(0, 0)])) == pytest.approx(4.0)
    mark(ax, graph, (0, 0), "start")
    assert ax.texts[0].get_text() == "start"


def test_routes_in_colours(ax, graph):
    runs = plan_loops(graph, (0, 0), [900.0] * 2, rounds=0, iterations=2)
    draw_routes(ax, graph, runs, arrows=0.0)
    assert len(ax.lines) == 2
    assert len({line.get_color() for line in ax.lines}) == 2
    assert [t.get_text()[:5] for t in ax.get_legend().get_texts()] == ["run 1", "run 2"]


def test_an_empty_route_draws_nothing(ax, graph):
    route = plan_route(graph, (0, 0), (0, 0), 100.0, set(graph.edges))
    draw_route(ax, graph, route, "red")
    assert not ax.lines


def test_track(ax):
    draw_track(ax, np.zeros((5, 2)), label="run")
    assert ax.lines[0].get_label() == "run"
