from pathlib import Path

import pytest

from scripts.demo import demonstrate
from scripts.release import files


def test_release_demo() -> None:
    result = demonstrate()
    assert result["converged"] and result["replay_matched"]
    assert result["checks"] == 104 and result["in_transit"] == 0
    assert result["trace_sha256"] == (
        "aa7be30def59805d27f2683c6e7d067a5482b157a5d04035bb9be4e4f40467d9"
    )


def test_manifest() -> None:
    names = files(Path(__file__).resolve().parents[1])
    assert {
        "LICENSE",
        "uv.lock",
        "frontend/package-lock.json",
        "backend/sdk/__init__.py",
        "simulator/acceptance.json",
        "scripts/source-files.txt",
    } <= set(names)


def test_checkout_under_data_directory(tmp_path: Path) -> None:
    root = tmp_path / "data" / "checkout"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts/source-files.txt").write_text(".dockerignore\n")
    (root / ".dockerignore").touch()
    assert files(root) == [".dockerignore"]


@pytest.mark.parametrize("name", ["secret.key", ".env", "data/token", "../file"])
def test_no_private_files(tmp_path: Path, name: str) -> None:
    root = tmp_path / "project"
    (root / "scripts").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "scripts/source-files.txt").write_text(name)
    (root / name).touch()
    with pytest.raises(ValueError):
        files(root)
