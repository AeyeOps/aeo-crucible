#!/usr/bin/env python3
"""Development environment setup."""

import subprocess


def main() -> int:
    print("=== Setting up development environment ===")

    print("\n[1/2] Installing dependencies...")
    result = subprocess.run(["uv", "sync", "--all-extras"], check=False)
    if result.returncode != 0:
        print("ERROR: uv sync failed")
        return 1

    print("\n[2/2] Installing pre-commit hooks...")
    subprocess.run(["uv", "run", "pre-commit", "install"], check=False)

    print("\n=== Done ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
