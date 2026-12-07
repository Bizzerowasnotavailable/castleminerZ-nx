"""Compile the project-authored replacement effects with the .NET compiler."""

from __future__ import annotations

from pathlib import Path

from . import core

EXPECTED_EFFECTS = 10


def build_effects(workspace: Path, output: Path | None = None) -> None:
    workspace = core.ensure_outside_repo(workspace, "Effect compiler outputs")
    output = core.ensure_outside_repo(output or (workspace / "replacement-effects"), "Effect compiler outputs")
    core.require_dotnet_sdk()

    build = workspace / "effect-compiler-build"
    compiler_dir = build / "bin" / "Release" / "net8.0"
    if not (compiler_dir / "Cmz.EffectCompiler.dll").is_file():
        core.dotnet(
            [
                "build",
                core.REPO / "tools" / "effect-compiler" / "Cmz.EffectCompiler.csproj",
                "-c",
                "Release",
                "--nologo",
                f"-p:BaseOutputPath={build / 'bin'}\\",
                f"-p:BaseIntermediateOutputPath={build / 'obj'}\\",
            ]
        )

    # The compiler P/Invokes d3dx9_43.dll from the DirectX June 2010 runtime,
    # which needs d3dcompiler_43.dll. The loader checks the application
    # directory first, so the workspace copies are used without installing
    # anything. Both are needed beside the compiler.
    d3dx = workspace / "d3dx9"
    if (d3dx / "d3dx9_43.dll").is_file():
        for runtime in sorted(d3dx.glob("*.dll")):
            target = compiler_dir / runtime.name
            target.write_bytes(runtime.read_bytes())

    sources = sorted((core.REPO / "shaders" / "effects").glob("*.fx"))
    if len(sources) != EXPECTED_EFFECTS:
        raise core.BuildError(
            f"Expected {EXPECTED_EFFECTS} project-authored effects, found {len(sources)}."
        )
    output.mkdir(parents=True, exist_ok=True)
    compiler = compiler_dir / "Cmz.EffectCompiler.dll"
    for source in sources:
        destination = output / (source.stem + ".fxb")
        result = core.run(["dotnet", compiler, source, destination], check=False)
        if result.returncode != 0:
            raise core.BuildError(f"Effect compilation failed: {source.name}")
    core.say(f"Compiled {len(sources)} project-authored replacement effects in {output}")
