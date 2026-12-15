---
title: Design
description: Platform, architecture, routing and milestones of Street Sweeper.
---

This is the design of the app. Status: planning, nothing is implemented yet.

## Goal and scope

Street Sweeper plans five runs that together cover as many roads you have never run as possible, inside a chosen area of about one square kilometre.

- **Input:** your Strava history, plus a chosen area and a start point (usually home).
- **Output:** five routes, each exported as a GPX file, plus a map of covered and uncovered streets.
- **Users:** you and one friend, who is on Android. Each of you logs in with your own Strava account.
- **Out of scope for now:** live turn-by-turn guidance during the run, a native iPhone or Android app, and public sign-up.

## Platform: a web app

Build a Python backend with a browser front end, not a native app. The hard parts are data and routing, not the phone screen, and a web page opens the same way on an iPhone and an Android phone.

| Option | Fits two users on two platforms | Cost | Verdict |
| --- | --- | --- | --- |
| Web app (Python backend, browser map) | Yes, one codebase for iPhone and Android | Small hosting bill, possibly free | Chosen |
| Native iPhone app | No, shuts out the Android user | Apple developer fee, a second app for Android | Rejected |
| Local-only script | No, the friend cannot reach it | None | Use during development only |

Routes reach the watch or phone as GPX files, which already works for running. A native app only pays off for live turn-by-turn guidance, which is out of scope.

## Architecture and data flow

```text
Browser ──> Backend API ──> Strava API
              │ ├──────────> Map matcher (Valhalla or OSRM) ──> OpenStreetMap (OSMnx street graph)
              │ ├──────────> Route planner (clusters and loops) ──> GPX files, one per route
              └─┴──────────> Database (runs and coverage, per user)
```

The browser only talks to the backend. The backend pulls runs from Strava, asks the map matcher which roads they covered, stores the result, and hands the uncovered roads to the planner, which writes the GPX files.

## Strava integration and limits

The app imports runs through the Strava API using OAuth, one login per athlete.

1. The user clicks "Connect Strava" and approves read access to activities.
2. The backend stores the tokens and refreshes them when they expire.
3. It pulls every activity of type run, including its GPS polyline, and stores them per user.
4. After each new run, a re-sync adds it and the next plan updates.

Strava limits, from its [rate limits page](https://developers.strava.com/docs/rate-limits/) and [getting started page](https://developers.strava.com/docs/getting-started/) (checked 2026-12-15):

- A new app starts in "single player mode": only the owner's own Strava account can log in, so the friend cannot connect yet.
- Upgrading from the API settings dashboard raises the athlete capacity to 10, which covers two users. The pages do not say this step needs approval.
- Beyond 10 athletes the app must be submitted for review. This project does not need that.
- Default rate limits are 200 requests per 15 minutes and 2,000 per day (100 and 1,000 for reads). The upgrade doubles them. Exceeding a limit returns HTTP 429, so import history in batches and cache it.
- The pages say nothing on how long activity data may be stored; that is in the [API Agreement](https://www.strava.com/legal/api), not yet read. Storing only the list of covered streets, not raw tracks, keeps the exposure small.
- The app must handle athlete deauthorization (Strava requires a webhook for it) and should request only the `activity:read` scope; `activity:read_all` is needed only to include private activities.

## Map matching and coverage

GPS tracks are noisy, so each run is snapped onto OpenStreetMap roads before anything counts as covered.

1. Download the street network for the chosen area with OSMnx. Each road segment is an edge in a graph.
2. Decode each run's polyline and map-match it with Valhalla or OSRM, which returns the sequence of edges the run used.
3. Mark an edge as covered once any run has traversed it. Store the result per user.
4. Treat very short or ambiguous matches (for example a run that only clips a corner) as uncovered, with a minimum overlap threshold to tune.

The unrun edges, weighted by their length, are the prize the planner collects.

## Routing for five runs

Covering every road once is the Chinese Postman Problem. This version adds a limit per run and asks for as many new roads as possible, so it is a prize-collecting arc routing problem. It is hard to solve exactly, so use a heuristic.

1. **Cluster:** split the unrun edges into five groups by geography, so each run stays in one part of the area.
2. **Build a loop per cluster:** start and end at home. Visit the cluster's new edges and use already-run roads only to connect them.
3. **Respect the budget:** each run has a maximum distance, which you set. If a cluster is too big, move its farthest edges to another run.
4. **Improve:** swap edges between clusters and reorder visits to cut repeated roads. Google OR-Tools or a simple local search both fit.
5. **Score:** the objective is total length of new roads covered across the five runs, minus a small penalty for repeated distance.

A greedy version is enough for a first release. The edge weights and run limits stay inputs, so the solver can be swapped later without changing the rest.

## Outputs: GPX and map

The web page has two jobs: show what is covered, and hand over the five routes.

- **Map view:** covered streets in one colour, unrun streets in another, with the chosen area outlined.
- **Plan view:** the five routes as separate layers, each with its distance and the length of new road it adds.
- **Export:** one GPX file per route to download or open on a phone, ready to load onto a watch.
- **After each run:** re-sync from Strava, then the coverage and the remaining plan recompute.

## Hosting, users and privacy

Develop on a laptop, then host it so the friend can reach it. Strava login works against a local address during development, so no hosting is needed at first.

- **Hosting:** a free or cheap small plan on a service such as Render or Fly.io, or a small server. Two users need very little.
- **Accounts:** each person signs in with their own Strava account. Runs, coverage and routes are stored per user and never shown to the other.
- **Secrets:** keep the Strava client secret and tokens on the server, never in the browser.
- **Data:** GPS tracks show where you live, so store them only on the server, keep the database private, and let each user delete their data.

## Milestones and open questions

Build the data and routing first, run it locally, and add the web page and hosting last.

1. **Import:** authenticate with Strava and download your runs.
2. **Coverage:** map-match the runs and print which streets in the area are covered.
3. **Planner:** produce five routes from home and export them as GPX. Test one on a real run.
4. **Web page:** a map with covered streets and the five routes.
5. **Hosting and second user:** deploy, add the friend, and request the higher Strava athlete limit.

Open questions:

- [ ] Which square kilometre first, and where is the start point?
- [ ] What is the maximum distance of one run?
- [ ] Upgrade the Strava app from single player mode to 10 athletes in its API settings, and read the API Agreement on data storage.
- [ ] Should repeated roads count against a route, and how much?
- [ ] Does the watch import GPX files directly, or does it need a sync app?
