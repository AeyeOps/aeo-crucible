#!/usr/bin/env python3
"""CLI stub that always fails."""

from __future__ import annotations

import sys


def main() -> int:
    _ = sys.stdin.read()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
