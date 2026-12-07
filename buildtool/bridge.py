"""WSL wrapper scripts for the Windows devkitA64 executables."""

from __future__ import annotations

from pathlib import Path

from . import core

TEMPLATE = """#!/bin/bash
translated=()
for arg in "$@"; do
    case "$arg" in
        /*) translated+=("$(wslpath -w "$arg")") ;;
        *) translated+=("$arg") ;;
    esac
done
exec "__EXECUTABLE__" "${translated[@]}"
"""


def create_bridge(devkitpro: Path, workspace: Path) -> None:
    compiler_bin = devkitpro / "devkitA64" / "bin"
    core.require_dir(compiler_bin, f"devkitA64 was not found at {compiler_bin}")
    output = workspace / "wsl-devkita64-bin"
    output.mkdir(parents=True, exist_ok=True)

    executables = sorted(compiler_bin.glob("aarch64-none-elf-*.exe"))
    if not executables:
        raise core.BuildError(f"No aarch64-none-elf executables were found in {compiler_bin}")
    for executable in executables:
        wsl_executable = core.wsl_path(executable)
        core.write_text(
            output / executable.stem,
            TEMPLATE.replace("__EXECUTABLE__", wsl_executable),
        )

    assembler = f"{core.wsl_path(output)}/aarch64-none-elf-as"
    result = core.run(["wsl.exe", "--exec", assembler, "--version"], capture=True, check=False)
    if result.returncode != 0:
        raise core.BuildError("The WSL devkitA64 bridge failed its assembler smoke test.")
    first_line = result.stdout.strip().splitlines()
    if first_line:
        core.say(first_line[0])
    core.say(f"Created WSL devkitA64 bridge: {output}")
