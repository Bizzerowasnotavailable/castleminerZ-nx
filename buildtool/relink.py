"""Relink the user's own game assemblies against FNA and the compat assembly."""

from __future__ import annotations

from pathlib import Path

from . import core


def relink(
    assemblies: list[Path],
    workspace: Path,
    output: Path | None = None,
    framework: Path | None = None,
) -> Path:
    workspace = core.ensure_outside_repo(workspace, "The relink workspace")
    fna = workspace / "FNA"
    cecil = workspace / "mono-cecil"
    fna_project = fna / "FNA.Core.csproj"
    fna_dll = fna / "bin" / "Release" / "net8.0" / "FNA.dll"
    cecil_project = cecil / "Mono.Cecil.csproj"
    cecil_dll = cecil / "bin" / "Release" / "net8.0" / "Mono.Cecil.dll"
    cecil_overrides = core.REPO / "tools" / "managed-audit" / "Mono.Cecil.overrides"
    compat_project = core.REPO / "compat" / "managed" / "CastleMinerZ.XnaCompat.csproj"
    relink_project = core.REPO / "tools" / "managed-relinker" / "Cmz.ManagedRelink.csproj"
    compat_build = workspace / "xna-compat-build"
    relink_build = workspace / "managed-relink-build"
    framework = framework or (
        workspace / "mono-nx-sdk-rel-3" / "dotnet_runtime" / "artifacts" / "bin"
        / "runtime" / "net9.0-libnx-Debug-arm64"
    )
    output = output or (workspace.parent / "castleminerz-analysis" / "relinked")

    core.require_dir(framework, f"Missing .NET 9 framework assembly directory: {framework}")
    output.mkdir(parents=True, exist_ok=True)

    for path in [fna_project, cecil_project, compat_project, relink_project, cecil_overrides, *assemblies]:
        core.require_file(path, f"Missing managed relink input: {path}")

    core.require_dotnet_sdk()
    core.dotnet(["build", fna_project, "-c", "Release", "--nologo"])
    core.dotnet(
        [
            "build",
            cecil_project,
            "-c",
            "Release",
            "--nologo",
            "-p:TargetFrameworks=net8.0",
            "-p:EnableSourceControlManagerQueries=false",
            f"-p:CecilOverrides={cecil_overrides}",
        ]
    )
    core.dotnet(
        [
            "build",
            compat_project,
            "-c",
            "Release",
            "--nologo",
            f"-p:FnaPath={fna_dll}",
            f"-p:BaseOutputPath={compat_build / 'bin'}\\",
            f"-p:BaseIntermediateOutputPath={compat_build / 'obj'}\\",
        ]
    )
    compat_dll = compat_build / "bin" / "Release" / "net8.0" / "CastleMinerZ.XnaCompat.dll"

    core.dotnet(
        [
            "build",
            relink_project,
            "-c",
            "Release",
            "--nologo",
            f"-p:MonoCecilPath={cecil_dll}",
            f"-p:BaseOutputPath={relink_build / 'bin'}\\",
            f"-p:BaseIntermediateOutputPath={relink_build / 'obj'}\\",
        ]
    )
    relink_dll = relink_build / "bin" / "Release" / "net8.0" / "Cmz.ManagedRelink.dll"

    core.dotnet(
        [
            relink_dll,
            "--fna",
            fna_dll,
            "--compat",
            compat_dll,
            "--framework",
            framework,
            "--output",
            output,
            *assemblies,
        ]
    )
    return output
