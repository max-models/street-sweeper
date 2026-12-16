from unittest import mock

import pytest


def test_serve_command():
    from street_sweeper.main import main

    with mock.patch("uvicorn.run") as run:
        main(["serve", "--port", "9999"])
    assert run.call_args.kwargs == {"host": "127.0.0.1", "port": 9999}


def test_command_required():
    from street_sweeper.main import main

    with pytest.raises(SystemExit):
        main([])
