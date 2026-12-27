"""The Strava client, against a made-up Strava."""

import json
import stat
import threading
import urllib.error
import urllib.parse
import urllib.request

import numpy as np
import pytest

from street_sweeper import strava as module
from street_sweeper.strava import RateLimit, Strava, StravaError
from street_sweeper.tracks import read_tracks

#: Three points in Munich, as an encoded polyline.
MUNICH = "_ujdH_s~dA?gE?gE"


class FakeStrava:
    """Answers like Strava and keeps the requests."""

    def __init__(self):
        self.requests = []
        self.status = {}
        self.now = 4_000_000_000
        self.activities = [
            {"id": 1, "name": "Morning <run>", "sport_type": "Run"},
            {"id": 2, "name": "Commute", "sport_type": "Ride"},
            {"id": 3, "name": "Treadmill", "sport_type": "Run", "map": None},
            {"id": 4, "name": "", "sport_type": "TrailRun"},
            {"id": 5, "name": "No fixes", "sport_type": "Run"},
        ]
        for a in self.activities:
            a.setdefault("map", {"summary_polyline": MUNICH})
            a["start_date"] = "2026-05-01T06:00:00Z"
            a["start_date_local"] = "2026-05-01T08:00:00Z"

    def __call__(self, method, url, form, headers):
        parts = urllib.parse.urlsplit(url)
        query = dict(urllib.parse.parse_qsl(parts.query))
        self.requests.append((method, parts.path, form or query, dict(headers)))
        for path, status in self.status.items():
            if path in parts.path:
                return status, b"{}"
        if parts.path == "/oauth/token":
            n = len(self.requests)
            tokens = {
                "access_token": f"access-{n}",
                "refresh_token": f"refresh-{n}",
                "expires_at": self.now,
            }
            return 200, json.dumps({**tokens, "athlete": {"id": 7}}).encode()
        if parts.path == "/api/v3/athlete/activities":
            page = self.activities if query["page"] == "1" else []
            return 200, json.dumps(page).encode()
        if parts.path.endswith("/streams"):
            if "/5/" in parts.path:
                return 200, b"{}"
            data = {
                "latlng": {"data": [[48.15, 11.57], [48.151, 11.57], [48.152, 11.57]]},
                "time": {"data": [0, 20, 45]},
            }
            return 200, json.dumps(data).encode()
        return 200, b"{}"


@pytest.fixture
def fake():
    return FakeStrava()


@pytest.fixture
def strava(fake, tmp_path):
    client = Strava("12", "hush", tmp_path / "home" / "strava.json", fake)
    client.exchange("code")
    return client


def test_tokens_are_kept_private(strava, fake, tmp_path):
    assert fake.requests[0][2]["grant_type"] == "authorization_code"
    assert stat.S_IMODE(strava.store.stat().st_mode) == 0o600
    assert "hush" not in strava.store.read_text()
    again = Strava("12", "hush", strava.store, fake)
    assert again.connected and again.tokens == strava.tokens


def test_an_old_token_is_renewed(strava, fake):
    strava.tokens["expires_at"] = 0
    strava.get("athlete")
    assert fake.requests[1][2]["refresh_token"] == "refresh-1"
    assert fake.requests[2][3]["Authorization"] == "Bearer access-2"
    strava.get("athlete")
    assert len(fake.requests) == 4  # the new token is still good


def test_sync_writes_runs_once(strava, fake, tmp_path):
    lines = []
    assert strava.sync(tmp_path / "runs", progress=lines.append) == 2
    files = sorted(p.name for p in (tmp_path / "runs").iterdir())
    assert files == ["strava-1.gpx", "strava-4.gpx"]
    assert lines == ["2026-05-01 Morning <run>", "2026-05-01 Run"]
    track = read_tracks(tmp_path / "runs")[0]
    assert np.allclose(track.lat, [48.15, 48.151, 48.152])
    assert np.diff(track.time).tolist() == [20.0, 25.0]
    assert track.time[0] == 1_777_615_200  # 2026-05-01 06:00 UTC
    before = len(fake.requests)
    assert strava.sync(tmp_path / "runs") == 0
    asked = [r[1] for r in fake.requests[before:]]
    assert not any("/1/" in path or "/4/" in path for path in asked)


def test_sync_skips_runs_elsewhere(strava, fake, tmp_path):
    line = module.decode_polyline(MUNICH)
    here = [line.lat.min(), line.lon.min(), line.lat.max(), line.lon.max()]
    assert strava.sync(tmp_path / "far", bbox=[41.0, 2.0, 41.1, 2.1]) == 0
    assert not any("streams" in r[1] for r in fake.requests)
    assert strava.sync(tmp_path / "near", bbox=here) == 2


def test_track_without_times(strava, fake):
    assert strava.track({"id": 1}).time is None


@pytest.mark.parametrize(
    ("status", "error", "text"),
    [
        (429, RateLimit, "15 minutes"),
        (401, StravaError, "log in again"),
        (500, StravaError, "HTTP 500"),
    ],
)
def test_refusals(strava, fake, status, error, text):
    fake.status["athlete"] = status
    with pytest.raises(error, match=text):
        strava.runs()


def test_refused_login_and_no_login(fake, tmp_path):
    client = Strava("12", "hush", tmp_path / "strava.json", fake)
    with pytest.raises(StravaError, match="log in first"):
        client.get("athlete")
    client.logout()  # nothing to do
    assert not fake.requests
    fake.status["oauth/token"] = 400
    with pytest.raises(StravaError, match="refused the login"):
        client.exchange("wrong")
    assert not client.store.exists()


def test_logout(strava, fake):
    fake.status["revoke"] = 500
    with pytest.raises(StravaError, match="did not withdraw"):
        strava.logout()
    assert strava.connected and strava.store.exists()
    fake.status.clear()
    strava.logout()
    assert fake.requests[-1][2] == {"token": "refresh-1"}
    assert fake.requests[-1][3]["Authorization"].startswith("Basic ")
    assert not strava.connected and not strava.store.exists()


def test_from_environment(monkeypatch, tmp_path):
    monkeypatch.delenv("STRAVA_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("STRAVA_CLIENT_ID", "12")
    with pytest.raises(StravaError, match="set STRAVA_CLIENT_SECRET:"):
        Strava.from_environment(tmp_path / "x.json")
    monkeypatch.setenv("STRAVA_CLIENT_SECRET", "hush")
    assert Strava.from_environment(tmp_path / "x.json").client_id == "12"


def _login(client, answers, timeout=10.0):
    """Log in while a browser sends the given answers to the page that waits."""
    codes = []

    def browse(url):
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        assert query["scope"] == "activity:read"

        def visit():
            for answer in answers:
                fields = {"state": query["state"], **answer}
                back = query["redirect_uri"].replace("localhost", "127.0.0.1")
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                try:
                    with opener.open(f"{back}?{urllib.parse.urlencode(fields)}") as r:
                        codes.append(r.status)
                except urllib.error.HTTPError as error:
                    codes.append(error.code)

        threading.Thread(target=visit, daemon=True).start()

    client.login(browse, port=0, timeout=timeout)
    return codes


def test_login(fake, tmp_path):
    client = Strava("12", "hush", tmp_path / "strava.json", fake)
    good = {"code": "abc", "scope": "read,activity:read"}
    # an answer that does not know the secret state is not taken
    _login(client, [{"state": "guess", "code": "evil"}, good])
    assert client.connected
    assert [r[2]["code"] for r in fake.requests] == ["abc"]


@pytest.mark.parametrize(
    ("answers", "text"),
    [
        ([{"error": "access_denied"}], "not allowed"),
        ([{"code": "abc", "scope": "read"}], "see your activities"),
        ([], "in time"),
    ],
)
def test_failed_logins(fake, tmp_path, answers, text):
    client = Strava("12", "hush", tmp_path / "strava.json", fake)
    with pytest.raises(StravaError, match=text):
        _login(client, answers, timeout=10.0 if answers else 0.1)
    assert not client.connected


def test_send(monkeypatch):
    class Answer:
        status = 200

        def read(self):
            return b"yes"

        def __enter__(self):
            return self

        def __exit__(self, *error):
            pass

    asked = []

    def urlopen(request, timeout):
        asked.append(request)
        if request.data is None:
            raise urllib.error.HTTPError(request.full_url, 429, "slow", {}, None)
        return Answer()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert module._send("POST", "https://x.org", {"a": "b c"}, {}) == (200, b"yes")
    assert asked[0].data == b"a=b+c"
    assert module._send("GET", "https://x.org", None, {"H": "1"})[0] == 429
