"""Run the planning benchmark and print a table of gain, time and gap per method.

Usage: python scripts/benchmark.py [--exact] [--iterations N]
"""

import argparse

from street_sweeper.benchmark import grid_instances, run_benchmark
from street_sweeper.planner import METHODS


def main() -> None:
    """Run the benchmark on irregular grids."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=100)
    parser.add_argument("--no-exact", action="store_true", help="skip the exact solver")
    parser.add_argument(
        "--exact-time", type=float, default=60.0, help="seconds per instance"
    )
    args = parser.parse_args()
    methods = [m for m in METHODS if not (args.no_exact and m == "exact")]
    run_benchmark(
        grid_instances(), methods, args.iterations, args.exact_time, progress=print
    )


if __name__ == "__main__":
    main()
