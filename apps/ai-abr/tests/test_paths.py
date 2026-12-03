"""python tests/test_paths.py

Verify package layout, subagent imports from any working directory, and
consistent ABR_REPO path resolution across all agents and modules.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PACKAGES = (
    "abr_orchestrator",
    "abr_runner",
    "agent",
    "database",
    "logs",
    "monitor",
    "protocol_runs",
    "ticketing",
    "utils",
)

SUBAGENT_MODULES = (
    "abr_orchestrator.adapters",
    "abr_orchestrator.agent",
    "abr_orchestrator.api",
    "abr_orchestrator.cli",
    "abr_orchestrator.driver_fixes",
    "abr_orchestrator.evals",
    "abr_orchestrator.fleet",
    "abr_orchestrator.sandbox",
    "abr_orchestrator.tools",
    "abr_runner.runner",
    "agent.agent_runner",
    "agent.agent_setup",
    "agent.artifact_lock",
    "agent.github_mcp",
    "agent.workspace",
    "database.database",
    "logs.artifact_cache",
    "logs.log",
    "logs.robot_logs",
    "logs.token_count",
    "monitor.incident",
    "monitor.settings",
    "ticketing.jira",
    "utils.checkpoint",
    "utils.ripgrep",
)


def test_all_packages_have_init_files() -> None:
    for pkg in PACKAGES:
        init = ROOT / pkg / "__init__.py"
        assert init.is_file(), f"missing {init}"


def test_imports_work_from_other_cwd_even_with_local_logs_dir() -> None:
    with tempfile.TemporaryDirectory() as raw:
        other = Path(raw)
        # A runtime logs/ folder in cwd must never shadow apps/ai-abr/logs.
        (other / "logs").mkdir()
        env = {k: v for k, v in os.environ.items() if k != "ABR_REPO"}
        env["PYTHONPATH"] = str(ROOT)
        code = "; ".join(f"import {mod}" for mod in SUBAGENT_MODULES)
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=other,
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"import failed from {other}:\n{proc.stderr}"


def test_blank_env_vars_fall_back_to_defaults() -> None:
    from abr_runner.runner import _repo, _state

    saved = {k: os.environ.get(k) for k in ("ABR_REPO", "ABR_STATE_DIR")}
    try:
        os.environ["ABR_REPO"] = "   "
        os.environ["ABR_STATE_DIR"] = ""
        assert _repo() == ROOT
        assert _state() == Path.home() / ".local/share/abr"
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_all_agents_and_paths_honor_abr_repo() -> None:
    from abr_orchestrator import agent as orch_agent
    from abr_orchestrator import fleet, sandbox
    from abr_runner.runner import _repo
    from agent import agent_runner, artifact_lock, workspace
    from logs import artifact_cache, log
    from monitor import settings as monitor_settings
    from utils import ripgrep

    saved = {k: os.environ.get(k) for k in ("ABR_REPO", "ABR_STATE_DIR")}
    with tempfile.TemporaryDirectory() as raw:
        custom_repo = Path(raw) / "custom-abr"
        custom_state = Path(raw) / "state"
        (custom_repo / "sandbox" / "logs" / "latest").mkdir(parents=True)
        (custom_repo / "sandbox" / "summaries").mkdir(parents=True)
        (custom_repo / "sandbox" / "workspaces").mkdir(parents=True)
        (custom_repo / "sandbox" / "bin").mkdir(parents=True)
        os.environ["ABR_REPO"] = str(custom_repo)
        os.environ["ABR_STATE_DIR"] = str(custom_state)
        try:
            assert _repo() == custom_repo
            assert fleet._repo() == custom_repo
            assert agent_runner._sandbox_dir() == custom_repo / "sandbox"
            assert agent_runner._summaries_dir() == custom_repo / "sandbox" / "summaries"
            assert agent_runner._skills_dir() == agent_runner._DEFAULT_SKILLS_DIR
            assert workspace.workspaces_root() == custom_repo / "sandbox" / "workspaces"
            assert artifact_lock._lock_path() == custom_repo / "sandbox" / ".artifacts.lock"
            assert artifact_lock._latest_path() == custom_repo / "sandbox" / "logs" / "latest"
            assert log._sandbox_dir() == custom_repo / "sandbox"
            assert artifact_cache._sandbox_dir() == custom_repo / "sandbox"
            assert ripgrep._default_bin() == custom_repo / "sandbox" / "bin"
            assert monitor_settings.video_dirs()[0] == (custom_repo / "abr_videos").resolve()

            # Orchestrator sandbox grants must agree with orchestrator snapshot paths.
            manifest = sandbox.build_manifest(
                custom_state / "scratch",
                custom_repo / "sandbox" / "logs",
                custom_state / "runs",
            )
            grants = {g.path for g in manifest.extra_path_grants}
            assert (custom_repo / "sandbox" / "logs").resolve().as_posix() in grants
            assert (custom_repo / "sandbox" / "summaries").resolve().as_posix() in grants
            assert (custom_repo / "sandbox" / "bin").resolve().as_posix() in grants
            paths_text = orch_agent._paths()
            assert (custom_repo / "sandbox" / "summaries").resolve().as_posix() in paths_text
            assert (custom_repo / "sandbox" / "logs" / "latest").resolve().as_posix() in paths_text

            # Summary reservation writes inside ABR_REPO/sandbox/summaries.
            reserved = agent_runner.reserve_summary_path("Demo Protocol", agent_runner._run_clock({}))
            assert reserved.parent == custom_repo / "sandbox" / "summaries"
            assert reserved.is_file()

            # When a custom ABR_REPO has its own skills dir, agents pick it up.
            custom_skills = custom_repo / "sandbox" / "skills"
            (custom_skills / "abr-orchestrator-skills").mkdir(parents=True)
            assert agent_runner._skills_dir() == custom_skills
            assert sandbox._skills_dir() == custom_skills / "abr-orchestrator-skills"
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def test_real_adapters_import_agent_runner_and_logs() -> None:
    from abr_orchestrator import adapters
    from agent import agent_runner

    # Ensure every subagent entrypoint referenced by adapters exists on the real module.
    for attr in ("summary_agent", "jira_agent", "release_change_agent", "screen_agent", "driver_agent", "error_agent", "dashboard_agent", "general_agent"):
        assert callable(getattr(agent_runner, attr)), attr

    async def check_release_change() -> None:
        real_fn = agent_runner.release_change_agent

        async def fake(error, release, context="", robot_ip="", *, trigger=None):
            return f"analyzed {release}: {error}"

        agent_runner.release_change_agent = fake
        try:
            out = await adapters.run_release_change("No tip detected", "v10.1.0", "ctx", "10.0.0.1", trigger="test")
            assert out == "analyzed v10.1.0: No tip detected"
        finally:
            agent_runner.release_change_agent = real_fn

    asyncio.run(check_release_change())


def test_runner_execute_sets_pythonpath_for_subprocesses() -> None:
    import abr_runner

    saved = {k: os.environ.get(k) for k in ("ABR_STATE_DIR", "ABR_REPO", "PYTHONPATH")}
    with tempfile.TemporaryDirectory() as raw:
        state = Path(raw) / "state"
        os.environ["ABR_STATE_DIR"] = str(state)
        os.environ["ABR_REPO"] = str(ROOT)
        os.environ["PYTHONPATH"] = str(Path(raw) / "unrelated")
        try:
            abr_runner.init(state)
            abr_runner.upsert_script(
                state,
                "probe_imports",
                [
                    "{python}",
                    "-c",
                    "import logs.log, agent.agent_runner, abr_orchestrator.adapters; print('ok-subproc')",
                ],
                workdir=str(ROOT),
            )
            run_id = abr_runner.enqueue(state, "probe_imports")
            claimed = abr_runner.claim(state)
            assert claimed is not None and claimed["run_id"] == run_id
            done = abr_runner.execute(state, run_id)
            assert done["status"] == "succeeded", done
            stdout = (Path(done["run_dir"]) / "stdout.log").read_text()
            assert "ok-subproc" in stdout
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def test_api_lifespan_creates_runtime_sandbox_dirs() -> None:
    from fastapi.testclient import TestClient

    from abr_orchestrator.api import app

    saved = {
        k: os.environ.get(k)
        for k in (
            "ABR_STATE_DIR",
            "ABR_REPO",
            "ABR_ROBOT_POLL",
            "ABR_EMBED_RUNNER",
            "ABR_VIDEO_MONITOR",
        )
    }
    with tempfile.TemporaryDirectory() as raw:
        repo = Path(raw) / "repo"
        state = Path(raw) / "state"
        repo.mkdir()
        os.environ["ABR_REPO"] = str(repo)
        os.environ["ABR_STATE_DIR"] = str(state)
        os.environ["ABR_ROBOT_POLL"] = "0"
        os.environ["ABR_EMBED_RUNNER"] = "0"
        os.environ["ABR_VIDEO_MONITOR"] = "0"
        try:
            with TestClient(app) as client:
                assert client.get("/api/health").status_code == 200
            for rel in ("logs", "summaries", "workspaces", "bin"):
                assert (repo / "sandbox" / rel).is_dir(), f"missing sandbox/{rel}"
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def main() -> None:
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")


if __name__ == "__main__":
    main()
