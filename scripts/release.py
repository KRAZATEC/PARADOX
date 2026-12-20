"""Build a local source ZIP and backend wheel from an explicit file list."""

import argparse
import hashlib
import subprocess
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def files(root: Path) -> list[str]:
    names = (root / "scripts/source-files.txt").read_text(encoding="utf-8").splitlines()
    if not names or len(names) != len(set(names)):
        raise ValueError("empty or duplicate release list")
    for name in names:
        relative = Path(name)
        path = root / relative
        if (
            not path.is_file()
            or path.is_symlink()
            or not path.resolve().is_relative_to(root)
            or relative.is_absolute()
            or relative.drive
            or relative.as_posix() != name
            or ".." in relative.parts
            or path.suffix.lower() in {".pem", ".key", ".p12", ".db", ".sqlite", ".sqlite3"}
            or path.name.startswith(".env")
            or ".git" in relative.parts
            or ("data" in relative.parts and name != "data/README.md")
        ):
            raise ValueError(f"unsafe or missing release input {name}")
    return sorted(names)


def build(out: Path) -> None:
    names = files(ROOT)
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    prefix = f"paradox-escrow-{version}"
    out.mkdir(parents=True, exist_ok=False)
    archive = out / f"{prefix}-source.zip"
    with zipfile.ZipFile(archive, "x") as bundle:
        for name in names:
            entry = zipfile.ZipInfo(f"{prefix}/{name}", date_time=(2026, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            bundle.writestr(
                entry, (ROOT / name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED
            )
    with tempfile.TemporaryDirectory() as work:
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(work)
        subprocess.run(
            ["uv", "build", "--wheel", "--out-dir", str(out.resolve())],
            cwd=Path(work) / prefix,
            check=True,
        )
    (wheel,) = out.glob("*.whl")
    with zipfile.ZipFile(wheel) as package:
        for name in names:
            if name.startswith("backend/") and package.read(name) != (ROOT / name).read_bytes():
                raise ValueError(f"wheel mismatch {name}")
    checks = "".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in (archive, wheel)
    )
    (out / "SHA256SUMS").write_text(checks, encoding="ascii", newline="\n")
    print(checks, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    build(parser.parse_args().out)
