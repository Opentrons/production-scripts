"""python tests/test_embed_runner.py"""

import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

import abr_runner
from abr_orchestrator.api import app


def main():
    keys = ("ABR_STATE_DIR", "ABR_ROBOT_POLL", "ABR_EMBED_RUNNER", "ABR_VIDEO_MONITOR", "OPENAI_API_KEY")
    old = {key: os.environ.get(key) for key in keys}
    seen = threading.Event()
    previous = abr_runner.serve

    def fake(state, stop=None, poll_s=None):
        del state, poll_s
        seen.set()
        if stop is not None:
            stop.wait(5)

    abr_runner.serve = fake
    try:
        with tempfile.TemporaryDirectory() as raw:
            os.environ["ABR_STATE_DIR"] = raw
            os.environ["ABR_ROBOT_POLL"] = "0"
            os.environ["ABR_EMBED_RUNNER"] = "1"
            os.environ["ABR_VIDEO_MONITOR"] = "0"
            os.environ["OPENAI_API_KEY"] = "test-not-a-secret"
            with TestClient(app) as client:
                assert client.get("/api/health").status_code == 200
                assert seen.wait(2)
    finally:
        abr_runner.serve = previous
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    print("ok")


if __name__ == "__main__":
    main()
