#!/usr/bin/env python3
"""Koka Hub entry point: python3 server/koka_hub.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uvicorn  # noqa: E402

from koka.app import create_app  # noqa: E402
from koka.config import load_settings  # noqa: E402


def main() -> None:
    settings = load_settings()
    app = create_app(settings)
    uvicorn.run(app, host=settings.host, port=settings.port,
                log_level=settings.log_level.lower(), access_log=False)


if __name__ == "__main__":
    main()
