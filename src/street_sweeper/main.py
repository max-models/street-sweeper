"""Main module of the python package."""

import scope_profiler as sp

from street_sweeper._profiling import PROFILE_TAGS


@sp.profile("street_sweeper.main", tags=PROFILE_TAGS)
def main() -> None:
    """Print a greeting; the entry point of the ``street-sweeper`` command."""
    print("Hello, world")
