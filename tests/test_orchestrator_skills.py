"""Layout and frontmatter checks for sandbox/skills/abr-orchestrator-skills."""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1] / "sandbox" / "skills"
GROUP = ROOT / "abr-orchestrator-skills"
EXPECTED = {
    "orchestrator-router",
    "fleet-status",
    "run-control",
    "failure-investigation",
    "driver-repair",
    "ticket-filing",
    "fleet-report",
    "manager-brief",
    "developer-deep-dive",
    "operator-handoff",
}


def _frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text()
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert match, f"{path} has no frontmatter"
    out, key = {}, None
    for line in match.group(1).splitlines():
        top = re.match(r"^([a-z-]+):\s*(.*)$", line)
        if top:
            key = top.group(1)
            out[key] = top.group(2).strip(">- ")
        elif key:
            out[key] += " " + line.strip()
    return out


def test_group_has_readme_and_expected_skills():
    assert (GROUP / "README.md").is_file()
    found = {p.parent.name for p in GROUP.glob("*/SKILL.md")}
    assert found == EXPECTED


def test_names_match_dirs_and_descriptions_are_scoped():
    for skill in GROUP.glob("*/SKILL.md"):
        meta = _frontmatter(skill)
        assert meta["name"] == skill.parent.name
        desc = meta["description"]
        assert "OPEN" in desc or "MUST OPEN" in desc
        assert "SKIP" in desc
        assert "ABR Orchestrator" in desc


def test_router_references_exist():
    refs = GROUP / "orchestrator-router" / "references"
    for name in ("fleet-catalog.md", "registry-semantics.md"):
        assert (refs / name).is_file()


def test_skill_context_routes_other_agents_away():
    text = (ROOT / "skill-context" / "SKILL.md").read_text()
    assert "abr-orchestrator-skills" in text
    assert "SKIP" in text


def test_task_skills_only_name_existing_tools():
    tools = {
        "list_scripts", "start_run", "cancel_run", "get_run", "query_runs",
        "compare_runs", "metric_trend", "find_similar_failures", "read_summary",
        "summarize", "file_ticket", "list_schedules", "attach_summary", "create_artifact",
        "driver_state", "fix_driver", "apply_driver_fix", "fix_screen",
    }
    called = re.compile(r"`([a-z_]+)\(")
    for skill in GROUP.glob("*/SKILL.md"):
        for name in called.findall(skill.read_text()):
            assert name in tools, f"{skill.parent.name} calls unknown tool {name}"
