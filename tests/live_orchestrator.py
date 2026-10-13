"""python tests/live_orchestrator.py

Live check, not part of the offline suite: the user pastes the abr2 error into the real
orchestrator. It should open driver-repair, check driver_state, deploy the driver agent, ask
for approval to apply the fix, and queue a resume. The working tree and the real registry are
not touched: ABR_REPO is a throwaway copy with the stale date and ABR_STATE_DIR is temporary.
The runner is not serving, so the queued resume never starts a driver.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from live_driver_fix import ERROR

QUESTION = f"Can you explain this error and get a fix?\n\n```\n{ERROR}\n```"
FOLLOW_UP = "Yes, apply the abr2 driver fix {fix_id} and resume the abr2 driver where it left off."


def _ask(question):
    from abr_orchestrator import cli

    reply = cli.ask(question, user_id="live-test", role="developer")
    print(f"===== reply\n{reply}")
    while reply.startswith("approval "):
        approval_id = reply.split()[1]
        print(f"===== approving {approval_id}")
        reply = cli.decide(approval_id, True, user_id="live-test", role="developer")
        print(f"===== after approval\n{reply}")
    return reply


def main():
    tmp = Path(tempfile.mkdtemp())
    repo = tmp / "repo"
    shutil.copytree(ROOT, repo, ignore=shutil.ignore_patterns(".venv", "node_modules", ".git", "__pycache__", "sandbox", "web"))
    shutil.copytree(ROOT / "sandbox" / "skills", repo / "sandbox" / "skills")
    driver = repo / "protocol_runs" / "abr2.py"
    driver.write_text(driver.read_text().replace('"10/13/26"', '"9/21/26"'))
    config = tmp / "orchestrator.yaml"
    config.write_text(
        "model:\n  provider: gateway\n"
        f"  base_url: {os.environ['OPENAI_BASE_URL']}\n"
        "  model_id: openai.gpt-5.6-luna\n  reasoning_effort: medium\n  max_turns: 40\n"
    )
    os.environ.update(ABR_REPO=str(repo), ABR_STATE_DIR=str(tmp / "state"), ABR_ORCHESTRATOR_CONFIG=str(config))

    import abr_runner
    from protocol_runs import abr2
    from utils import checkpoint

    abr_runner.init(tmp / "state")
    checkpoint.save(abr2.ROBOT_IP, leg="forward", protocol=abr2.START_PROTOCOL, phase="launch",
                    error=ERROR.splitlines()[-1], traceback=ERROR)

    _ask(QUESTION)
    fixes = sorted((tmp / "state" / "driver-fixes").glob("*.json"))
    assert fixes, "the orchestrator deployed the driver agent and it proposed a fix"
    assert '"9/21/26"' in driver.read_text(), "nothing is applied before the user says yes"
    _ask(FOLLOW_UP.format(fix_id=fixes[-1].stem))

    fixed = '"9/21/26"' not in driver.read_text() and driver.read_text().count('"10/13/26"') == 2
    queued = abr_runner.query_runs(tmp / "state", "abr2", "queued")["runs"]
    print("===== driver copy fixed:", fixed)
    print("===== queued abr2 runs:", [json.loads(row["params"]) for row in queued])
    assert (ROOT / "protocol_runs" / "abr2.py").read_text().count('"10/13/26"') == 2, "working tree untouched"
    assert fixed, "the fix was applied to the copy"
    assert any(json.loads(row["params"]).get("start") == "resume" for row in queued), "a resume was queued"
    print("ok")


if __name__ == "__main__":
    main()
