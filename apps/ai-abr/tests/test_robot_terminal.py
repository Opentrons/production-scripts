"""python tests/test_robot_terminal.py"""

import asyncio
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from abr_orchestrator.robot_terminal import relay, ssh_argv


class Browser:
    """A fake browser socket. Reading past `bye()` raises, like a disconnect."""

    def __init__(self):
        self.inputs: asyncio.Queue = asyncio.Queue()
        self.sent = []

    async def send_json(self, message):
        self.sent.append(message)

    async def receive_json(self):
        message = await self.inputs.get()
        if message is None:
            raise ConnectionError("browser left")
        return message

    def type(self, text):
        self.inputs.put_nowait({"type": "input", "data": text})

    def output(self):
        return "".join(m["data"] for m in self.sent if m["type"] == "output")

    async def wait_for(self, pattern, timeout=5):
        for _ in range(int(timeout / 0.02)):
            found = re.search(pattern, self.output())
            if found:
                return found
            await asyncio.sleep(0.02)
        raise AssertionError(f"{pattern!r} never appeared in {self.output()!r}")


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


async def _session():
    browser = Browser()
    task = asyncio.ensure_future(relay(["sh", "-i"], browser))
    browser.type("echo pid=$$ sum=$((40+2))\n")
    pid = int((await browser.wait_for(r"pid=(\d+) sum=42")).group(1))
    browser.inputs.put_nowait({"type": "resize", "cols": 101, "rows": 33})
    browser.type("stty size\n")
    await browser.wait_for(r"33 101")
    assert _alive(pid)
    browser.inputs.put_nowait(None)
    await asyncio.wait_for(task, 5)
    assert not _alive(pid), "the shell outlives the browser"
    assert not any(m["type"] == "exit" for m in browser.sent)


async def _exit():
    browser = Browser()
    task = asyncio.ensure_future(relay(["sh", "-i"], browser))
    browser.type("exit 3\n")
    await asyncio.wait_for(task, 5)
    assert browser.sent[-1] == {"type": "exit", "code": 3}, browser.sent[-1]


async def _no_binary():
    browser = Browser()
    await relay(["/nonexistent/ssh"], browser)
    assert browser.sent[0]["type"] == "error", browser.sent


def main():
    assert ssh_argv("10.0.0.2")[:2] == ["ssh", "-tt"] and ssh_argv("10.0.0.2")[-1] == "root@10.0.0.2"
    assert "BatchMode=yes" in ssh_argv("x")
    asyncio.run(_session())
    asyncio.run(_exit())
    asyncio.run(_no_binary())
    print("ok")


if __name__ == "__main__":
    main()
