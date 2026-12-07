"""Build the Switch FNA3D and FAudio static libraries."""

from __future__ import annotations

from pathlib import Path

from . import core
from .patches import apply_patches


def _switch_cmake(
    devkitpro: Path, source: Path, options: list[str], clean: bool
) -> None:
    core.require_file(source / "CMakeLists.txt", f"Dependency source is missing: {source}")
    build = source / "build-switch"
    if clean and build.exists():
        core.remove_tree(build)

    msys_devkit = core.msys_path(devkitpro)
    msys_source = core.msys_path(source)
    command = (
        "set -e; "
        f"export DEVKITPRO='{msys_devkit}'; "
        f"export DEVKITA64='{msys_devkit}/devkitA64'; "
        f"export PATH='{msys_devkit}/tools/bin:{msys_devkit}/devkitA64/bin:/usr/bin:$PATH'; "
        f"cd '{msys_source}'; "
        f"cmake -S . -B build-switch -DCMAKE_TOOLCHAIN_FILE='{msys_devkit}/cmake/Switch.cmake' "
        "-DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF "
        + " ".join(options)
        + "; cmake --build build-switch --parallel 4"
    )
    result = core.run([core.devkit_bash(devkitpro), "-lc", command], check=False)
    if result.returncode != 0:
        raise core.BuildError(
            f"Switch dependency build failed in {source} (exit {result.returncode})"
        )


def build_native_dependencies(devkitpro: Path, workspace: Path, clean: bool = False) -> None:
    workspace = core.ensure_outside_repo(workspace, "The dependency workspace")
    for dependency in ("FNA3D", "MojoShader", "FAudio"):
        apply_patches(workspace, dependency)
    core.devkit_bash(devkitpro)

    _switch_cmake(
        devkitpro,
        workspace / "FNA3D",
        ["-DBUILD_SDL3=OFF", "-DTRACING_SUPPORT=OFF", "-DMOJOSHADER_STATIC_SPIRVCROSS=OFF"],
        clean,
    )
    # The game's music and ambience are xWMA. FFMPEG_WMA_DECODING (patches/faudio)
    # decodes them with the devkitPro switch-ffmpeg port's libavcodec; anything it
    # cannot open plays as timed silence. SILENT_WMA_DECODING is the decoder-free
    # fallback; switch it off explicitly because an older build directory may
    # have it cached.
    avcodec_header = devkitpro / "portlibs" / "switch" / "include" / "libavcodec" / "avcodec.h"
    if not avcodec_header.is_file():
        raise core.BuildError(
            f"switch-ffmpeg is not installed ({avcodec_header} is missing). "
            "Install it with: pacman -S switch-ffmpeg"
        )
    _switch_cmake(
        devkitpro,
        workspace / "FAudio",
        [
            "-DBUILD_SDL3=OFF",
            "-DBUILD_TESTS=OFF",
            "-DBUILD_UTILS=OFF",
            "-DSILENT_WMA_DECODING=OFF",
            "-DFFMPEG_WMA_DECODING=ON",
        ],
        clean,
    )

    outputs = (
        workspace / "FNA3D" / "build-switch" / "libFNA3D.a",
        workspace / "FNA3D" / "build-switch" / "libmojoshader.a",
        workspace / "FAudio" / "build-switch" / "libFAudio.a",
    )
    for output in outputs:
        core.require_file(output, f"Expected static library was not produced: {output}")
        core.say(f"Built {output} ({core.hash_file(output)})")
