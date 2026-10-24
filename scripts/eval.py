"""Offline evaluation entrypoint; CLI integration is owned by INT.

Not executed during source-only Dirty Mode construction.
"""

from __future__ import annotations

import sys

from m9.cli import main


if __name__ == "__main__":
    raise SystemExit(main(["eval", *sys.argv[1:]]))
