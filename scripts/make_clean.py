#!/usr/bin/env python3
"""Remove build artifacts."""

import shutil
from pathlib import Path


def main() -> int:
    print("=== Cleaning build artifacts ===")

    dirs_to_remove = [
        "dist",
        "build",
        ".pytest_cache",
        ".mypy_cache",
        ".pytype",
        ".ruff_cache",
        "*.egg-info",
    ]

    for pattern in dirs_to_remove:
        for path in Path(".").glob(pattern):
            if path.is_dir():
                print(f"Removing {path}")
                shutil.rmtree(path)

    # Remove __pycache__ recursively
    for path in Path(".").rglob("__pycache__"):
        print(f"Removing {path}")
        shutil.rmtree(path)

    print("Done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
