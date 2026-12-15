"""The scope-profiler tag of street_sweeper's profiling regions.

The regions are opt-in: :mod:`street_sweeper` registers the tag on import, so they
record nothing unless the application enables it, e.g. with
``scope_profiler.setup(enable_tags=["street_sweeper"])``.
"""

#: Tags of every street_sweeper region; the first is the opt-in tag.
PROFILE_TAGS = ("street_sweeper",)
