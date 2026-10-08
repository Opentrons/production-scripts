"""python tests/test_agent_setup.py"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent import agent_setup


def _tmp_of(manifest) -> str:
    return manifest.environment.value["TMPDIR"]


def test_default_tmp():
    with tempfile.TemporaryDirectory() as root:
        manifest = agent_setup.sandbox_manifest(Path(root))
        assert _tmp_of(manifest) == str(Path(root) / ".tmp")
        assert (Path(root) / ".tmp" / "pw-daemon").is_dir()


def test_daemon_dir_owned_by_someone_else():
    # playwright-cli mkdirs inside pw-daemon; an unwritable one fails with EACCES.
    with tempfile.TemporaryDirectory() as root:
        daemon = Path(root) / ".tmp" / "pw-daemon"
        daemon.mkdir(parents=True)
        daemon.chmod(0o555)
        try:
            if os.access(daemon, os.W_OK):
                return  # running as root; the case cannot be set up
            manifest = agent_setup.sandbox_manifest(Path(root))
            mine = Path(root) / f".tmp-{os.getuid()}"
            assert _tmp_of(manifest) == str(mine)
            assert manifest.environment.value["PWTEST_DAEMON_SESSION_DIR"] == str(mine / "pw-daemon")
            (mine / "pw-daemon" / "x").mkdir()  # what playwright-cli does
        finally:
            daemon.chmod(0o755)


def test_tmp_owned_by_someone_else():
    with tempfile.TemporaryDirectory() as root:
        tmp = Path(root) / ".tmp"
        tmp.mkdir()
        tmp.chmod(0o555)
        try:
            if os.access(tmp, os.W_OK):
                return
            assert _tmp_of(agent_setup.sandbox_manifest(Path(root))) == str(Path(root) / f".tmp-{os.getuid()}")
        finally:
            tmp.chmod(0o755)


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")


if __name__ == "__main__":
    main()
