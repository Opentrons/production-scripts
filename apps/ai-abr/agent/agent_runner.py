import asyncio
import glob
import os
import re
import shlex
import threading
import traceback
from datetime import datetime
from pathlib import Path

from agents import Runner
from agents.run import RunConfig
from agents.sandbox import SandboxRunConfig
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient
from openai.types.responses import ResponseTextDeltaEvent
import requests, shutil, json

from abr_runner.runner import _repo
from agent import agent_model, agent_setup, build_prompts
from agent.activity import note_detail, recorded
from agent.artifact_lock import artifacts_locked
from agent.workspace import workspace
from database import database
from logs import log
from logs.token_count import calculate_cost
from logs.artifact_cache import ensure_artifacts

EXAMPLE_DIR = Path(__file__).resolve().parent
_DEFAULT_SANDBOX_DIR = EXAMPLE_DIR.parent / "sandbox"
_DEFAULT_SKILLS_DIR = _DEFAULT_SANDBOX_DIR / "skills"
_DEFAULT_LOGS_DIR = _DEFAULT_SANDBOX_DIR / "logs"
_DEFAULT_SUMMARIES_DIR = _DEFAULT_SANDBOX_DIR / "summaries"
HOST_REPO_DIR = _DEFAULT_SANDBOX_DIR
HOST_SKILLS_DIR = _DEFAULT_SKILLS_DIR
LOGS_DIR = _DEFAULT_LOGS_DIR
ERROR_AGENT_MAX_TURNS = 50
RELEASE_CHANGE_AGENT_MAX_TURNS = 30
# Triage, create, and up to three attachments; the SDK default of 10 can end before the attachments.
JIRA_AGENT_MAX_TURNS = 30
GENERAL_AGENT_MAX_TURNS = 30
SUMMARY_AGENT_MAX_TURNS = 100
DASHBOARD_AGENT_MAX_TURNS = 30
DRIVER_AGENT_MAX_TURNS = 40
CUSTOM_DRIVER_AGENT_MAX_TURNS = 60
SUMMARIES_DIR = _DEFAULT_SUMMARIES_DIR


def _sandbox_dir() -> Path:
    return HOST_REPO_DIR if HOST_REPO_DIR != _DEFAULT_SANDBOX_DIR else _repo() / "sandbox"


def _skills_dir() -> Path:
    if HOST_SKILLS_DIR != _DEFAULT_SKILLS_DIR:
        return HOST_SKILLS_DIR
    candidate = _sandbox_dir() / "skills"
    return candidate if candidate.is_dir() else _DEFAULT_SKILLS_DIR


def _summaries_dir() -> Path:
    return SUMMARIES_DIR if SUMMARIES_DIR != _DEFAULT_SUMMARIES_DIR else _sandbox_dir() / "summaries"


def _safe_protocol_name(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\n\r]+', " ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-")
    if not cleaned:
        cleaned = "unknown-protocol"
    # Leave room for " YYYY-MM-DD HH-MM-SS-NNNN.md".
    if len(cleaned) > 200:
        cleaned = cleaned[:200].rstrip(" .-")
    return cleaned or "unknown-protocol"


def _run_clock(run_log: dict) -> datetime:
    for key in ("completedAt", "startedAt", "createdAt"):
        raw = run_log.get(key)
        if not isinstance(raw, str) or not raw.strip():
            continue
        try:
            when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            continue
        if when.tzinfo is not None:
            when = when.astimezone()
        return when
    return datetime.now().astimezone()


def _protocol_name_from_run(run_log: dict, fallback: str | None) -> str:
    if fallback and fallback.strip():
        return fallback.strip()
    protocol = run_log.get("protocol")
    if isinstance(protocol, dict):
        meta = protocol.get("metadata")
        if isinstance(meta, dict):
            for key in ("protocolName", "protocol_name"):
                value = meta.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
        files = protocol.get("files")
        if isinstance(files, list):
            for entry in files:
                if isinstance(entry, dict):
                    filename = entry.get("name")
                    if isinstance(filename, str) and filename.strip():
                        return Path(filename).stem
    return "unknown-protocol"


def reserve_summary_path(
    protocol_name: str,
    when: datetime,
    directory: Path | None = None,
) -> Path:
    """
    Reserve a markdown path that no other run can claim.

    The name is the protocol, the local date, and the local time. If that
    file already exists, a numeric suffix is added until the create is exclusive.
    """
    folder = directory or _summaries_dir()
    folder.mkdir(parents=True, exist_ok=True)
    safe = _safe_protocol_name(protocol_name)
    stamp = when.strftime("%Y-%m-%d %H-%M-%S")
    n = 1
    while True:
        suffix = "" if n == 1 else f"-{n}"
        path = folder / f"{safe} {stamp}{suffix}.md"
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            n += 1
            continue
        os.close(fd)
        return path


def _summary_identity(protocol_name: str | None, root: Path | None = None) -> tuple[str, datetime]:
    root = root or _sandbox_dir()
    run_log_path = root / "logs" / "latest" / "run_log.json"
    run_log: dict = {}
    if run_log_path.exists():
        try:
            loaded = json.loads(run_log_path.read_text())
            if isinstance(loaded, dict):
                run_log = loaded
        except json.JSONDecodeError:
            run_log = {}
    return _protocol_name_from_run(run_log, protocol_name), _run_clock(run_log)


def _note(rec, line: str) -> None:
    if rec is not None and line:
        note_detail(rec.get("id"), line)


async def _open_session(root: Path):
    session = await UnixLocalSandboxClient().create(manifest=agent_setup.sandbox_manifest(root))
    await session.start()
    return session


async def _close_session(session) -> None:
    try:
        await session.aclose()
    except Exception:
        traceback.print_exc()


async def summary_agent(
    robot_ip: str, protocol_name: str | None = None, *, trigger: str | None = None
) -> str:
    """
    Run the summary agent.

    Writes one new markdown file under sandbox/summaries named with the
    protocol, date, and time. An existing file is never reused.

    Runs in its own workspace, so any number of these can run at once.
    """
    async with recorded("summary", robot_ip, trigger=trigger) as rec:
        async with workspace(robot_ip, need_image=True) as root:
            sandbox = _sandbox_dir()
            name, when = _summary_identity(protocol_name, root)
            summary_path = reserve_summary_path(name, when)
            # The agent writes inside its workspace; the file is copied to summary_path afterwards.
            output_path = f"summaries/{summary_path.name}"
            (root / "summaries").mkdir()
            print(f"summary file: {output_path}", flush=True)

            prompt = build_prompts.build_summary_prompt(output_path)
            chat_id = database.create_chat(title="Summary analysis")
            database.add_message(chat_id, "user", prompt)
            if rec is not None:
                rec["chat_id"] = chat_id

            session = await _open_session(root)
            try:
                result = Runner.run_streamed(
                    agent_setup.build_summary_agent(agent_model.get(), root, _skills_dir()),
                    prompt,
                    run_config=RunConfig(
                        sandbox=SandboxRunConfig(session=session),
                        workflow_name="Summary analysis",
                    ),
                    max_turns=SUMMARY_AGENT_MAX_TURNS,
                )
                async for event in result.stream_events():
                    if event.type == "raw_response_event" and isinstance(
                        event.data, ResponseTextDeltaEvent
                    ):
                        print(event.data.delta, end="", flush=True)
                        _note(rec, event.data.delta)
                print(flush=True)
            finally:
                await _close_session(session)
                written = root / output_path
                if written.is_file() and written.read_text().strip():
                    shutil.copyfile(written, summary_path)
            if rec is not None:
                try:
                    rec["output_ref"] = summary_path.relative_to(sandbox).as_posix()
                except ValueError:
                    rec["output_ref"] = summary_path.name
            result.summary_path = summary_path
            return result


def start_summary_agent(robot_ip: str, protocol_name: str | None = None) -> None:
    """
    Run the summary agent off the protocol loop.

    Returns immediately. A failure in the agent is logged and does not
    propagate to the Playwright run.
    """
    def _run() -> None:
        try:
            result = asyncio.run(summary_agent(robot_ip, protocol_name))
            usage = getattr(getattr(result, "context_wrapper", None), "usage", None)
            if usage is not None:
                calculate_cost(usage)
        except Exception:
            print("summary agent failed; protocol loop continues", flush=True)
            traceback.print_exc()

    threading.Thread(target=_run, name="summary-agent", daemon=True).start()


async def error_agent(robot_ip: str, chat_id: str | None = None, *, trigger: str | None = None) -> str:
    """
    Run the error agent. It diagnoses from the collected evidence and does not touch the display.
    """
    async with recorded("error", robot_ip, trigger=trigger) as rec:
        async with artifacts_locked():
            return await _error_agent(robot_ip, chat_id, rec)


async def _error_agent(robot_ip: str, chat_id: str | None, rec) -> str:
    await ensure_artifacts(robot_ip, need_image=True)

    sandbox = _sandbox_dir()
    (sandbox / "logs").mkdir(parents=True, exist_ok=True)
    prompt = build_prompts.build_error_prompt()
    chat_id, input_messages = build_prompts.build_input(chat_id, prompt)
    if rec is not None:
        rec["chat_id"] = chat_id

    client = UnixLocalSandboxClient()
    session = await client.create(manifest=agent_setup.sandbox_manifest(sandbox))
    await session.start()

    result = Runner.run_streamed(
        agent_setup.build_error_agent(agent_model.get(), sandbox, _skills_dir()),
        input_messages,
        run_config=RunConfig(
            sandbox=SandboxRunConfig(session=session),
            workflow_name="Error analysis",
        ),
        max_turns=ERROR_AGENT_MAX_TURNS,
    )
    assistant_parts: list[str] = []
    async for event in result.stream_events():
        if event.type == "raw_response_event" and isinstance(
            event.data, ResponseTextDeltaEvent
        ):
            print(event.data.delta, end="", flush=True)
            assistant_parts.append(event.data.delta)
            _note(rec, event.data.delta)
        elif event.type == "agent_updated_stream_event":
            print(f"\n[agent] {event.new_agent.name}", flush=True)
        elif event.type == "run_item_stream_event":
            if event.name == "tool_called":
                raw = getattr(event.item, "raw_item", None)
                tool_name = getattr(raw, "name", None) or type(event.item).__name__
                print(f"\n[tool_called] {tool_name}", flush=True)
            elif event.name == "tool_output":
                raw = getattr(event.item, "raw_item", None)
                tool_name = getattr(raw, "name", None) or "tool"
                output = getattr(event.item, "output", None)
                preview = str(output)
                if len(preview) > 500:
                    preview = preview[:500] + "…"
                print(f"\n[tool_output] {tool_name}: {preview}", flush=True)
    print(flush=True)

    assistant_text = "".join(assistant_parts)
    if assistant_text:
        database.add_message(chat_id, "assistant", assistant_text)

    print(f"chat_id={chat_id}", flush=True)
    return chat_id


async def release_change_agent(
    error: str,
    release: str,
    context: str = "",
    robot_ip: str = "",
    *,
    trigger: str | None = None,
) -> str:
    """Relate a failure to release notes, commits, and diffs from GitHub MCP."""
    from agent import github_mcp

    async with recorded("release_change", robot_ip, trigger=trigger) as rec:
        prompt = build_prompts.build_release_change_prompt(error, release, context)
        chat_id = database.create_chat(title=f"Release change: {release}")
        database.add_message(chat_id, "user", prompt)
        if rec is not None:
            rec["chat_id"] = chat_id

        parts: list[str] = []
        async with github_mcp.server() as server:
            result = Runner.run_streamed(
                agent_setup.build_release_change_agent(agent_model.release_change_model(), server),
                prompt,
                run_config=RunConfig(workflow_name="Release-change analysis"),
                max_turns=RELEASE_CHANGE_AGENT_MAX_TURNS,
            )
            async for event in result.stream_events():
                if event.type == "raw_response_event" and isinstance(event.data, ResponseTextDeltaEvent):
                    print(event.data.delta, end="", flush=True)
                    parts.append(event.data.delta)
                    _note(rec, event.data.delta)
        print(flush=True)
        text = str(result.final_output or "".join(parts)).strip()
        database.add_message(chat_id, "assistant", text)
        if rec is not None:
            rec["output_ref"] = text[:500]
        return text


async def jira_agent(robot_ip: str, *, trigger: str | None = None) -> str:
    """
    Run the Jira agent.

    Runs in its own workspace, so it can run beside other agents.
    """
    async with recorded("jira", robot_ip, trigger=trigger) as rec:
        async with workspace(robot_ip, need_image=False) as root:
            prompt = build_prompts.build_jira_prompt()
            chat_id = database.create_chat(title="Jira ticket")
            database.add_message(chat_id, "user", prompt)
            if rec is not None:
                rec["chat_id"] = chat_id

            session = await _open_session(root)
            try:
                result = Runner.run_streamed(
                    agent_setup.build_jira_agent(agent_model.get(), root, _skills_dir()),
                    prompt,
                    run_config=RunConfig(
                        sandbox=SandboxRunConfig(session=session),
                        workflow_name="Jira ticket",
                    ),
                    max_turns=JIRA_AGENT_MAX_TURNS,
                )
                parts: list[str] = []
                async for event in result.stream_events():
                    if event.type == "raw_response_event" and isinstance(
                        event.data, ResponseTextDeltaEvent
                    ):
                        print(event.data.delta, end="", flush=True)
                        parts.append(event.data.delta)
                        _note(rec, event.data.delta)
                print(flush=True)
            finally:
                await _close_session(session)
            if rec is not None:
                found = re.search(r"RQA-\d+", "".join(parts))
                if found:
                    rec["output_ref"] = found.group(0)
            return result

async def file_jira(robot_ip: str) -> None:
    """Run the Jira agent from a driver. A failure is logged so the driver still resets the robot."""
    try:
        await jira_agent(robot_ip)
    except Exception:
        print("jira agent failed; protocol loop continues", flush=True)
        traceback.print_exc()


def _on_dashboard(robot_ip: str) -> bool:
    try:
        targets = requests.get(f"http://{robot_ip}:9223/json/list", timeout=1).json()
    except requests.RequestException:
        return False
    if not isinstance(targets, list):
        return False
    pages = [
        str(item.get("url", ""))
        for item in targets
        if isinstance(item, dict) and item.get("type") == "page"
    ]
    return any("#/dashboard" in url for url in pages) and not any(
        "#/runs/" in url for url in pages
    )


async def _stop_when_dashboard(robot_ip: str, result) -> None:
    while not result.is_complete:
        if _on_dashboard(robot_ip):
            result.cancel()
            return
        await asyncio.sleep(0.5)


def _tool_dirs() -> list[str]:
    """Places npm puts global CLIs. A systemd service has a minimal PATH that misses most of them."""
    home = Path.home()
    repo = _repo()
    dirs = [
        home / ".local" / "bin",
        home / ".npm-global" / "bin",
        Path("/usr/local/bin"),
        Path("/opt/homebrew/bin"),
        Path("/usr/bin"),
        repo / ".node" / "bin",
        repo / "node_modules" / ".bin",
        EXAMPLE_DIR.parent / ".node" / "bin",
        EXAMPLE_DIR.parent / "node_modules" / ".bin",
        Path("/opt/abr/node_modules/.bin"),
    ]
    for pattern in ("/home/*/.local/bin", "/home/*/.npm-global/bin", "/home/*/.nvm/versions/node/*/bin",
                    "/opt/*/bin", "/usr/local/lib/node_modules/.bin"):
        dirs += sorted(Path(p) for p in glob.glob(pattern))
    return [str(d) for d in dirs if d.is_dir()]


def ensure_playwright_cli() -> str:
    """
    Return the playwright-cli path and put its directory (and node's) on this process's PATH.

    The sandbox copies the process environment, so the agent's own shell finds the CLI too.
    ABR_PLAYWRIGHT_CLI overrides the search.
    """
    cli = os.environ.get("ABR_PLAYWRIGHT_CLI") or shutil.which("playwright-cli")
    searched = _tool_dirs()
    if cli is None:
        cli = shutil.which("playwright-cli", path=os.pathsep.join(searched))
    if cli is None:
        raise RuntimeError(
            "playwright-cli not found on PATH or in "
            + ", ".join(searched)
            + ". Install it with: npm install -g @playwright/cli, or set ABR_PLAYWRIGHT_CLI."
        )
    # The CLI is a node script (#!/usr/bin/env node), so node must resolve too.
    extra = [str(Path(cli).parent)]
    if shutil.which("node") is None:
        node = shutil.which("node", path=os.pathsep.join([str(Path(cli).parent), *searched]))
        if node is None:
            raise RuntimeError(f"playwright-cli is at {cli}, but node is not on PATH or in {searched}")
        extra.append(str(Path(node).parent))
    current = os.environ.get("PATH", "").split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join([d for d in extra if d not in current] + current)
    return cli


async def _attach_odd(session, cdp_url: str) -> asyncio.subprocess.Process:
    """Attach playwright-cli in the agent's jail. Its daemon lives until the returned process is killed."""
    cli = ensure_playwright_cli()
    return await agent_setup.keep_open(session, shlex.join([cli, "attach", f"--cdp={cdp_url}"]))


async def dashboard_agent(robot_ip: str, *, trigger: str | None = None):
    """
    Tap the display until it is #/dashboard, then this run is cancelled.
    Caller must not be attached to the ODD. ``utils.page.ensure_dashboard`` spawns
    another one if this run ends anywhere else.
    """
    async with recorded("dashboard", robot_ip, trigger=trigger) as rec:
        return await _dashboard_agent(robot_ip, rec)


async def _dashboard_agent(robot_ip: str, rec):
    sandbox = _sandbox_dir()
    agent = agent_setup.build_dashboard_agent(agent_model.get(), sandbox, _skills_dir())
    prompt = build_prompts.build_dashboard_prompt()
    return await _odd_agent(robot_ip, rec, "Return to dashboard", agent, prompt, watch=_stop_when_dashboard)


async def screen_agent(robot_ip: str, goal: str, *, trigger: str | None = None):
    """
    Tap the display until ``goal`` holds (usually: a control the driver waits for is visible).
    Caller must not be attached to the ODD. ``utils.launch`` retries its step afterwards.
    """
    async with recorded("screen", robot_ip, trigger=trigger) as rec:
        sandbox = _sandbox_dir()
        agent = agent_setup.build_screen_agent(agent_model.get(), sandbox, _skills_dir())
        result = await _odd_agent(robot_ip, rec, "Fix the screen", agent, goal)
        if rec is not None:
            rec["output_ref"] = str(result.final_output or "")[:500]
        return result


async def _odd_agent(robot_ip: str, rec, title: str, agent, prompt: str, *, watch=None):
    """Run a touchscreen agent attached to the robot's display. ``watch(robot_ip, result)`` may cancel it."""
    chat_id = database.create_chat(title=title)
    database.add_message(chat_id, "user", prompt)
    if rec is not None:
        rec["chat_id"] = chat_id

    sandbox = _sandbox_dir()
    client = UnixLocalSandboxClient()
    session = await client.create(manifest=agent_setup.sandbox_manifest(sandbox))
    await session.start()
    daemon = await _attach_odd(session, f"http://{robot_ip}:9223")
    watcher = None
    try:
        result = Runner.run_streamed(
            agent,
            prompt,
            run_config=RunConfig(
                sandbox=SandboxRunConfig(session=session),
                workflow_name=title,
            ),
            max_turns=DASHBOARD_AGENT_MAX_TURNS,
        )
        if watch is not None:
            watcher = asyncio.create_task(watch(robot_ip, result))
        async for event in result.stream_events():
            if event.type == "raw_response_event" and isinstance(
                event.data, ResponseTextDeltaEvent
            ):
                print(event.data.delta, end="", flush=True)
                _note(rec, event.data.delta)
        print(flush=True)
        return result
    finally:
        if watcher is not None:
            watcher.cancel()
            try:
                await watcher
            except asyncio.CancelledError:
                pass
        try:
            await session.exec("playwright-cli", "detach")
        except Exception:
            traceback.print_exc()
        if daemon.returncode is None:
            daemon.kill()
        await daemon.wait()


async def driver_agent(robot_ip: str, root: Path, prompt: str, *, trigger: str | None = None) -> str:
    """
    Edit the copy of the driver code in ``root`` to fix one error. Returns the agent's explanation.

    ``abr_orchestrator.driver_fixes`` prepares ``root``, diffs it, and applies it after approval.
    """
    async with recorded("driver", robot_ip, trigger=trigger) as rec:
        chat_id = database.create_chat(title="Driver fix")
        database.add_message(chat_id, "user", prompt)
        if rec is not None:
            rec["chat_id"] = chat_id
        session = await _open_session(root)
        parts: list[str] = []
        try:
            result = Runner.run_streamed(
                agent_setup.build_driver_agent(agent_model.get(), root, _skills_dir()),
                prompt,
                run_config=RunConfig(
                    sandbox=SandboxRunConfig(session=session),
                    workflow_name="Driver fix",
                ),
                max_turns=DRIVER_AGENT_MAX_TURNS,
            )
            async for event in result.stream_events():
                if event.type == "raw_response_event" and isinstance(
                    event.data, ResponseTextDeltaEvent
                ):
                    print(event.data.delta, end="", flush=True)
                    parts.append(event.data.delta)
                    _note(rec, event.data.delta)
            print(flush=True)
        finally:
            await _close_session(session)
        text = str(result.final_output or "".join(parts)).strip()
        database.add_message(chat_id, "assistant", text)
        return text


async def custom_driver_agent(
    robot_ip: str, root: Path, prompt: str, *, odd: bool, allow_code: bool, check, trigger: str | None = None
) -> str:
    """
    Write a custom driver in ``root`` from a brief, on GPT 6.1 Terra. Returns the agent's explanation.

    ``abr_orchestrator.driver_builds`` prepares ``root``, reads the result, and saves it.
    ``check()`` validates the result as saving would; the agent calls it as ``check_driver``.
    With ``odd`` the session is attached to the touchscreen.
    """
    from agents import function_tool

    def check_driver() -> str:
        """Check custom_driver.json or custom_driver.py the way saving it will. Returns ok or the first problem."""
        try:
            check()
            return "ok"
        except ValueError as exc:
            return str(exc)

    async with recorded("custom_driver", robot_ip, trigger=trigger) as rec:
        chat_id = database.create_chat(title="Custom driver")
        database.add_message(chat_id, "user", prompt)
        if rec is not None:
            rec["chat_id"] = chat_id
        session = await _open_session(root)
        parts: list[str] = []
        try:
            if odd:
                await _attach_odd(session, f"http://{robot_ip}:9223")
            agent = agent_setup.build_custom_driver_agent(
                agent_model.on_host(agent_model.TERRA), root, _skills_dir(),
                odd=odd, allow_code=allow_code, tools=[function_tool(check_driver)],
            )
            result = Runner.run_streamed(
                agent,
                prompt,
                run_config=RunConfig(sandbox=SandboxRunConfig(session=session), workflow_name="Custom driver"),
                max_turns=CUSTOM_DRIVER_AGENT_MAX_TURNS,
            )
            async for event in result.stream_events():
                if event.type == "raw_response_event" and isinstance(event.data, ResponseTextDeltaEvent):
                    parts.append(event.data.delta)
                    _note(rec, event.data.delta)
        finally:
            if odd:
                try:
                    await session.exec("playwright-cli", "detach")
                except Exception:
                    traceback.print_exc()
            await _close_session(session)
        text = str(result.final_output or "".join(parts)).strip()
        database.add_message(chat_id, "assistant", text)
        return text


async def general_agent(robot_ip: str, prompt: str | None = None, *, trigger: str | None = None) -> str:
    """
    Run the general agent.

    ``prompt`` is the human command for the ODD. Pass it from the CLI;
    if omitted, ``build_general_prompt`` asks on stdin.
    """
    async with recorded("general", robot_ip, trigger=trigger) as rec:
        prompt = build_prompts.build_general_prompt(prompt)
        chat_id = database.create_chat(title="General agent")
        database.add_message(chat_id, "user", prompt)
        if rec is not None:
            rec["chat_id"] = chat_id

        sandbox = _sandbox_dir()
        client = UnixLocalSandboxClient()
        session = await client.create(manifest=agent_setup.sandbox_manifest(sandbox))
        await session.start()

        result = Runner.run_streamed(
            agent_setup.build_general_agent(agent_model.get(), sandbox, _skills_dir()),
            prompt,
            run_config=RunConfig(
                sandbox=SandboxRunConfig(session=session),
                workflow_name="General agent",
            ),
            max_turns=GENERAL_AGENT_MAX_TURNS,
        )
        async for event in result.stream_events():
            if event.type == "raw_response_event" and isinstance(
                event.data, ResponseTextDeltaEvent
            ):
                print(event.data.delta, end="", flush=True)
                _note(rec, event.data.delta)
        print(flush=True)
        return result