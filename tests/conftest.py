import os
from pathlib import Path

import pytest

# Intent: processes these tests start are started by whoever runs them; when that is an AI assistant (Stowers
# Institute's policy for AI-started processes), they must carry its name, so the suite runs with the Claude prefix. Set
# EVERYOME_JOB_PREFIX yourself to test with another (test_slurm checks the empty default separately).
os.environ.setdefault("EVERYOME_JOB_PREFIX", "Claude")
# Intent: the suite never asks PyPI for Everyome's newest version (tests/test_updates.py turns the check on itself).
os.environ.setdefault("EVERYOME_NO_UPDATE_CHECK", "1")

# Intent: the fixture community module carries its own tests; they run in the registry's CI, not here.
collect_ignore_glob = ["fixtures/*"]


def pytest_collection_modifyitems(config, items):
    """On Windows, skip test files that use the demo cluster: its pretend Slurm runs bash job scripts and Unix process
    groups, so Everyome offers it only on macOS and Linux (Windows users try it in WSL). Everything else runs."""
    if os.name != "nt":
        return
    skip = pytest.mark.skip(reason="the demo cluster runs on macOS and Linux (on Windows, in WSL)")
    uses_demo = {}
    for item in items:
        path = Path(str(item.fspath))
        if path not in uses_demo:
            uses_demo[path] = '"mode": "demo"' in path.read_text(encoding="utf-8")
        if uses_demo[path]:
            item.add_marker(skip)
