import os
import sys
import tempfile
from unittest.mock import Mock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

# Tests that import main/db must never touch a real database.
os.environ["SUBHUB_DB"] = os.path.join(tempfile.mkdtemp(prefix="subhub-test-"), "subhub.db")
os.environ.setdefault("SUBHUB_NO_LOOP", "1")


@pytest.fixture
def failure_delays(monkeypatch):
    """Keep real failure accounting and record awaited delays without waiting."""
    import main

    delays = []

    async def record(seconds):
        delays.append(seconds)

    # Replace only main's reference, not asyncio.sleep in the test client or other modules.
    monkeypatch.setattr(main, "asyncio", Mock(wraps=main.asyncio, sleep=record))
    return delays
