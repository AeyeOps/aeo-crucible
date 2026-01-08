#!/usr/bin/env python3
"""Version bump, tag, and publish."""

import subprocess
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: make release VERSION=x.y.z")
        return 1

    version = sys.argv[1]
    print(f"=== Releasing v{version} ===")

    # Update version in __init__.py
    init_file = Path("aeo_crucible/__init__.py")
    content = init_file.read_text()
    content = content.replace('__version__ = "0.1.0"', f'__version__ = "{version}"')
    init_file.write_text(content)

    # Update pyproject.toml
    pyproject = Path("pyproject.toml")
    content = pyproject.read_text()
    # Simple replacement - assumes version line format
    import re

    content = re.sub(r'version = "[^"]+"', f'version = "{version}"', content)
    pyproject.write_text(content)

    print(f"Updated version to {version}")

    # Git operations
    subprocess.run(["git", "add", "-A"], check=True)
    subprocess.run(["git", "commit", "-m", f"Release v{version}"], check=True)
    subprocess.run(["git", "tag", f"v{version}"], check=True)

    print(f"\nTagged v{version}. Run 'git push --tags' to publish.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
