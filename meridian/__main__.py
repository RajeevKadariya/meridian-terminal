"""Console entry point: `python -m meridian` or the `meridian` script."""

from __future__ import annotations

import argparse
import dataclasses

import uvicorn

from . import __app_name__, __version__
from . import config as config_module


def main() -> None:
    settings = config_module.settings
    parser = argparse.ArgumentParser(
        prog="meridian",
        description=f"{__app_name__} — self-hosted financial research terminal.",
    )
    parser.add_argument("--host", default=settings.host, help="bind address (default: %(default)s)")
    parser.add_argument("--port", type=int, default=settings.port, help="HTTP port (default: %(default)s)")
    parser.add_argument(
        "--log-level",
        default=settings.log_level.lower(),
        choices=["critical", "error", "warning", "info", "debug", "trace"],
        help="uvicorn log level (default: %(default)s)",
    )
    parser.add_argument("--version", action="version", version=f"{__app_name__} {__version__}")
    args = parser.parse_args()

    # Keep the app's reported bind/log level consistent with the CLI overrides.
    config_module.settings = dataclasses.replace(
        settings,
        host=args.host,
        port=args.port,
        log_level=args.log_level.upper(),
    )

    uvicorn.run(
        "meridian.main:app",
        host=args.host,
        port=args.port,
        log_level=args.log_level,
    )


if __name__ == "__main__":
    main()
