#!/usr/bin/env python3
"""Run linters: ruff, mypy, pytype."""

import subprocess


def main() -> int:
    failed = False

    print("=== [1/3] ruff check ===")
    result = subprocess.run(["uv", "run", "--extra", "dev", "ruff", "check", "aeo_crucible"], check=False)
    if result.returncode != 0:
        failed = True

    print("\n=== [2/3] ruff format --check ===")
    result = subprocess.run(
        ["uv", "run", "--extra", "dev", "ruff", "format", "--check", "aeo_crucible"],
        check=False,
    )
    if result.returncode != 0:
        failed = True

    print("\n=== [3/4] mypy ===")
    result = subprocess.run(["uv", "run", "--extra", "dev", "mypy", "aeo_crucible"], check=False)
    if result.returncode != 0:
        failed = True

    print("\n=== [4/4] pytype ===")
    result = subprocess.run(["uv", "run", "--extra", "dev", "pytype", "aeo_crucible"], check=False)
    if result.returncode != 0:
        failed = True

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
