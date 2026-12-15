"""Matplotlib helpers."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from street_sweeper.planner import plan_route  # noqa: E402
from street_sweeper.plotting import draw_route, draw_streets, mark  # noqa: E402
from street_sweeper.synthetic import street_network  # noqa: E402


def test_draw_streets_and_route():
    graph = street_network(n=4, seed=1)
    route = plan_route(graph, (0, 0), (3, 3), 1200.0, iterations=5)
    fig, ax = plt.subplots()
    draw_streets(ax, graph, route.segments, title="t")
    draw_route(ax, graph, route, "red", label="r")
    mark(ax, graph, (0, 0), "start")
    assert len(ax.lines) == len(graph.edges) + 2
    plt.close(fig)
