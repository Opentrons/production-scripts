"""python tests/test_agent_setup.py"""

import os
import sys
import tempfile
from datetime import date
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


def test_credentials_are_blank_in_the_sandbox():
    names = ("OPENAI_API_KEY", "JIRA_API_TOKEN", "AWS_SESSION_TOKEN", "DB_PASSWORD")
    saved = {name: os.environ.get(name) for name in names}
    os.environ.update({name: "not-a-real-secret" for name in names})
    try:
        with tempfile.TemporaryDirectory() as root:
            env = agent_setup.sandbox_manifest(Path(root)).environment.value
        assert all(env[name] == "" for name in names), env
        assert env["PATH"] == os.environ["PATH"]
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _skill_names(agent) -> set[str] | None:
    skills = [cap for cap in agent.capabilities if type(cap).__name__ == "Skills"]
    return set(skills[0].from_.children) if skills else None


def test_skills_and_base_prompt_per_agent():
    src = ROOT / "sandbox" / "skills"
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        (root / ".agents" / "protocol-agent").mkdir(parents=True)
        (root / ".agents" / "playwright-cli").mkdir()
        shared = {name: getattr(agent_setup, f"build_{name}_agent")("m", root, src) for name in ("error", "general", "dashboard", "screen")}
        assert sorted(p.name for p in (root / ".agents").iterdir()) == ["playwright-cli"], "shared root keeps only the shared set"
        assert all(_skill_names(agent) == set(agent_setup._SHARED_SKILLS) for agent in shared.values())
        assert _skill_names(agent_setup.build_summary_agent("m", root, src)) == {"skill-context", "robot-log-triage"}
        jira = agent_setup.build_jira_agent("m", root, src)
        assert _skill_names(jira) == {"robot-log-triage"}
        assert [tool.name for tool in jira.tools] == [
            "search_similar_issues",
            "comment_seen_again",
            "create_jira_issue",
            "attach_jira_file",
        ]
        driver = agent_setup.build_driver_agent("m", root, src)
        assert _skill_names(driver) is None
        today = date.today().strftime("%A, %Y-%m-%d")
        expected = agent_setup.base_instructions()
        assert expected.startswith(agent_setup.BASE_INSTRUCTIONS)
        assert f"Today's date is {today}." in expected
        assert driver.base_instructions == expected
        assert all(agent.base_instructions == expected for agent in shared.values())


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")


if __name__ == "__main__":
    main()
