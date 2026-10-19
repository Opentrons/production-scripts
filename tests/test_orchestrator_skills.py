"""Layout and frontmatter checks for sandbox/skills/abr-orchestrator-skills."""

from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(__file__).resolve().parents[1] / "sandbox" / "skills"
GROUP = ROOT / "abr-orchestrator-skills"
EXPECTED = {
    "fleet-status",
    "run-control",
    "failure-investigation",
    "driver-repair",
    "ticket-filing",
    "fleet-report",
    "run-summary",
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


def test_references_exist_and_skills_point_at_them():
    for name in ("fleet-catalog.md", "registry-semantics.md"):
        assert (GROUP / "references" / name).is_file()
    for skill in GROUP.glob("*/SKILL.md"):
        text = skill.read_text()
        assert "orchestrator-router" not in text, f"{skill.parent.name} still names the removed router"
        for ref in re.findall(r"\.agents/references/([\w.-]+)", text):
            assert (GROUP / "references" / ref).is_file(), f"{skill.parent.name} names missing {ref}"


def test_sdk_reads_every_description():
    """The SDK parses one `key: value` per line; a folded `description: >` reaches the model as ">"."""
    from agents.sandbox.capabilities.skills import _parse_frontmatter

    for skill in ROOT.rglob("SKILL.md"):
        desc = _parse_frontmatter(skill.read_text()).get("description", "")
        assert len(desc) > 40, f"{skill} description is {desc!r} to the SDK"


def test_task_skills_only_name_existing_tools():
    from abr_orchestrator.tools import tools_for

    tools = {tool.name for tool in tools_for("admin")}
    called = re.compile(r"`([a-z_]+)\(")
    for skill in GROUP.glob("*/SKILL.md"):
        for name in called.findall(skill.read_text()):
            assert name in tools, f"{skill.parent.name} calls unknown tool {name}"


def test_agent_prompts_and_skills_only_name_existing_skills():
    sources = [ROOT.parents[1] / "agent" / "build_prompts.py"]
    sources += [p for p in ROOT.rglob("*.md") if GROUP not in p.parents]
    for source in sources:
        for name in re.findall(r"\.agents/([\w-]+)/", source.read_text()):
            assert (ROOT / name).is_dir(), f"{source} names missing skill {name}"


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")


if __name__ == "__main__":
    main()
