#!/usr/bin/env python3
"""Run tests with coverage."""

import subprocess


def main() -> int:
    print("=== Running tests ===")
    result = subprocess.run(["uv", "run", "pytest"], check=False)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
