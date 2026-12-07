"""Ensure `rg` is on PATH for UnixLocal agent sandboxes."""

from __future__ import annotations

import os
import platform
import shutil
import stat
import tarfile
import tempfile
import urllib.request
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_DEFAULT_BIN = _REPO / "sandbox" / "bin"
_RG_VERSION = "14.1.1"
_RELEASE = f"https://github.com/BurntSushi/ripgrep/releases/download/{_RG_VERSION}"


def _default_bin() -> Path:
    raw = os.environ.get("ABR_REPO", "").strip()
    return (Path(raw) / "sandbox" / "bin") if raw else _DEFAULT_BIN


def _prepend_path(directory: Path) -> None:
    entry = str(directory)
    current = os.environ.get("PATH", "").split(os.pathsep)
    if entry not in current:
        os.environ["PATH"] = os.pathsep.join([entry, *[p for p in current if p]])


def _usable(path: str | Path | None) -> Path | None:
    if path is None:
        return None
    candidate = Path(path).expanduser()
    if not candidate.is_file() or not os.access(candidate, os.X_OK):
        return None
    # Darwin seatbelt denies /Applications; Cursor ships an rg there that the
    # host can see but the sandbox shell cannot run.
    if "/Applications/" in candidate.as_posix():
        return None
    return candidate.resolve()


def _asset_name() -> str:
    system = platform.system()
    machine = platform.machine()
    if system == "Darwin":
        arch = "aarch64" if machine == "arm64" else "x86_64"
        return f"ripgrep-{_RG_VERSION}-{arch}-apple-darwin.tar.gz"
    if system == "Linux":
        arch = "aarch64" if machine in ("aarch64", "arm64") else "x86_64"
        return f"ripgrep-{_RG_VERSION}-{arch}-unknown-linux-gnu.tar.gz"
    raise RuntimeError(f"unsupported platform for bundled ripgrep: {system} {machine}")


def _download(bin_dir: Path) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    asset = _asset_name()
    url = f"{_RELEASE}/{asset}"
    dest = bin_dir / "rg"
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / asset
        # urlretrieve has no timeout; GitHub from some networks hangs ~90s then
        # disconnects, or a proxy returns HTTP 404. Either surfaces in chat.
        try:
            with urllib.request.urlopen(url, timeout=15) as resp, archive.open("wb") as out:
                out.write(resp.read())
        except Exception as exc:
            raise RuntimeError(f"failed to download ripgrep from {url}: {exc}") from exc
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(tmp)
        found = next(Path(tmp).rglob("rg"), None)
        if found is None or not found.is_file():
            raise RuntimeError(f"ripgrep archive {asset} did not contain an rg binary")
        shutil.copy2(found, dest)
    dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return dest.resolve()


def ensure_ripgrep(*, bin_dir: Path | None = None) -> str:
    """
    Return an absolute `rg` path and put its directory on this process's PATH.

    The sandbox copies the process environment, so agent shells see `rg` too.
    Order: ABR_RG, existing sandbox/bin/rg, a non-/Applications PATH hit, else
    download the pinned release into sandbox/bin.
    """
    bin_dir = (bin_dir or _default_bin()).resolve()
    override = _usable(os.environ.get("ABR_RG"))
    if override is not None:
        _prepend_path(override.parent)
        return str(override)

    bundled = _usable(bin_dir / "rg")
    if bundled is not None:
        _prepend_path(bin_dir)
        return str(bundled)

    search_dirs = [
        *[Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p],
        Path.home() / ".local" / "bin",
        Path("/opt/homebrew/bin"),
        Path("/usr/local/bin"),
        Path("/usr/bin"),
        bin_dir,
    ]
    for directory in search_dirs:
        located = _usable(directory / "rg")
        if located is not None:
            _prepend_path(located.parent)
            return str(located)

    downloaded = _download(bin_dir)
    _prepend_path(bin_dir)
    return str(downloaded)
