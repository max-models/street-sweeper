"""Build the example script pages from Python scripts and their figures, as web figures."""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import re
import runpy
import shutil
import sys
import warnings
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1]

# The MDX escaping of the theme's notebook tool (installed with the npm packages)
sys.path.insert(0, str(DOCS / "node_modules" / "@max-models" / "maxpages" / "tools"))
from notebooks import sanitize_markdown  # noqa: E402

ROOT = DOCS.parent
SOURCES = ROOT / "examples"
# the "Scripts" group of the Examples section, next to the notebook pages in examples/
CONTENT = DOCS / "src" / "content" / "docs" / "example-scripts"
PUBLIC = DOCS / "public" / "example-scripts"
# site-root path of PUBLIC; the PlotlyFigure component adds the base path
URL = "/example-scripts"
# the scripts in the order of the sidebar; others follow by name
ORDER = [
    "route_a_to_b",
    "loops_from_home",
    "week_of_training",
    "cover_everything",
    "new_roads",
    "street_progress",
    "avoid_main_roads",
    "turn_by_turn",
    "strava_export",
    "cities",
    "map_matching",
    "distance_vs_coverage",
    "compare_methods",
    "time_vs_quality",
    "optimality_gap",
]
PLOTLY_FIGURE = (
    "import PlotlyFigure from '@max-models/maxpages/components/PlotlyFigure.astro';"
)


def fence(text: str, language: str) -> str:
    """Wrap a complete source or output without truncating it."""
    ticks = "```"
    while ticks in text:
        ticks += "`"
    return f"{ticks}{language}\n{text.rstrip()}\n{ticks}"


def figure_alt(fig, fallback: str) -> str:
    """A text alternative for a figure: its title, or the titles of its panels."""
    titles = [ax.get_title() for ax in fig.axes if ax.get_title()]
    panels = ", ".join(dict.fromkeys(titles))  # each once, in order
    return fig.get_suptitle() or (panels if len(titles) <= 6 else "") or fallback


def web_figure(fig, stem: Path, alt: str) -> list[str]:
    """Write a Matplotlib figure as a web figure ``<stem>.plotly.json`` with its posters.

    The figure is converted with plasma-plots (the same conversion as ``backend="plotly"``),
    so the page embeds it interactively in the site's colours; the posters (``<stem>.png`` and
    ``<stem>.dark.png``) are shown until it has loaded. Returns the attributes of the
    ``PlotlyFigure`` tag.
    """
    from plasma_plots.plotly_backend import save_posters
    from plasma_plots.plotting import PlotResult

    result = PlotResult(fig).to_plotly()
    for note in result.fig.layout.annotations:
        if note.font.color in ("black", "#000000", "rgb(0, 0, 0)", "rgba(0, 0, 0, 1)"):
            note.font.color = None  # the text colour of the page, light or dark
    result.save(f"{stem}.plotly.json", alt=alt)
    attributes = [f'src="{URL}/{stem.parent.name}/{stem.name}.plotly.json"']
    try:
        posters = save_posters(result.fig, stem)
    except Exception as error:  # noqa: BLE001  (kaleido or its browser missing)
        warnings.warn(f"{stem.name}: no posters written: {error}", stacklevel=2)
        posters = []
    for poster in posters:
        name = Path(poster).name
        attribute = "posterDark" if name.endswith(".dark.png") else "poster"
        attributes.append(f'{attribute}="{URL}/{stem.parent.name}/{name}"')
    attributes.append(f"alt={json.dumps(alt)}")
    return attributes


def build_example(source: Path, order: int) -> tuple[str, str]:
    """Run one script and publish its docstring, open figures, output and source."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    slug = re.sub(r"[^a-z0-9]+", "-", source.stem.lower()).strip("-")
    code = source.read_text()
    docstring = ast.get_docstring(ast.parse(code))
    if not docstring:
        raise ValueError(f"{source}: a module docstring is required")
    title, _, description = docstring.partition("\n")
    title = title.strip().rstrip(".")
    description = description.strip()
    summary = description.split("\n\n", 1)[0].replace("\n", " ") or title
    output = PUBLIC / slug
    shutil.rmtree(output, ignore_errors=True)
    output.mkdir(parents=True)
    plt.close("all")
    previous = Path.cwd()
    try:
        os.chdir(source.parent)
        with contextlib.redirect_stdout(io.StringIO()) as output_text:
            runpy.run_path(str(source), run_name="__main__")
    finally:
        os.chdir(previous)
    plots = []
    for index, number in enumerate(plt.get_fignums(), start=1):
        fig = plt.figure(number)
        alt = figure_alt(fig, f"Plot {index} of {title}")
        attributes = web_figure(fig, output / f"plot-{index}", alt)
        plots.append(f"<PlotlyFigure {' '.join(attributes)} />")
    plt.close("all")
    page = [
        "---",
        f"title: {json.dumps(title)}",
        f"description: {json.dumps(summary)}",
        "sidebar:",
        f"  order: {order}",
        "---",
        "",
        PLOTLY_FIGURE if plots else "",
        "",
        sanitize_markdown(description) if description else "",
        "",
        "\n\n".join(plots) if plots else "This example does not produce plots.",
        "",
    ]
    if printed := output_text.getvalue().strip():
        page += ["## Output", "", fence(printed, "text"), ""]
    page += [
        "## Python source",
        "",
        fence(code, "python"),
        "",
    ]
    CONTENT.mkdir(parents=True, exist_ok=True)
    (CONTENT / f"{slug}.mdx").write_text("\n".join(page))
    return title, summary


def main() -> None:
    """Regenerate all example script pages and assets."""
    import plasma_plots

    # the figures' formulas as LaTeX, typeset by the theme's PlotlyFigure (MathJax)
    plasma_plots.set_math("latex")
    shutil.rmtree(CONTENT, ignore_errors=True)
    shutil.rmtree(PUBLIC, ignore_errors=True)
    rank = {name: k for k, name in enumerate(ORDER)}
    examples = sorted(
        SOURCES.glob("*.py"), key=lambda p: (rank.get(p.stem, len(ORDER)), p.stem)
    )
    listing = []
    for order, source in enumerate(examples, start=1):
        title, summary = build_example(source, order)
        slug = re.sub(r"[^a-z0-9]+", "-", source.stem.lower()).strip("-")
        listing.append(
            f"- [{title}](/street-sweeper/example-scripts/{slug}/): {summary}"
        )
        print(f"[examples] {source} -> {CONTENT / slug}.mdx")
    CONTENT.mkdir(parents=True, exist_ok=True)
    (CONTENT / "index.md").write_text(
        "---\ntitle: Scripts\ndescription: Complete Python scripts and their plots.\n"
        "sidebar:\n  order: 0\n---\n\n"
        "Each page shows the figures of a script, what it prints, and its complete source. The figures are "
        "interactive.\n\n" + "\n".join(listing) + "\n"
    )


if __name__ == "__main__":
    main()
