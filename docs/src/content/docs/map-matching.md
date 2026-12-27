---
title: Map matching
description: How a noisy GPS track finds the streets it followed.
---

The planner needs to know which streets you have already run. A GPS track is a list of
noisy points, so the streets it followed have to be found: map matching.

## Read tracks

`read_tracks` reads GPX, TCX and FIT files, a folder of them, or a Strava archive (see
[Your runs](/street-sweeper/your-runs/)):

```python
from street_sweeper.osm import sample_streets
from street_sweeper.tracks import read_tracks, split_tracks

graph = sample_streets()
tracks = split_tracks(read_tracks("my_runs/"))
xy = [t.to_xy(graph.projection) for t in tracks]  # metres, like the network
```

A `Track` has `lat`, `lon` and, when the file has them, `time`. `split_tracks` cuts a track
where the position jumped by more than 200 m, or where there is no fix for more than 60 s and
the next one is more than 30 m away: nobody knows the way in between. A stop at a traffic
light is no cut.

## Match them

`match_tracks(graph, xy)` returns the streets that the tracks follow, ready to use as
`covered` in `plan_route` and `plan_loops`:

```python
from street_sweeper.matching import match_tracks

covered = match_tracks(graph, xy)
```

It is a hidden Markov model, as in the work of Newson and Krumm (2009). Every fix may
belong to any street within 50 m. The closer the street, the likelier (the error of the
GPS is taken as 10 m). Two fixes in a row must be joined by a route on the network, and
the likelier the more the length of that route matches the distance between the fixes. A
runner who passes the end of a side street does not turn into it, and a street running
parallel 20 m away is not picked just because it is near. The Viterbi algorithm finds the
most likely street for every fix. A street counts as run when the matched track follows at
least 80% of it, in one run or in several together. Fixes with no street nearby, or with no route between them, start a new
chain instead of forcing a match. Use `Matcher` directly to change the settings
(`sigma`, `radius`, `beta`, `min_fraction`) or to ask how many metres of each street are
covered.

## How good is it?

The example [Map matching](/street-sweeper/example-scripts/map-matching/) plans three loops on
the Munich map, makes noisy fixes from them (one every 5 m) and compares the streets found
with the streets the runs followed.

| Noise | Nearest point: right | Nearest point: found | Hidden Markov model: right | Hidden Markov model: found |
| --- | --- | --- | --- | --- |
| 3 m | 96% | 100% | 100% | 100% |
| 9 m | 94% | 100% | 100% | 99% |
| 15 m | 89% | 100% | 97% | 100% |

*Right* is the share of the marked streets that were run, *found* the share of the streets run
that are marked. The noise here is independent from fix to fix. A real watch drifts to one side
for a while, between high buildings above all, so expect a few wrong streets there.

Matching a run of 4 km takes about 0.1 s.

## Real tracks

The traces on OpenStreetMap are public, and `scripts/fetch_traces.py` downloads those inside
a bounding box as GPX:

```bash
uv run python scripts/fetch_traces.py 48.1445 11.560 48.1555 11.579 traces/
```

On 2026-12-27 the first 25,000 public points in the Munich map were 51 tracks of cyclists,
walkers and a few runners, recorded with all kinds of phones. Both methods mark about half of
the map: the model 108 segments (10.3 km), nearest-point matching 115 (10.2 km). There is no
truth to compare with here. The traces belong to their authors, so keep them out of the
repository.
