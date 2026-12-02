"""python tests/test_playwright_cli.py"""

import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent import agent_runner

SYSTEM_PATH = "/usr/bin:/bin"


def _exe(path: Path):
    path.write_text("#!/bin/sh\necho ok\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _with_env(path, tool_dirs, fn, cli=None):
    saved = {k: os.environ.get(k) for k in ("PATH", "ABR_PLAYWRIGHT_CLI")}
    real_dirs = agent_runner._tool_dirs
    os.environ["PATH"] = path
    os.environ.pop("ABR_PLAYWRIGHT_CLI", None)
    if cli:
        os.environ["ABR_PLAYWRIGHT_CLI"] = cli
    agent_runner._tool_dirs = lambda: tool_dirs
    try:
        return fn()
    finally:
        agent_runner._tool_dirs = real_dirs
        for k, v in saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def test_found_outside_the_service_path():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "npm" / "bin"
        bin_dir.mkdir(parents=True)
        _exe(bin_dir / "playwright-cli")
        _exe(bin_dir / "node")

        def check():
            assert shutil.which("playwright-cli") is None
            cli = agent_runner.ensure_playwright_cli()
            assert cli == str(bin_dir / "playwright-cli")
            # The agent's shell inherits this PATH.
            assert shutil.which("playwright-cli") == cli
            assert shutil.which("node") == str(bin_dir / "node")

        _with_env(SYSTEM_PATH, [str(bin_dir)], check)


def test_node_in_another_directory():
    with tempfile.TemporaryDirectory() as tmp:
        cli_dir, node_dir = Path(tmp) / "a", Path(tmp) / "b"
        cli_dir.mkdir()
        node_dir.mkdir()
        _exe(cli_dir / "playwright-cli")
        _exe(node_dir / "node")

        def check():
            agent_runner.ensure_playwright_cli()
            assert shutil.which("node") == str(node_dir / "node")

        _with_env(SYSTEM_PATH, [str(cli_dir), str(node_dir)], check)


def test_env_override():
    with tempfile.TemporaryDirectory() as tmp:
        _exe(Path(tmp) / "playwright-cli")
        _exe(Path(tmp) / "node")
        cli = str(Path(tmp) / "playwright-cli")
        assert _with_env(SYSTEM_PATH, [], agent_runner.ensure_playwright_cli, cli=cli) == cli


def test_missing_says_where_it_looked():
    with tempfile.TemporaryDirectory() as tmp:
        try:
            _with_env(SYSTEM_PATH, [tmp], agent_runner.ensure_playwright_cli)
        except RuntimeError as exc:
            assert tmp in str(exc) and "npm install -g @playwright/cli" in str(exc)
        else:
            raise AssertionError("no error")


def test_cli_without_node():
    with tempfile.TemporaryDirectory() as tmp:
        _exe(Path(tmp) / "playwright-cli")
        try:
            _with_env(SYSTEM_PATH, [tmp], agent_runner.ensure_playwright_cli)
        except RuntimeError as exc:
            assert "node is not on PATH" in str(exc)
        else:
            raise AssertionError("no error")


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")


if __name__ == "__main__":
    main()
