"""Street Sweeper: plan runs that cover new streets."""

from importlib.metadata import PackageNotFoundError, version

import scope_profiler as sp

from street_sweeper._profiling import PROFILE_TAGS

try:
    __version__ = version("street-sweeper")
except (
    PackageNotFoundError
):  # pragma: no cover; not installed, e.g. run from a source tree
    __version__ = "0.0.0+unknown"

# The decorated functions pick the tag up, so registering after the imports is in time.
sp.register_opt_in_tag(*PROFILE_TAGS)
