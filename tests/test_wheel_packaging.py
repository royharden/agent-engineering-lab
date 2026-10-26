"""Build a detached wheel and execute it without source-checkout imports."""

import os
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def test_wheel_contains_bounded_fixtures_and_runs_detached(tmp_path):
    wheel_dir = tmp_path / "wheel"
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
    built = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-m", "build", "--no-isolation", "--wheel",
         "--outdir", str(wheel_dir), str(ROOT)],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    wheels = list(wheel_dir.glob("*.whl"))
    assert len(wheels) == 1
    extracted = tmp_path / "detached"
    with zipfile.ZipFile(wheels[0]) as wheel:
        names = wheel.namelist()
        assert {"m9/cli.py", "scorer/__init__.py", "fixtures/dev/public.json",
                "fixtures/sample/public.json", "fixtures/trajectories/sample-responses.json"} <= set(names)
        assert not any(".bak-" in name or "__pycache__" in name or ".env" in name for name in names)
        assert all(not Path(name).is_absolute() and ".." not in Path(name).parts for name in names)
        # Extract our just-built archive only after checking its member paths.
        wheel.extractall(extracted)
    result = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", str(ROOT / "tests" / "guarded_cli.py"),
         str(extracted), "cli", "demo", "--out", str(tmp_path / "wheel-sample")],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "M9_TEST_GUARDS_ACTIVE" in result.stdout
    assert "SAMPLE / SIMULATED" in result.stdout
    assert (tmp_path / "wheel-sample" / "report" / "normalized-results.json").is_file()
