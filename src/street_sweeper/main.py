"""Main module of the python package."""

import argparse

import scope_profiler as sp

from street_sweeper._profiling import PROFILE_TAGS


@sp.profile("street_sweeper.main", tags=PROFILE_TAGS)
def main(argv: list[str] | None = None) -> None:
    """Run the ``street-sweeper`` command: ``serve`` starts the web app."""
    parser = argparse.ArgumentParser(prog="street-sweeper", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="start the web app")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    if args.command == "serve":
        import uvicorn

        from street_sweeper.web import create_app

        uvicorn.run(create_app(), host=args.host, port=args.port)
