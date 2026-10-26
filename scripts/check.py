"""Local offline quality gate. Run with the project's provisioned Python 3.12 venv."""

import argparse
from pathlib import Path
import subprocess
import sys
import uuid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, default=Path(__file__).resolve().parents[1],
                        help="Exact checkout to validate; never installs dependencies")
    args = parser.parse_args()
    root = args.target.resolve()
    if sys.version_info < (3, 12):
        parser.error("Python 3.12 or newer is required")
    evidence = root / ".agent-work" / "checks" / uuid.uuid4().hex
    evidence.mkdir(parents=True, exist_ok=False)
    commands = [
        [sys.executable, "-m", "ruff", "check", str(root / "tests"),
         str(root / "scripts" / "check.py")],
        [sys.executable, "-m", "pytest", str(root / "tests"), "-q", "-p", "no:cacheprovider",
         "--basetemp", str(evidence / "tmp"), "--junitxml", str(evidence / "junit.xml")],
    ]
    print(f"Evidence retained: {evidence}", flush=True)
    for command in commands:
        print("Running: " + subprocess.list2cmdline(command), flush=True)
        result = subprocess.run(command, cwd=root, check=False)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
