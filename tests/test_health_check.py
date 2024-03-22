import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_health_check_command_runs() -> None:
    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "tools" / "health_check.py")],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Health check" in result.stdout


def test_health_check_does_not_create_folders(tmp_path) -> None:
    import shutil

    for name in ("main.py", "requirements.txt"):
        shutil.copy(PROJECT_ROOT / name, tmp_path / name)
    for name in ("config", "src", "tools", "docs", "tests"):
        shutil.copytree(PROJECT_ROOT / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))

    result = subprocess.run(
        [sys.executable, str(tmp_path / "tools" / "health_check.py")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    for folder in ("logs", "data", "models"):
        assert not (tmp_path / folder).exists()
