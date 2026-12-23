"""Workspace inputs live next to the checkout. New validation outputs stay under tests/."""

from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
RUNTIME_DIR = TEST_DIR.parent / "runtime"
WORKSPACE = TEST_DIR.parent.parent
FLEET = WORKSPACE / "08_Exports" / "Fleet30"
