"""Prepare a private SD folder from the user's own STFS package."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from . import core
from .build_game import build_game
from .icons import convert as convert_icon
from .nativedeps import build_native_dependencies
from .setup_deps import setup_dependencies
from .verify import verify_install

MANIFEST_DESCRIPTION = (
    "Private NRO (with its processed game assemblies embedded) and the matching "
    "package. Do not redistribute."
)
HOST_TOOL_SOURCES = ("stfs.cpp", "stfs_devoptab.cpp", "game_image.cpp", "package_search.cpp")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _in_directory(path: Path, directory: Path) -> bool:
    path = core.resolve(path)
    directory = core.resolve(directory)
    return path == directory or directory in path.parents


def _build_host_tools(workspace: Path) -> str:
    """Build cmztool and the parser test with WSL's host g++, then run the test."""
    host_build = workspace / "cmz-host-tools"
    host_build.mkdir(parents=True, exist_ok=True)
    wsl_build = core.wsl_path(host_build)
    common: list[str | Path] = [
        "-std=c++17", "-O2", "-Wall", "-Wextra", "-Wpedantic",
        "-I", core.wsl_path(core.REPO / "include"),
    ]
    common += [core.wsl_path(core.REPO / "source" / name) for name in HOST_TOOL_SOURCES]

    tool = f"{wsl_build}/cmztool"
    tests = f"{wsl_build}/stfs_tests"
    result = core.run(
        ["wsl.exe", "--exec", "g++", *common, core.wsl_path(core.REPO / "tools" / "cmztool.cpp"), "-o", tool],
        check=False,
    )
    if result.returncode != 0:
        raise core.BuildError(
            "Host tool build failed. Install g++ in WSL, or supply a Windows -CmzTool executable."
        )
    result = core.run(
        ["wsl.exe", "--exec", "g++", *common, core.wsl_path(core.REPO / "tests" / "stfs_tests.cpp"), "-o", tests],
        check=False,
    )
    if result.returncode != 0:
        raise core.BuildError("Host parser test build failed.")
    # The synthetic parser test creates a temporary file in its cwd.
    result = core.run(["wsl.exe", "--cd", wsl_build, "--exec", tests], check=False)
    if result.returncode != 0:
        raise core.BuildError("Host parser tests failed.")
    # A WSL path on purpose: it is passed back to wsl.exe, never to Windows.
    return tool


def _package_tool(
    command: str,
    package: Path,
    cmztool: Path | None,
    wsl_tool: str | None,
    internal_path: str | None = None,
    destination: Path | None = None,
) -> None:
    arguments: list[str | Path] = [command]
    if cmztool is not None:
        arguments = [str(cmztool), command, package]
        if command == "extract":
            arguments += [internal_path, destination]
        result = core.run(arguments, check=False)
    else:
        assert wsl_tool is not None
        arguments = ["wsl.exe", "--exec", wsl_tool, command, core.wsl_path(package)]
        if command == "extract":
            assert destination is not None
            arguments += [internal_path, core.wsl_path(destination)]
        result = core.run(arguments, check=False)
    if result.returncode != 0:
        raise core.BuildError(
            f"cmztool {command} failed. Supply the supported CastleMiner Z LIVE/STFS package; "
            "no installation was produced."
        )


def _god_relative_path(package: Path) -> str:
    """The GOD-style folder <title ID>/<content type>/<file> the host searches."""
    header = package.open("rb").read(0x364)
    if len(header) < 0x364:
        raise core.BuildError("The package header is truncated.")
    title_id = int.from_bytes(header[0x360:0x364], "big")
    content_type = int.from_bytes(header[0x344:0x348], "big")
    return f"{title_id:08X}\\{content_type:08X}\\{package.name}"


def _export_package_icon(package: Path, destination: Path, workspace: Path) -> bool:
    """Extract the package thumbnail and scale it to the hbmenu JPEG."""
    header = package.open("rb").read(0x571A + 0x4000)
    for size_offset, data_offset in ((0x1712, 0x171A), (0x1716, 0x571A)):
        size = int.from_bytes(header[size_offset:size_offset + 4], "big")
        if size <= len(PNG_SIGNATURE) or size > 0x4000:
            continue
        if data_offset + size > len(header):
            continue
        if header[data_offset:data_offset + len(PNG_SIGNATURE)] != PNG_SIGNATURE:
            continue
        thumbnail = destination.with_name("package-icon.png")
        thumbnail.write_bytes(header[data_offset:data_offset + size])
        try:
            convert_icon(thumbnail, destination, workspace)
        except core.BuildError:
            # A damaged thumbnail is skipped instead of failing the build.
            thumbnail.unlink(missing_ok=True)
            continue
        thumbnail.unlink(missing_ok=True)
        return True
    return False


def prepare(
    package: Path,
    output_root: Path | None = None,
    workspace: Path | None = None,
    devkitpro: Path = core.DEFAULT_DEVKITPRO,
    cmztool: Path | None = None,
    icon: Path | None = None,
    dependencies_ready: bool = False,
) -> Path:
    workspace = core.resolve(workspace or core.default_workspace())
    devkitpro = core.resolve(devkitpro)
    package = core.resolve(package)
    stage = workspace / "cmz-game-stage"

    output_root = core.resolve(output_root or (workspace / "prepared-sd"))

    for path in (workspace, output_root):
        if _in_directory(path, core.REPO):
            raise core.BuildError(
                "The dependency workspace and prepared SD output must stay outside the repository."
            )
    if _in_directory(output_root, stage):
        raise core.BuildError("OutputRoot must not be inside cmz-game-stage; game builds replace that directory.")
    if _in_directory(workspace, output_root):
        raise core.BuildError("OutputRoot must not contain the dependency workspace.")
    if _in_directory(package, stage):
        raise core.BuildError("The input package must not be inside cmz-game-stage; game builds replace that directory.")
    if not package.is_file():
        raise core.BuildError("-Package must name a single LIVE/STFS package file, not a directory.")
    if output_root.exists():
        raise core.BuildError(
            f"OutputRoot already exists: {output_root}. Choose a new directory; "
            "existing installations are never overwritten."
        )
    if icon is not None:
        icon = core.resolve(icon)
        if not icon.is_file():
            raise core.BuildError("-Icon must name an image file.")
    if cmztool is not None:
        cmztool = core.resolve(cmztool)
        if not cmztool.is_file():
            raise core.BuildError("-CmzTool must name a built host cmztool executable.")

    wsl_tool: str | None = None
    if cmztool is None:
        wsl_tool = _build_host_tools(workspace)

    # Reject wrong/unsupported packages before downloading dependencies or
    # compiling game code. verify checks structure/layout, not Xbox signatures.
    _package_tool("verify", package, cmztool, wsl_tool)
    package_hash = core.hash_file(package)
    if not dependencies_ready:
        setup_dependencies(workspace, install_wsl_dotnet=True)
        build_native_dependencies(devkitpro, workspace)

    # A unique run directory prevents a failed build from packaging stale
    # outputs. Keep it on failure for diagnostics; never modify a live SD.
    run = workspace / f"cmz-prepare-{uuid.uuid4().hex}"
    originals = run / "original-managed"
    build_output = run / "build"
    sd = run / "sd"
    originals.mkdir(parents=True)
    (sd / "switch").mkdir(parents=True)
    for name in ("CastleMinerZ.exe", "DNA.Common.dll"):
        _package_tool("extract", package, cmztool, wsl_tool, f"584E07D1/{name}", originals / name)

    god_relative = _god_relative_path(package)

    if icon is None:
        package_icon = run / "icon.jpg"
        if _export_package_icon(package, package_icon, workspace):
            icon = package_icon
            core.say("Using the icon from the package header as the hbmenu icon.")
        else:
            core.warn(
                "The package header has no usable icon; hbmenu will show its default icon. "
                "Pass -Icon to choose one."
            )

    build_game(
        managed_source=originals,
        workspace=workspace,
        devkitpro=devkitpro,
        output_directory=build_output,
        icon=icon,
    )

    nro = build_output / "castleminerz.nro"
    if not nro.is_file():
        raise core.BuildError(f"Game build did not produce an NRO. Private diagnostics: {run}")
    (sd / "switch" / "castleminerz.nro").write_bytes(nro.read_bytes())
    god_destination = sd / "switch" / "castleminerz" / "game" / god_relative
    god_destination.parent.mkdir(parents=True, exist_ok=True)
    god_destination.write_bytes(package.read_bytes())

    records = []
    for relative, full_path in (
        ("switch/castleminerz.nro", sd / "switch" / "castleminerz.nro"),
        (
            "switch/castleminerz/game/" + god_relative.replace("\\", "/"),
            god_destination,
        ),
    ):
        if not full_path.is_file() or full_path.stat().st_size == 0:
            raise core.BuildError(
                f"Missing build output: {relative}. No complete installation was produced. "
                f"Private diagnostics: {run}"
            )
        records.append(
            {
                "path": relative,
                "length": full_path.stat().st_size,
                "sha256": core.hash_file(full_path),
            }
        )
    if records[1]["sha256"].lower() != package_hash.lower():
        raise core.BuildError(
            "The input package changed during preparation. No installation was published; "
            "retry with a stable package file."
        )

    manifest = {
        "format": 1,
        "description": MANIFEST_DESCRIPTION,
        "files": records,
    }
    manifest_path = sd / "switch" / "castleminerz" / "build-manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, indent=4, ensure_ascii=False).replace("\n", "\r\n") + "\r\n"
    manifest_path.write_bytes(text.encode("utf-8"))

    verify_install(sd)

    # Publish only after all outputs pass verification. An absent destination
    # also prevents accidental merges with old packages, saves or overrides.
    output_root.parent.mkdir(parents=True, exist_ok=True)
    if output_root.exists():
        raise core.BuildError(f"OutputRoot appeared during the build: {output_root}")
    sd.replace(output_root)
    core.say(f"Prepared private SD folder: {output_root}")
    core.say(
        "Copy switch\\castleminerz.nro and the switch\\castleminerz folder to your SD card "
        "(or the Eden SDMC directory)."
    )
    core.say("Do not mix NROs from other builds with this package, or publish these outputs.")
    return output_root
