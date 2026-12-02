"""python tests/test_ripgrep.py"""

import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils import ripgrep


def _exe(path: Path):
    path.write_text("#!/bin/sh\necho ripgrep\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _with_env(path: str, fn, *, abr_rg: str | None = None):
    saved = {k: os.environ.get(k) for k in ("PATH", "ABR_RG")}
    os.environ["PATH"] = path
    os.environ.pop("ABR_RG", None)
    if abr_rg is not None:
        os.environ["ABR_RG"] = abr_rg
    try:
        return fn()
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def test_abr_rg_override():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        _exe(bin_dir / "rg")
        rg = str((bin_dir / "rg").resolve())

        def check():
            assert ripgrep.ensure_ripgrep(bin_dir=bin_dir / "unused") == rg
            assert shutil.which("rg") == rg

        _with_env("/usr/bin:/bin", check, abr_rg=rg)


def test_uses_bundled_bin():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        _exe(bin_dir / "rg")

        def check():
            assert ripgrep.ensure_ripgrep(bin_dir=bin_dir) == str((bin_dir / "rg").resolve())
            assert shutil.which("rg") == str((bin_dir / "rg").resolve())

        _with_env("/usr/bin:/bin", check)


def test_skips_applications_path():
    with tempfile.TemporaryDirectory() as tmp:
        apps = Path(tmp) / "Applications" / "Cursor.app" / "bin"
        apps.mkdir(parents=True)
        _exe(apps / "rg")
        real = Path(tmp) / "real"
        real.mkdir()
        _exe(real / "rg")

        def check():
            # which finds Applications first; ensure must skip it and use real.
            os.environ["PATH"] = f"{apps}{os.pathsep}{real}{os.pathsep}/usr/bin:/bin"
            assert ripgrep.ensure_ripgrep(bin_dir=Path(tmp) / "missing") == str((real / "rg").resolve())

        _with_env(f"{apps}{os.pathsep}/usr/bin:/bin", check)


def test_download_when_missing():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        fake = Path(tmp) / "downloaded-rg"
        _exe(fake)

        def fake_download(dest: Path) -> Path:
            dest.mkdir(parents=True, exist_ok=True)
            target = dest / "rg"
            shutil.copy2(fake, target)
            target.chmod(target.stat().st_mode | stat.S_IEXEC)
            return target.resolve()

        real_download = ripgrep._download
        ripgrep._download = fake_download
        try:

            def check():
                assert ripgrep.ensure_ripgrep(bin_dir=bin_dir) == str((bin_dir / "rg").resolve())
                assert (bin_dir / "rg").is_file()

            _with_env("/usr/bin:/bin", check)
        finally:
            ripgrep._download = real_download


def test_download_error_names_the_url():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"

        def boom(dest: Path) -> Path:
            raise RuntimeError("failed to download ripgrep from https://github.com/example/rg.tgz: HTTP Error 404: Not Found")

        real_download = ripgrep._download
        ripgrep._download = boom
        try:

            def check():
                try:
                    ripgrep.ensure_ripgrep(bin_dir=bin_dir)
                except RuntimeError as exc:
                    assert "HTTP Error 404" in str(exc)
                    assert "github.com" in str(exc)
                else:
                    raise AssertionError("expected download failure")

            _with_env("/usr/bin:/bin", check)
        finally:
            ripgrep._download = real_download


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")


if __name__ == "__main__":
    main()
