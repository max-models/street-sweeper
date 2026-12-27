"""Download your runs from Strava.

:class:`Strava` logs in with OAuth and :meth:`Strava.sync` writes every run that touches a
map as a GPX file into a folder, which the rest of the package reads like any other folder
of tracks. A run that is in the folder already is not downloaded again.

You need an API application of your own (free, at https://www.strava.com/settings/api, with
``localhost`` as its callback domain); its client id and secret come from the environment
variables ``STRAVA_CLIENT_ID`` and ``STRAVA_CLIENT_SECRET``. The tokens are stored in a file
that only you can read. Without an application, ask Strava for the archive of your data and
give it to :func:`street_sweeper.tracks.read_tracks`.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import numpy as np

from street_sweeper.gpx import track_to_gpx
from street_sweeper.tracks import RUNS, Track, decode_polyline

SITE = "https://www.strava.com"

#: Sends a request: method, address, form fields and headers in, status and body out.
Send = Callable[
    [str, str, Mapping[str, str] | None, Mapping[str, str]], tuple[int, bytes]
]


class StravaError(RuntimeError):
    """Strava refused a request."""


class RateLimit(StravaError):
    """The limit of requests is used up; it is reset every 15 minutes and every day."""


def _send(
    method: str,
    url: str,
    form: Mapping[str, str] | None,
    headers: Mapping[str, str],
) -> tuple[int, bytes]:
    """Send a request with the standard library."""
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    request = urllib.request.Request(url, data, dict(headers), method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def _touches(track: Track, bbox: Sequence[float], margin: float = 0.002) -> bool:
    """Return whether a track comes into a box, or within about 200 m of it."""
    south, west, north, east = bbox
    inside = (
        (track.lat >= south - margin)
        & (track.lat <= north + margin)
        & (track.lon >= west - margin)
        & (track.lon <= east + margin)
    )
    return bool(inside.any())


class Strava:
    """A connection to the Strava account of one athlete.

    Parameters
    ----------
    client_id, client_secret : str
        The API application.
    store : str or pathlib.Path
        The file that keeps the tokens.
    send : callable
        Sends the requests; for tests.
    """

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        store: str | Path,
        send: Send = _send,
    ) -> None:
        """Read the stored tokens, if there are any."""
        self.client_id, self.client_secret = client_id, client_secret
        self.store = Path(store)
        self._send = send
        self.tokens: dict[str, Any] = {}
        if self.store.exists():
            self.tokens = json.loads(self.store.read_text())

    @classmethod
    def from_environment(cls, store: str | Path, send: Send = _send) -> Strava:
        """Return the connection for the application named in the environment.

        Raises:
            StravaError: If ``STRAVA_CLIENT_ID`` or ``STRAVA_CLIENT_SECRET`` is not set.
        """
        names = ("STRAVA_CLIENT_ID", "STRAVA_CLIENT_SECRET")
        missing = [n for n in names if not os.environ.get(n)]
        if missing:
            raise StravaError(
                f"set {' and '.join(missing)}: create an API application at "
                f"{SITE}/settings/api"
            )
        return cls(os.environ[names[0]], os.environ[names[1]], store, send)

    @property
    def connected(self) -> bool:
        """Whether there are tokens of an athlete."""
        return "refresh_token" in self.tokens

    def login_url(self, redirect: str, state: str) -> str:
        """Return the page on which the athlete allows reading the activities."""
        query = {
            "client_id": self.client_id,
            "redirect_uri": redirect,
            "response_type": "code",
            "approval_prompt": "auto",
            "scope": "activity:read",
            "state": state,
        }
        return f"{SITE}/oauth/authorize?{urllib.parse.urlencode(query)}"

    def _token(self, **fields: str) -> None:
        """Ask for tokens and store them."""
        form = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            **fields,
        }
        status, body = self._send("POST", f"{SITE}/oauth/token", form, {})
        if status != 200:
            raise StravaError(f"Strava refused the login (HTTP {status})")
        answer = json.loads(body)
        self.tokens = {
            k: answer[k] for k in ("access_token", "refresh_token", "expires_at")
        }
        self.store.parent.mkdir(parents=True, exist_ok=True)
        # the file is private from the start, not only after it is written
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        with os.fdopen(os.open(self.store, flags, 0o600), "w") as file:
            json.dump(self.tokens, file)

    def exchange(self, code: str) -> None:
        """Finish the login with the code that Strava sent back."""
        self._token(grant_type="authorization_code", code=code)

    def login(
        self, show: Callable[[str], Any], port: int = 8765, timeout: float = 300.0
    ) -> None:
        """Log in through the browser: show Strava's page and wait for its answer.

        Parameters
        ----------
        show : callable
            Opens or prints the address it is given.
        port : int
            Port on this computer that receives the answer.
        timeout : float
            Seconds to wait for the athlete.

        Raises:
            StravaError: If access was refused or no answer came in time.
        """
        state = secrets.token_urlsafe(16)
        answer: dict[str, str] = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                fields = {k: v[0] for k, v in query.items()}
                known = fields.get("state") == state
                if known:
                    answer.update(fields)
                self.send_response(200 if known else 400)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                text = "You can close this page." if known else "Unknown request."
                self.wfile.write(text.encode())

            def log_message(self, format: str, *args: Any) -> None:
                """Keep quiet: the address holds the login code."""

        with HTTPServer(("127.0.0.1", port), Handler) as server:
            server.timeout = 1.0
            show(self.login_url(f"http://localhost:{server.server_port}/", state))
            end = time.monotonic() + timeout
            while not answer and time.monotonic() < end:
                server.handle_request()
        if not answer:
            raise StravaError("no answer from Strava in time")
        if "code" not in answer:
            raise StravaError("access was not allowed")
        if "activity:read" not in answer.get("scope", ""):
            raise StravaError("allow the app to see your activities to go on")
        self.exchange(answer["code"])

    def logout(self) -> None:
        """Withdraw the access and forget the tokens."""
        if self.connected:
            pair = f"{self.client_id}:{self.client_secret}".encode()
            headers = {"Authorization": "Basic " + base64.b64encode(pair).decode()}
            form = {"token": self.tokens["refresh_token"]}
            status, _ = self._send("POST", f"{SITE}/oauth/revoke", form, headers)
            if status != 200:
                raise StravaError(f"Strava did not withdraw the access (HTTP {status})")
        self.tokens = {}
        self.store.unlink(missing_ok=True)

    def get(self, path: str, **query: Any) -> Any:
        """Return the answer of the API to a GET request, renewing the token if needed."""
        if not self.connected:
            raise StravaError("not connected: log in first")
        if self.tokens["expires_at"] < time.time() + 60:
            self._token(
                grant_type="refresh_token", refresh_token=self.tokens["refresh_token"]
            )
        url = f"{SITE}/api/v3/{path}?{urllib.parse.urlencode(query)}"
        headers = {"Authorization": f"Bearer {self.tokens['access_token']}"}
        status, body = self._send("GET", url, None, headers)
        if status == 429:
            raise RateLimit("the request limit is used up; go on in 15 minutes")
        if status == 401:
            raise StravaError("the access was withdrawn: log in again")
        if status != 200:
            raise StravaError(f"Strava answered {path} with HTTP {status}")
        return json.loads(body)

    def runs(self, sports: Sequence[str] = RUNS) -> list[dict]:
        """Return the summaries of all activities of the given sports, newest first."""
        # the export writes "Trail Run", the API "TrailRun"
        kinds = {s.replace(" ", "") for s in sports}
        found, page = [], 1
        while True:
            batch = self.get("athlete/activities", per_page=200, page=page)
            if not batch:
                return found
            found += [a for a in batch if a.get("sport_type", a.get("type")) in kinds]
            page += 1

    def track(self, activity: dict) -> Track | None:
        """Return the recorded fixes of an activity, ``None`` if it has no positions."""
        streams = self.get(
            f"activities/{activity['id']}/streams",
            keys="latlng,time",
            key_by_type="true",
        )
        points = streams.get("latlng", {}).get("data") or []
        if len(points) < 2:
            return None
        lat, lon = np.array(points, dtype=float).T
        seconds = streams.get("time", {}).get("data")
        start = activity.get("start_date")
        if not seconds or not start:
            return Track(lat, lon)
        begin = datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp()
        return Track(lat, lon, begin + np.array(seconds, dtype=float))

    def sync(
        self,
        folder: str | Path,
        bbox: Sequence[float] | None = None,
        progress: Callable[[str], Any] = lambda text: None,
    ) -> int:
        """Write the runs that are not in ``folder`` yet as GPX files, and count them.

        Parameters
        ----------
        folder : str or pathlib.Path
            Where the files go, one ``strava-<id>.gpx`` per run.
        bbox : sequence of float, optional
            ``(south, west, north, east)``: skip the runs that stay out of this box.
            It saves requests: Strava allows 100 every 15 minutes.
        progress : callable
            Called with a line of text per run.

        Raises:
            RateLimit: If the limit is used up; the runs so far are kept, and the next
                call goes on from there.
        """
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        added = 0
        for activity in self.runs():
            target = folder / f"strava-{activity['id']}.gpx"
            line = (activity.get("map") or {}).get("summary_polyline")
            if target.exists() or not line:
                continue
            if bbox is not None and not _touches(decode_polyline(line), bbox):
                continue
            track = self.track(activity)
            if track is None:
                continue
            name = activity.get("name") or "Run"
            target.write_text(track_to_gpx(track, name), encoding="utf-8")
            added += 1
            progress(f"{activity.get('start_date_local', '')[:10]} {name}")
        return added
