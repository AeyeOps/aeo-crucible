"""Image payload handling tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from aeo_crucible.orchestrator import _build_messages


def test_build_messages_uses_image_mime(tmp_path: Path) -> None:
    image_path = tmp_path / "sample.png"
    image_path.write_bytes(b"not-a-real-png")
    messages = _build_messages("hello", [str(image_path)])
    image_url = messages[0]["content"][1]["image_url"]["url"]
    assert image_url.startswith("data:image/png;base64,")


def test_build_messages_rejects_unknown_image_type(tmp_path: Path) -> None:
    image_path = tmp_path / "sample.bin"
    image_path.write_bytes(b"binary")
    with pytest.raises(ValueError):
        _build_messages("hello", [str(image_path)])
