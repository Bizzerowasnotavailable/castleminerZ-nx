"""Icon conversion through the small .NET helper.

elf2nro needs a 256x256 JPEG. System.Drawing does the bicubic scale, exactly as
the PowerShell build did, so the hbmenu icon stays pixel-identical. The helper
lives in tools/icon-converter and is built on demand, like the effect compiler.
"""

from __future__ import annotations

from pathlib import Path

from . import core


def build_converter(workspace: Path) -> Path:
    build = workspace / "icon-converter-build"
    dll = build / "bin" / "Release" / "net8.0-windows" / "Cmz.IconConverter.dll"
    if dll.is_file():
        return dll
    core.require_dotnet_sdk()
    core.dotnet(
        [
            "build",
            core.REPO / "tools" / "icon-converter" / "Cmz.IconConverter.csproj",
            "-c",
            "Release",
            "--nologo",
            f"-p:BaseOutputPath={build / 'bin'}\\",
            f"-p:BaseIntermediateOutputPath={build / 'obj'}\\",
        ]
    )
    core.require_file(dll, f"The icon converter did not build: {dll}")
    return dll


def convert(source: Path, destination: Path, workspace: Path) -> None:
    core.require_file(source, f"-Icon must name an image file: {source}")
    dll = build_converter(workspace)
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = core.run(["dotnet", dll, source, destination], check=False)
    if result.returncode != 0:
        raise core.BuildError(f"Could not convert the icon: {source.name}")
