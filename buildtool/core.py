"""Shared helpers: process running, path conversion, hashing, downloads."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_DEVKITPRO = Path("C:/devkitPro")


class BuildError(RuntimeError):
    """A build stage failed. The message is shown to the user unchanged."""


def say(message: str) -> None:
    print(message, flush=True)


def warn(message: str) -> None:
    print(f"WARNING: {message}", flush=True)


def default_workspace() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData/Local")
    return Path(local_app_data) / "Temp" / "opencode" / "castleminerz-deps"


def resolve(path: str | Path) -> Path:
    """Absolute path, symlinks resolved on the final component where possible."""
    return Path(path).expanduser().resolve()


def ensure_outside_repo(path: Path, what: str) -> Path:
    path = resolve(path)
    repo = resolve(REPO)
    if path == repo or repo in path.parents:
        raise BuildError(f"{what} must stay outside the repository.")
    return path


def require_file(path: Path, message: str) -> Path:
    if not path.is_file():
        raise BuildError(message)
    return path


def remove_tree(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
        return
    if path.is_dir():
        shutil.rmtree(path)


def require_dir(path: Path, message: str) -> Path:
    if not path.is_dir():
        raise BuildError(message)
    return path


def run(
    args: list[str | Path],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    check: bool = True,
    capture: bool = False,
    label: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a command, inheriting the terminal unless capture is set."""
    command = [str(a) for a in args]
    environment = None
    if env is not None:
        environment = os.environ.copy()
        environment.update({k: str(v) for k, v in env.items()})
    if not capture:
        say("$ " + " ".join(command))
    result = subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        env=environment,
        text=True,
        capture_output=capture,
    )
    if check and result.returncode != 0:
        detail = ""
        if capture and result.stderr:
            detail = "\n" + result.stderr.strip()
        name = label or command[0]
        raise BuildError(f"{name} failed (exit {result.returncode}).{detail}")
    return result


def capture(args: list[str | Path], *, cwd: Path | None = None) -> str:
    result = run(args, cwd=cwd, capture=True, check=False)
    if result.returncode != 0:
        raise BuildError(
            "Command failed: " + " ".join(str(a) for a in args)
            + f" (exit {result.returncode})"
        )
    return result.stdout.strip()


def git(args: list[str | Path], *, cwd: Path | None = None, check: bool = True) -> str:
    result = run(["git", *args], cwd=cwd, capture=True, check=False)
    if check and result.returncode != 0:
        raise BuildError(
            "git failed: git " + " ".join(str(a) for a in args)
            + (("\n" + result.stderr.strip()) if result.stderr else "")
        )
    return result.stdout.strip()


def hash_file(path: Path, algorithm: str = "SHA256") -> str:
    digest = hashlib.new(algorithm.lower())
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def assert_hash(path: Path, algorithm: str, expected: str) -> None:
    actual = hash_file(path, algorithm)
    if actual.lower() != expected.lower():
        raise BuildError(f"{algorithm} mismatch for {path}. Expected {expected}, got {actual}.")


def download(url: str, destination: Path, algorithm: str, expected: str) -> None:
    """Download to ``destination`` and verify the pinned hash."""
    if destination.is_file():
        assert_hash(destination, algorithm, expected)
        say(f"Verified {destination.name}")
        return

    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".partial")
    if partial.exists():
        partial.unlink()
    request = urllib.request.Request(url, headers={"User-Agent": "castleminerz-nx-buildtool"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as out:
                shutil.copyfileobj(response, out)
            break
        except OSError as error:  # network errors and HTTP failures
            if attempt == 2:
                partial.unlink(missing_ok=True)
                raise BuildError(f"Download failed: {url} ({error})") from error
    assert_hash(partial, algorithm, expected)
    partial.replace(destination)
    say(f"Downloaded and verified {destination.name}")


def assert_safe_zip(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            normalized = name.replace("\\", "/")
            if normalized.startswith("/") or ".." in normalized.split("/"):
                raise BuildError(f"Unsafe path in archive {path}: {name}")


def extract_zip(path: Path, destination: Path) -> None:
    assert_safe_zip(path)
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path) as archive:
        archive.extractall(destination)


def write_text(path: Path, text: str) -> None:
    """UTF-8 without BOM, with LF line endings, as the repository stores text."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def msys_path(path: Path) -> str:
    """Windows path in the MSYS2 form devkitPro's bash understands."""
    text = str(resolve(path)).replace("\\", "/")
    drive, _, rest = text.partition(":/")
    if rest:
        return f"/{drive.lower()}/{rest}"
    return text


def wsl_path(path: Path) -> str:
    result = run(["wsl.exe", "--exec", "wslpath", "-a", "-u", str(resolve(path))], capture=True)
    converted = result.stdout.strip()
    if not converted:
        raise BuildError(f"Could not convert {path} to a WSL path.")
    return converted


def sh_quote(value: str) -> str:
    if "'" in value:
        return "'" + value.replace("'", "'\"'\"'") + "'"
    return "'" + value + "'"


def devkit_bash(devkitpro: Path) -> Path:
    return require_file(
        devkitpro / "msys2" / "usr" / "bin" / "bash.exe",
        f"devkitPro bash was not found at {devkitpro / 'msys2/usr/bin/bash.exe'}",
    )


def dotnet(args: list[str | Path], *, check: bool = True) -> None:
    """Run dotnet, failing with a clear message when the SDK is missing."""
    run(["dotnet", *args], check=check, label="dotnet")


def require_dotnet_sdk() -> None:
    result = run(["dotnet", "--list-sdks"], capture=True, check=False)
    if result.returncode != 0 or not result.stdout.strip():
        raise BuildError(
            "The .NET SDK was not found on PATH. Install the .NET 8 SDK, or put a "
            "local SDK on PATH before running this step. See docs/installation.md."
        )


def python_executable() -> str:
    return sys.executable or "python"
