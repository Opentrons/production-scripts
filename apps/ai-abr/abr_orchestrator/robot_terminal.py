"""Relay between a browser terminal and `ssh -tt root@<robot>` running under a local PTY."""

from __future__ import annotations

import asyncio
import codecs
import contextlib
import fcntl
import os
import pty
import signal
import struct
import termios


def ssh_argv(ip: str) -> list[str]:
    return ["ssh", "-tt", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "StrictHostKeyChecking=no", f"root@{ip}"]


def _size(value, default: int) -> int:
    return min(max(value, 1), 1000) if isinstance(value, int) else default


async def relay(argv: list[str], browser) -> None:
    """Run until the shell exits or the browser leaves. `browser` is a Starlette WebSocket."""
    master, slave = pty.openpty()
    try:
        proc = await asyncio.create_subprocess_exec(*argv, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    except OSError as exc:
        os.close(master)
        await browser.send_json({"type": "error", "message": f"could not start ssh: {exc}"})
        return
    finally:
        os.close(slave)

    loop = asyncio.get_running_loop()
    chunks: asyncio.Queue[bytes] = asyncio.Queue()

    def readable() -> None:
        try:
            data = os.read(master, 65536)
        except OSError:
            data = b""
        if not data:
            loop.remove_reader(master)
        chunks.put_nowait(data)

    loop.add_reader(master, readable)

    async def to_browser() -> None:
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        while data := await chunks.get():
            await browser.send_json({"type": "output", "data": decoder.decode(data)})

    async def to_shell() -> None:
        with contextlib.suppress(Exception):
            while True:
                message = await browser.receive_json()
                if message.get("type") == "input" and isinstance(message.get("data"), str):
                    os.write(master, message["data"].encode())
                elif message.get("type") == "resize":
                    rows, cols = _size(message.get("rows"), 24), _size(message.get("cols"), 80)
                    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    output, inputs = asyncio.ensure_future(to_browser()), asyncio.ensure_future(to_shell())
    try:
        done, _ = await asyncio.wait({output, inputs}, return_when=asyncio.FIRST_COMPLETED)
        if output in done:
            code = await proc.wait()
            if code == 255:
                await browser.send_json({"type": "error", "message": "SSH to the robot failed"})
            await browser.send_json({"type": "exit", "code": code})
    finally:
        output.cancel()
        inputs.cancel()
        loop.remove_reader(master)
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.send_signal(signal.SIGHUP)
            try:
                await asyncio.wait_for(proc.wait(), 2)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                await proc.wait()
        os.close(master)
