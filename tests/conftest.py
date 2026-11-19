import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

# Tests that import main/db must never touch a real database.
os.environ["SUBHUB_DB"] = os.path.join(tempfile.mkdtemp(prefix="subhub-test-"), "subhub.db")
os.environ.setdefault("SUBHUB_NO_LOOP", "1")
