"""python tests/live_driver_fix.py

Live check, not part of the offline suite: the real driver agent on the real model fixes the
abr2 Date Added error from a copy of the code, reading the real robot (GET only). The working
tree is not touched: ABR_REPO points at a throwaway copy with abr2's dates set back to 9/21/26.
"""

import asyncio
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

ERROR = """Traceback (most recent call last):
  File "/opt/abr/main.py", line 23, in <module>
    asyncio.run(mod.run(hours=MODES[args.mode]))
  File "/opt/abr/protocol_runs/abr2.py", line 32, in run
    await launch.run()
  File "/opt/abr/utils/launch.py", line 27, in run
    row = await protocol_row(
        self.page, self.protocol_name, self.date_added, timeout=0
    )
  File "/opt/abr/utils/page.py", line 131, in protocol_row
    raise LookupError(f"no {name!r} row with Date Added {date_added!r}")
LookupError: no 'PCR Protocol with TC Auto Sealing Lid' row with Date Added '9/21/26'"""


def main():
    repo = Path(tempfile.mkdtemp()) / "repo"
    for folder in ("protocol_runs", "utils"):
        shutil.copytree(ROOT / folder, repo / folder, ignore=shutil.ignore_patterns("__pycache__"))
    driver = repo / "protocol_runs" / "abr2.py"
    driver.write_text(driver.read_text().replace('"10/13/26"', '"9/21/26"'))
    os.environ["ABR_REPO"] = str(repo)
    os.environ["ABR_STATE_DIR"] = tempfile.mkdtemp()

    from abr_orchestrator import driver_fixes
    from protocol_runs import abr2
    from utils import checkpoint

    checkpoint.save(abr2.ROBOT_IP, leg="forward", protocol=abr2.START_PROTOCOL, phase="launch",
                    step=f"the {abr2.START_PROTOCOL!r} row with Date Added '9/21/26'", error=ERROR.splitlines()[-1])
    fix = asyncio.run(driver_fixes.propose("abr2", abr2.ROBOT_IP, ERROR, trigger="live-test"))
    print("\n===== explanation\n" + fix["explanation"])
    print("===== diff\n" + fix["diff"])
    print("===== compile errors:", fix["compile_errors"], "fix_id:", fix["fix_id"])
    assert (ROOT / "protocol_runs" / "abr2.py").read_text().count('"10/13/26"') == 2, "working tree untouched"
    assert '"9/21/26"' in driver.read_text(), "propose does not write the repo"
    assert fix["fix_id"], "expected a fix"
    assert '+            "10/13/26",' in fix["diff"], "forward date fixed"
    assert '+        Launch(page, REVERSE_PROTOCOL, "10/13/26"' in fix["diff"], "reverse date fixed too"
    done = driver_fixes.apply(fix["fix_id"], "live-test")
    assert done["files"] == ["protocol_runs/abr2.py"], done
    assert driver.read_text().count('"10/13/26"') == 2 and '"9/21/26"' not in driver.read_text()
    print("ok: proposed, applied to the copy, working tree untouched")


if __name__ == "__main__":
    main()
