"""Keep the tests out of the user's own folder."""

import pytest


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path_factory):
    """Give each test an empty folder for maps, runs and logins."""
    folder = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("STREET_SWEEPER_HOME", str(folder))
    return folder
