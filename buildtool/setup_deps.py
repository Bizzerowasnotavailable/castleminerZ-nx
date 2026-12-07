"""Fetch and verify the pinned dependency checkouts and archives."""

from __future__ import annotations

import json
import tarfile
from pathlib import Path

from . import core


def _load_lock() -> dict:
    path = core.REPO / "dependencies.lock.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _git(args: list[str | Path], cwd: Path | None = None, check: bool = True) -> str:
    return core.git(args, cwd=cwd, check=check)


def setup_dependencies(
    workspace: Path,
    verify_only: bool = False,
    install_wsl_dotnet: bool = False,
) -> None:
    lock = _load_lock()
    workspace = core.ensure_outside_repo(workspace, "The dependency workspace")
    workspace.mkdir(parents=True, exist_ok=True)

    for dependency in lock["gitDependencies"]:
        path = workspace / dependency["directory"]
        if not (path / ".git").exists():
            if verify_only:
                raise core.BuildError(f"Missing Git dependency: {path}")
            path.mkdir(parents=True, exist_ok=True)
            _git(["-C", path, "init"])
            _git(["-C", path, "remote", "add", "origin", dependency["url"]])

        origin = _git(["-C", path, "remote", "get-url", "origin"])
        expected = dependency["url"].rstrip("/").removesuffix(".git")
        if origin.rstrip("/").removesuffix(".git").lower() != expected.lower():
            raise core.BuildError(f"Unexpected origin for {dependency['name']}: {origin}")

        head = _git(["-C", path, "rev-parse", "--verify", "-q", "HEAD"], check=False)
        if head != dependency["commit"]:
            if verify_only:
                raise core.BuildError(
                    f"{dependency['name']} is at {head or '(none)'}; expected {dependency['commit']}."
                )
            tracked = _git(["-C", path, "status", "--porcelain", "--untracked-files=no"], check=False)
            if tracked:
                raise core.BuildError(
                    f"{dependency['name']} has tracked changes; refusing to change revisions."
                )
            _git(["-C", path, "fetch", "--depth", "1", "origin", dependency["commit"]])
            _git(["-C", path, "checkout", "--detach", dependency["commit"]])

        if dependency.get("recursive"):
            if not verify_only:
                _git(["-C", path, "submodule", "update", "--init", "--recursive", "--depth", "1"])
            status = _git(["-C", path, "submodule", "status", "--recursive"], check=False)
            missing = [line for line in status.splitlines() if line.startswith("-")]
            if missing:
                raise core.BuildError(f"{dependency['name']} has uninitialized submodules.")
        core.say(f"Verified {dependency['name']} at {dependency['commit']}")

    for archive in lock["archives"]:
        archive_path = workspace / archive["file"]
        core.download(archive["url"], archive_path, "SHA256", archive["sha256"])
        destination = workspace / archive["extractTo"]
        if not destination.is_dir():
            if verify_only:
                raise core.BuildError(f"Missing extracted dependency: {destination}")
            core.extract_zip(archive_path, destination)
            core.say(f"Extracted {archive['name']}")
        for required in archive["requiredFiles"]:
            required_path = destination / required
            core.require_file(
                required_path,
                f"{archive['name']} extraction is incomplete: missing {required}",
            )

    if install_wsl_dotnet:
        dotnet = lock["wslDotnet"]
        archive_path = workspace / dotnet["file"]
        destination = workspace / dotnet["extractTo"]
        executable = destination / "dotnet"
        if not executable.is_file():
            if verify_only:
                core.download(dotnet["url"], archive_path, "SHA512", dotnet["sha512"])
                raise core.BuildError(f"Missing WSL .NET SDK at {destination}")
            core.download(dotnet["url"], archive_path, "SHA512", dotnet["sha512"])
            if destination.exists():
                raise core.BuildError(
                    f"Incomplete WSL .NET directory exists at {destination}; inspect it before removing it."
                )
            destination.mkdir(parents=True)
            # tar.exe ships with Windows and handles .tar.gz without extra tools.
            core.run(["tar", "-xzf", archive_path, "-C", destination], label="tar")

        wsl_executable = core.wsl_path(executable)
        result = core.run(
            [
                "wsl.exe",
                "--exec",
                "env",
                "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1",
                wsl_executable,
                "--version",
            ],
            capture=True,
            check=False,
        )
        version = result.stdout.strip()
        if result.returncode != 0 or version != dotnet["version"]:
            raise core.BuildError(f"Expected WSL .NET {dotnet['version']}, got '{version}'.")
        core.say(f"Verified WSL .NET SDK {version}")

    core.say(f"Dependency workspace is ready: {workspace}")
