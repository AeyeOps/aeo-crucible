#!/usr/bin/env python3
"""Build wheel and sdist."""

import subprocess


def main() -> int:
    print("=== Building package ===")
    result = subprocess.run(["uv", "build"], check=False)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
