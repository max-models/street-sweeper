---
title: Map matching
description: Read GPX and FIT tracks and find the streets they followed.
---

The planner needs to know which streets you have already run. A GPS track is a list of
noisy points, so the streets it followed have to be found: map matching.

## Read tracks

`street_sweeper.tracks` reads GPX (1.0 and 1.1) and FIT activity files, one file or a
whole folder:

```python
from street_sweeper.osm import sample_streets
from street_sweeper.tracks import read_tracks, split_tracks

graph = sample_streets()
tracks = split_tracks(read_tracks("my_runs/"))  # cut at pauses and jumps
xy = [t.to_xy(graph.projection) for t in tracks]  # metres, like the network
```

A `Track` has `lat`, `lon` and, when the file has them, `time`. `split_tracks` cuts a
track where the recording paused (more than 60 s between fixes) or the position jumped
(more than 200 m).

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
least 80% of it. Fixes with no street nearby, or with no route between them, start a new
chain instead of forcing a match. Use `Matcher` directly to change the settings
(`sigma`, `radius`, `beta`, `min_fraction`) or to ask how many metres of each street are
covered.

## How good is it?

The example [Map matching](/street-sweeper/example-scripts/map-matching/) plans three
loops on the Munich map, makes noisy GPS fixes from them (a fix every 5 m, as a
phone gives) and compares the streets found with the streets the runs followed.

| Noise | Nearest point: right / found | Hidden Markov model: right / found | Nearest point: found / true | Hidden Markov model: found / true |
| --- | --- | --- | --- | --- |
| 5 m | 0.84 | 0.98 | 1.00 | 0.97 |
| 10 m | 0.78 | 0.92 | 1.00 | 0.96 |
| 15 m | 0.73 | 0.87 | 1.00 | 0.97 |

(Precision is the share of the streets found that the run followed; recall is the share
of the streets of the run that were found.) Nearest-point matching never misses a street,
but with 10 m of noise a fifth of what it marks as run was not run. The model gives up 3%
of recall for a precision about 14 points higher. Matching a run of 4 km takes about 0.2 s.

## Real tracks

The traces on OpenStreetMap are public, and `scripts/fetch_traces.py` downloads those
inside a bounding box as GPX:

```bash
python scripts/fetch_traces.py 48.145 11.564 48.152 11.574 traces/
```

On 2026-12-16 the public traces in the bundled Munich map were 158 tracks with 49,000
points: cyclists, walkers and a few runners, recorded with all kinds of phones. Cut at
gaps they are 4,200 short pieces. The hidden Markov model marks 367 streets (11.0 km of the
13.5 km of the map) as followed, nearest-point matching marks 446 (12.4 km). The 1.5 km
that only the nearest-point method marks are parallel and side streets next to a followed
street. The traces belong to their authors and are shared under the terms of
OpenStreetMap, so keep them out of the repository and publish matched street ids, not
tracks.
