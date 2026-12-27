---
title: Your runs
description: Load the runs you have done from files, a Strava archive or a Strava account.
---

The planner looks for streets that you have not run, so it needs the runs that you have. All
of this stays on your computer.

## Files

GPX, TCX and FIT files, also compressed (`.gz`), one by one or a whole folder:

```bash
uv run street-sweeper progress my_runs/ --map home.json
uv run street-sweeper plan --tracks my_runs/ --map home.json --distance 6
```

Files that cannot be read are named and skipped. In the web app, **Load tracks** takes the
same files, or start it with `street-sweeper serve --tracks my_runs/`.

## Strava archive

The simplest way to get a whole Strava history needs no login here:

1. On the Strava website, open **Settings**, **My Account**, **Download or Delete Your
   Account**, and request your archive.
2. Strava sends a link to a zip file by email.
3. Use the file as it is, without unpacking it:

```bash
uv run street-sweeper progress export_12345.zip --map home.json
```

Only runs are read from it, no rides or swims. The example
[From a Strava export](/street-sweeper/example-scripts/strava-export/) shows the same in Python.

## Strava account

To fetch new runs without a new archive, connect your account through the Strava API. Strava
asks everybody who does this to register an application first:

1. Create an application at <https://www.strava.com/settings/api>, with `localhost` as the
   **Authorization Callback Domain**.
2. Put its two values into the environment:

```bash
export STRAVA_CLIENT_ID=...
export STRAVA_CLIENT_SECRET=...
```

3. Log in, once, and download the runs that touch your map:

```bash
uv run street-sweeper strava login
uv run street-sweeper strava sync --map home.json
```

The runs are kept as GPX files in `~/.street-sweeper/runs`, and the next `sync` only fetches
new ones:

```bash
uv run street-sweeper plan --tracks ~/.street-sweeper/runs --map home.json --distance 6
```

If Strava's limit of requests is reached, `sync` stops and says so; run it again later and it
goes on. The login asks for `activity:read` only, so private activities are not fetched. It is
stored in `~/.street-sweeper/strava.json`, readable by you alone; `street-sweeper strava
logout` revokes and deletes it.

:::note
The login and the download are tested against a stand-in for Strava's servers, not yet
against a real account.
:::

## Privacy

GPS tracks show where you live. Nothing is uploaded: the web app runs on your own computer,
matches the files there, and the page only remembers which streets are done. The only
requests that leave are for map images and streets (OpenStreetMap) and, if you connect it,
Strava. Set `STREET_SWEEPER_HOME` to keep the data in another folder.
