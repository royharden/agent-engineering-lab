"""SAMPLE entrypoint; source construction only, execution deferred."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from m9.cli import main as cli_main

    return cli_main(["demo", "--mode", "sample", *(sys.argv[1:] if argv is None else argv)])


if __name__ == "__main__":
    raise SystemExit(main())
