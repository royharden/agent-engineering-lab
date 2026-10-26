"""Run the independent public-dev semantic eval against an actual wheel layout.

The source checkout is never on the child's import path. Extracted files remain
as evidence; no package private corpus is opened by the eval itself.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    wheel = Path(args.wheel).resolve(strict=True)
    output = Path(args.out).absolute()
    output.mkdir(parents=True, exist_ok=False)
    installed = output / "installed"
    installed.mkdir()
    with zipfile.ZipFile(wheel) as archive:
        if sum(member.file_size for member in archive.infolist()) > 20*1024*1024:
            raise ValueError("oversize wheel")
        for member in archive.infolist():
            path = Path(member.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in member.filename or ":" in member.filename:
                raise ValueError("unsafe wheel path")
            if (member.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("wheel symlink")
        archive.extractall(installed)
    root = Path(__file__).resolve().parents[1]
    script = ("import sys,unittest;sys.path[:0]=[sys.argv[1],sys.argv[2]];"
              "suite=unittest.defaultTestLoader.discover(sys.argv[3],pattern='test_public_dev.py');"
              "result=unittest.TextTestRunner(verbosity=2).run(suite);"
              "raise SystemExit(0 if result.wasSuccessful() else 1)")
    process = subprocess.run([sys.executable, "-I", "-c", script, str(installed),
                              str(root), str(root/"tests_evals")], capture_output=True, text=True)
    (output/"wheel-test.log").write_text(process.stdout+process.stderr, encoding="utf-8")
    (output/"wheel-result.json").write_text(json.dumps(dict(
        wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(), exit_code=process.returncode,
        command="isolated installed-wheel public development answer/mutation suite",
        scope="12 authored public dev tasks; no hidden corpus or paid model"), indent=2)+"\n", encoding="utf-8")
    print(process.stdout+process.stderr)
    return process.returncode


if __name__ == "__main__":
    raise SystemExit(main())
