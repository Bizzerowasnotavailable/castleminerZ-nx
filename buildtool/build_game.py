"""Build the development NRO from the user's own game assemblies."""

from __future__ import annotations

import re
from pathlib import Path

from . import core
from .bridge import create_bridge
from .effects import build_effects
from .icons import convert as convert_icon
from .patches import apply_patches
from .relink import relink

RUNTIME_HOST_FILES = (
    "main.cpp",
    "graphics_backend.cpp",
    "graphics_backend.h",
    "sdl_paths.cpp",
    "host_paths.h",
    "local_profile.cpp",
    "local_profile.h",
    "perf_monitor.cpp",
    "perf_monitor.h",
    "sdl_audio_hooks.cpp",
    "sdl_audio_hooks.h",
    "switch_audio.cpp",
    "switch_audio.h",
    "saltynx_fps.c",
    "saltynx_fps.h",
)
NATIVE_SOURCE_FILES = (
    "stfs.cpp",
    "stfs_devoptab.cpp",
    "game_image.cpp",
    "package_search.cpp",
    "cmz_root_devoptab.cpp",
    "cmz_rust.cpp",
)

# These SDL2 entry points exist only in the Android, WinRT and Apple builds of
# SDL. The Switch static library does not export them, but mono-aot-cross keeps
# every DllImport of the assembly alive, so they must resolve to managed stubs.
FNA_PLATFORM_STUBS = (
    "SDL_AndroidBackButton",
    "SDL_AndroidGetActivity",
    "SDL_AndroidGetExternalStoragePath",
    "SDL_AndroidGetExternalStorageState",
    "SDL_AndroidGetInternalStoragePath",
    "SDL_AndroidGetJNIEnv",
    "SDL_AndroidRequestPermission",
    "SDL_AndroidShowToast",
    "SDL_GDKRunApp",
    "SDL_GetAndroidSDKVersion",
    "SDL_iPhoneSetAnimationCallback",
    "SDL_iPhoneSetEventPump",
    "SDL_IsAndroidTV",
    "SDL_IsChromebook",
    "SDL_IsDeXMode",
    "SDL_RenderGetD3D11Device",
    "SDL_RenderGetD3D9Device",
    "SDL_SetWindowsMessageHook",
    "SDL_UIKitRunApp",
    "SDL_WinRTGetDeviceFamily",
    "SDL_WinRTRunApp",
)

WRAPPER_SOURCES = ("perf_monitor.cpp", "sdl_audio_hooks.cpp", "switch_audio.cpp")
WRAPPER_DEFINITION = re.compile(r"\b__wrap_(\w+)\s*(?:\(|=\s*\{)")
WRAPPER_CHECK = re.compile(r"^CMZ_(?:CHECK|INTERNAL|DATA)_WRAPPER\((\w+)\);", re.MULTILINE)
AOT_SYMBOL = re.compile(r"Linking symbol: '([^']+)'")


def _write_script(path: Path, lines: list[str]) -> None:
    core.write_text(path, "\n".join(lines) + "\n")


def _illink_script(
    wsl_mono_root: str, wsl_illink_runner: str, host_path: str, wsl_dotnet_root: str, wsl_aot: str
) -> list[str]:
    return [
        "#!/bin/bash",
        "set -euo pipefail",
        "export DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1",
        "export DOTNET_CLI_TELEMETRY_OPTOUT=1",
        "export DOTNET_NOLOGO=1",
        f"export DOTNET_ROOT={core.sh_quote(wsl_dotnet_root)}",
        f"export PATH={core.sh_quote(host_path)}",
        f"export MONO_NX_ROOT={core.sh_quote(wsl_mono_root)}",
        f"cd {core.sh_quote(wsl_aot)}",
        "ILLINK=$MONO_NX_ROOT/artifacts/bin/Mono.Linker/Debug/net9.0/illink.dll",
        "ILLINK_CFG=$MONO_NX_ROOT/src/mono/System.Private.CoreLib/src/ILLink/ILLink.Descriptors.xml",
        "ILLINK_CFG1=$MONO_NX_ROOT/src/mono/System.Private.CoreLib/src/ILLink/ILLink.LinkAttributes.xml",
        "LIB_ROOT=$MONO_NX_ROOT/artifacts/bin/mono/libnx.arm64.Debug/",
        "FRAMEWORK_ROOT=$MONO_NX_ROOT/artifacts/bin/runtime/net9.0-libnx-Debug-arm64/",
        "rm -rf output",
        'dotnet "$ILLINK" -x "$ILLINK_CFG" -x "$ILLINK_CFG1" \\',
        "    --feature System.Resources.UseSystemResourceKeys true \\",
        '    -d "$LIB_ROOT" -d "$FRAMEWORK_ROOT" -d managed/link-input \\',
        "    --trim-mode link \\",
        "    -a managed/link-input/CastleMinerZ.exe all \\",
        "    -a managed/link-input/DNA.Common.dll \\",
        "    -a managed/link-input/FNA.dll \\",
        "    -a managed/link-input/CastleMinerZ.XnaCompat.dll",
    ]


def _aot_script(
    wsl_mono_root: str, host_path: str, wsl_dotnet_root: str, wsl_aot: str, wsl_runtime_pack: str
) -> list[str]:
    runtime_argument = core.sh_quote(wsl_runtime_pack)
    invocation = f"    if ! \"$MONO_COMPILER\" --path=output/ --path={runtime_argument} \\"
    return [
        "#!/bin/bash",
        "set -euo pipefail",
        "export DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1",
        "export DOTNET_CLI_TELEMETRY_OPTOUT=1",
        "export DOTNET_NOLOGO=1",
        f"export DOTNET_ROOT={core.sh_quote(wsl_dotnet_root)}",
        f"export PATH={core.sh_quote(host_path)}",
        f"export MONO_NX_ROOT={core.sh_quote(wsl_mono_root)}",
        f"cd {core.sh_quote(wsl_aot)}",
        "MONO_COMPILER=$MONO_NX_ROOT/artifacts/bin/mono/linux.x64.Debug/cross/linux-x64/libnx-arm64/mono-aot-cross",
        ": > mono_aot.log",
        "shopt -s nullglob",
        "for file in output/*.dll output/*.exe; do",
        '    EXTRA_AOT=""',
        '    if [[ "$file" == "output/System.Private.CoreLib.dll" ]]; then',
        '        EXTRA_AOT=",ntrampolines=16384"',
        "    fi",
        invocation,
        '        --aot=full,static,direct-icalls,direct-pinvoke,tool-prefix=aarch64-linux-gnu-"$EXTRA_AOT" "$file" >> mono_aot.log 2>&1; then',
        '        echo "AOT failed for $file" >&2',
        "        tail -40 mono_aot.log >&2",
        "        exit 1",
        "    fi",
        "done",
        'if grep -q "Failed to load" mono_aot.log; then',
        '    echo "AOT reported assembly or method load failures:" >&2',
        '    grep "Failed to load" mono_aot.log >&2',
        "    exit 1",
        "fi",
    ]


def _collect_wrappers() -> tuple[list[str], list[str]]:
    wrapped: set[str] = set()
    checked: set[str] = set()
    for name in WRAPPER_SOURCES:
        text = (core.REPO / "runtime-probe" / "native" / name).read_text(encoding="utf-8")
        wrapped.update(WRAPPER_DEFINITION.findall(text))
        checked.update(WRAPPER_CHECK.findall(text))
    return sorted(wrapped), sorted(checked)


def build_game(
    managed_source: Path,
    workspace: Path | None = None,
    devkitpro: Path = core.DEFAULT_DEVKITPRO,
    output_directory: Path | None = None,
    icon: Path | None = None,
) -> Path:
    workspace = core.ensure_outside_repo(workspace or core.default_workspace(), "The game build workspace")
    devkitpro = core.resolve(devkitpro)
    output_directory = core.resolve(output_directory or core.REPO)
    managed_source = core.resolve(managed_source)

    mono_source = workspace / "mono-nx"
    sdk = workspace / "mono-nx-sdk-rel-3"
    mono_root = sdk / "dotnet_runtime"
    icu_root = sdk / "icu" / "libnx"
    dotnet_root = workspace / "dotnet-9-linux"
    bridge = workspace / "wsl-devkita64-bin"
    stage = workspace / "cmz-game-stage"
    stage_marker = stage / ".cmz-game-stage"
    stage_aot = stage / "native" / "aot"
    runtime_pack = mono_root / "artifacts" / "bin" / "runtime" / "net9.0-libnx-Debug-arm64"
    core_lib = mono_root / "artifacts" / "bin" / "mono" / "libnx.arm64.Debug" / "System.Private.CoreLib.dll"

    apply_patches(workspace, "mono-nx")

    for required in (
        mono_source / ".git",
        mono_root / "artifacts" / "bin" / "mono" / "linux.x64.Debug" / "cross" / "linux-x64"
        / "libnx-arm64" / "mono-aot-cross",
        icu_root / "lib" / "libicuuc.a",
        runtime_pack / "mscorlib.dll",
        core_lib,
        dotnet_root / "dotnet",
        managed_source / "CastleMinerZ.exe",
        managed_source / "DNA.Common.dll",
        core.devkit_bash(devkitpro),
    ):
        if not required.exists():
            raise core.BuildError(f"Missing game build prerequisite: {required}. See docs/toolchain.md.")

    if stage.exists():
        if not stage_marker.is_file():
            raise core.BuildError(f"Refusing to replace unrecognized staging directory: {stage}")
        core.remove_tree(stage)
    stage.mkdir(parents=True)
    core.write_text(stage_marker, "Generated by buildtool\n")

    tracked = core.git(["ls-files", "native/aot", "native/shared"], cwd=mono_source)
    if not tracked:
        raise core.BuildError("Could not enumerate the pinned mono-nx native host sources.")
    for relative in tracked.splitlines():
        source = mono_source / relative
        destination = stage / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())

    stage_source = stage_aot / "source"
    (stage_source / "main.c").unlink(missing_ok=True)
    for name in RUNTIME_HOST_FILES:
        (stage_source / name).write_bytes((core.REPO / "runtime-probe" / "native" / name).read_bytes())
    for name in NATIVE_SOURCE_FILES:
        (stage_source / name).write_bytes((core.REPO / "source" / name).read_bytes())
    stage_include = stage_aot / "include" / "cmz"
    stage_include.mkdir(parents=True, exist_ok=True)
    for header in (core.REPO / "include" / "cmz").glob("*.hpp"):
        (stage_include / header.name).write_bytes(header.read_bytes())

    if icon is not None:
        convert_icon(core.resolve(icon), stage_aot / "icon.jpg", workspace)

    fna_project = workspace / "FNA" / "FNA.Core.csproj"
    fna_dll = workspace / "FNA" / "bin" / "Release" / "net8.0" / "FNA.dll"
    compat_project = core.REPO / "compat" / "managed" / "CastleMinerZ.XnaCompat.csproj"
    compat_build = workspace / "xna-compat-build"
    compat_dll = compat_build / "bin" / "Release" / "net8.0" / "CastleMinerZ.XnaCompat.dll"
    for path in (fna_project, compat_project):
        core.require_file(path, f"Missing managed compatibility prerequisite: {path}. See docs/toolchain.md.")

    apply_patches(workspace, "FNA")
    build_effects(workspace)

    core.require_dotnet_sdk()
    core.dotnet(["build", fna_project, "-c", "Release", "--nologo"])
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

    game_managed = stage_aot / "managed" / "game"
    relink(
        [managed_source / "CastleMinerZ.exe", managed_source / "DNA.Common.dll"],
        workspace,
        game_managed,
    )

    cecil_dll = workspace / "mono-cecil" / "bin" / "Release" / "net8.0" / "Mono.Cecil.dll"
    prep_project = core.REPO / "tools" / "managed-aot-prep" / "Cmz.ManagedAotPrep.csproj"
    prep_build = workspace / "managed-aot-prep-build"
    for path in (cecil_dll, prep_project):
        core.require_file(path, f"Missing AOT preparation prerequisite: {path}. See docs/toolchain.md.")

    core.dotnet(
        [
            "build",
            prep_project,
            "-c",
            "Release",
            "--nologo",
            f"-p:MonoCecilPath={cecil_dll}",
            f"-p:BaseOutputPath={prep_build / 'bin'}\\",
            f"-p:BaseIntermediateOutputPath={prep_build / 'obj'}\\",
        ]
    )
    prep_dll = prep_build / "bin" / "Release" / "net8.0" / "Cmz.ManagedAotPrep.dll"
    refs = stage_aot / "managed" / "refs"
    refs.mkdir(parents=True, exist_ok=True)
    prepared_fna = refs / "FNA.prepared.dll"
    prep_arguments: list[str | Path] = [
        "--input", fna_dll,
        "--output", prepared_fna,
        "--stub", "Microsoft.Xna.Framework.FNADllMap::Init",
        "--stub-pinvoke-module", "SDL3",
        "--stub-pinvoke-module", "__Native",
        "--stub-pinvoke-module", "libtheorafile",
        "--stub-pinvoke-module", "dav1dfile",
    ]
    for name in FNA_PLATFORM_STUBS:
        prep_arguments += ["--stub-pinvoke-name", name]
    core.dotnet([prep_dll, *prep_arguments])
    prepared_fna.replace(refs / "FNA.dll")
    (refs / "CastleMinerZ.XnaCompat.dll").write_bytes(compat_dll.read_bytes())

    output = stage_aot / "output"
    if output.exists():
        core.remove_tree(output)
    output.mkdir(parents=True)

    # ILLink trims the framework to what the roots actually reach. Game
    # assemblies, FNA and the compatibility assembly are roots; only unused
    # framework code is removed. CastleMinerZ.exe is an application, so
    # `all` keeps every member: reflection, content readers and serialization
    # would otherwise lose code that only hardware exercises.
    link_input = stage_aot / "managed" / "link-input"
    link_input.mkdir(parents=True, exist_ok=True)
    for name, source in (
        ("CastleMinerZ.exe", game_managed / "CastleMinerZ.exe"),
        ("DNA.Common.dll", game_managed / "DNA.Common.dll"),
        ("FNA.dll", refs / "FNA.dll"),
        ("CastleMinerZ.XnaCompat.dll", compat_dll),
    ):
        (link_input / name).write_bytes(source.read_bytes())

    create_bridge(devkitpro, workspace)
    wsl_mono_root = core.wsl_path(mono_root)
    wsl_runtime_pack = core.wsl_path(runtime_pack)
    wsl_aot = core.wsl_path(stage_aot)
    host_path = (
        f"{core.wsl_path(bridge)}:{core.wsl_path(dotnet_root)}:"
        "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    )
    wsl_dotnet_root = core.wsl_path(dotnet_root)

    illink_runner = workspace / "run-cmz-game-illink.sh"
    _write_script(
        illink_runner,
        _illink_script(wsl_mono_root, core.wsl_path(illink_runner), host_path, wsl_dotnet_root, wsl_aot),
    )
    core.run(["wsl.exe", "--exec", "bash", core.wsl_path(illink_runner)], check=True, label="ILLink")

    for name in ("CastleMinerZ.exe", "DNA.Common.dll", "FNA.dll", "CastleMinerZ.XnaCompat.dll"):
        core.require_file(output / name, f"ILLink did not keep {name}.")
    linked = [path for path in output.iterdir() if path.suffix.lower() in (".dll", ".exe")]
    core.say(f"Linked managed closure: {len(linked)} assemblies")

    # AOT compile every assembly in the linked closure. WSL's binutils provide
    # the assembler; devkitA64 itself only has Windows executables, which the
    # Linux mono-aot-cross cannot spawn through a Unix path.
    aot_runner = workspace / "run-cmz-game-aot.sh"
    _write_script(
        aot_runner,
        _aot_script(wsl_mono_root, host_path, wsl_dotnet_root, wsl_aot, wsl_runtime_pack),
    )
    core.run(["wsl.exe", "--exec", "bash", core.wsl_path(aot_runner)], check=True, label="AOT")

    # RomFS holds the framework, the real FNA, the compatibility assembly, ICU,
    # the config, and the processed game assemblies under managed/.
    romfs = stage_aot / "romfs"
    if romfs.exists():
        core.remove_tree(romfs)
    romfs.mkdir(parents=True)
    for path in output.iterdir():
        if path.suffix.lower() not in (".dll", ".exe"):
            continue
        if path.name in ("CastleMinerZ.exe", "DNA.Common.dll"):
            continue
        (romfs / path.name).write_bytes(path.read_bytes())
    romfs_managed = romfs / "managed"
    romfs_managed.mkdir(parents=True)
    for name in ("CastleMinerZ.exe", "DNA.Common.dll"):
        (romfs_managed / name).write_bytes((output / name).read_bytes())
    romfs_effects = romfs / "effects"
    romfs_effects.mkdir(parents=True)
    # Use an explicit source-derived allowlist, never a glob over private game data.
    for source in sorted((core.REPO / "shaders" / "effects").glob("*.fx")):
        compiled = workspace / "replacement-effects" / (source.stem + ".fxb")
        (romfs_effects / compiled.name).write_bytes(compiled.read_bytes())
    for name in ("CastleMinerZ.exe", "DNA.Common.dll"):
        if (romfs / name).exists():
            raise core.BuildError(f"Game assembly must be under managed/ in RomFS, not at its root: {name}")
        core.require_file(romfs_managed / name, f"Game assembly missing from RomFS managed/: {name}")
    (romfs / "icudt77l.dat").write_bytes((icu_root / "share" / "icu" / "77.1" / "icudt77l.dat").read_bytes())

    runtime_settings = [
        "icu = romfs:/icudt77l.dat",
        "assembly_dir = romfs:/",
        "config_dir = romfs:/",
        "default_assembly = romfs:/managed/CastleMinerZ.exe",
    ]
    # The host picks the quiet config when sdmc:/switch/castleminerz/config.ini
    # sets logging = 0: no mono-nx diagnostics and no stdio redirect.
    configs = {
        "aot_config.ini": ["[mono]", "logging = true", *runtime_settings, "", "[nx]",
                           "file_io_redirect = sdmc:/switch/castleminerz-logs/runtime.log",
                           "exit_process_on_end = true"],
        "aot_config_quiet.ini": ["[mono]", "logging = false", *runtime_settings, "", "[nx]",
                                 "exit_process_on_end = true"],
    }
    for name, lines in configs.items():
        _write_script(romfs / name, lines)

    # Regenerate the statically linked AOT module table.
    aot_log = (stage_aot / "mono_aot.log").read_text(encoding="utf-8", errors="replace")
    symbols = [f"STATIC_MONO_SYM({name});" for name in AOT_SYMBOL.findall(aot_log)]
    if not symbols:
        raise core.BuildError("No AOT module symbols were produced.")
    _write_script(stage_source / "mono_symbols.h", symbols)

    create_bridge(devkitpro, workspace)

    msys_devkit = core.msys_path(devkitpro)
    msys_aot = core.msys_path(stage_aot)
    msys_mono_root = core.msys_path(mono_root)
    msys_icu_root = core.msys_path(icu_root)
    fna3d = workspace / "FNA3D"
    faudio = workspace / "FAudio"
    for library in (
        fna3d / "build-switch" / "libFNA3D.a",
        fna3d / "build-switch" / "libmojoshader.a",
        faudio / "build-switch" / "libFAudio.a",
    ):
        core.require_file(library, f"Missing native graphics library: {library}. Run build-native-dependencies.ps1.")

    msys_fna3d = core.msys_path(fna3d)
    msys_faudio = core.msys_path(faudio)
    makefile = stage_aot / "Makefile"
    makefile_text = makefile.read_text(encoding="utf-8")
    if "castleminerZ-nx: FNA native stack" not in makefile_text:
        # FAudio decodes the game's xWMA music with switch-ffmpeg's libavcodec;
        # libavcodec needs the rest of this group, per its pkg-config file.
        native_libs = (
            "\n# castleminerZ-nx: FNA native stack (SDL2 + switch-mesa + FNA3D + FAudio + libavcodec)\n"
            f"LIBS += -L{msys_fna3d}/build-switch -L{msys_faudio}/build-switch "
            "-lFNA3D -lmojoshader -lFAudio -lavcodec -lswresample -lavutil -ldav1d -lz "
            "-lSDL2 -lEGL -lglad -lglapi -ldrm_nouveau -lstdc++ -lm -lnx\n"
        )
        core.write_text(makefile, makefile_text + native_libs)
        makefile_text += native_libs

    # The Rust core replaces the C++ STFS and game-image implementation when its
    # Switch archive exists; scripts/build-rust-core.sh produces it.
    rust_archive = core.REPO / "rust" / "target" / "aarch64-nintendo-switch-freestanding" / "release" / "libcmz_core_ffi.a"
    if rust_archive.is_file():
        rust_block = (
            "\n# castleminerZ-nx: Rust package core (rust/cmz-core)\n"
            "CXXFLAGS += -DCMZ_RUST_CORE\n"
            f"LIBS += {core.msys_path(rust_archive)}\n"
        )
        core.write_text(makefile, makefile_text + rust_block)
        makefile_text += rust_block
        core.say(f"Linking the Rust package core: {rust_archive}")
    else:
        core.say("Rust package core archive not present; using the C++ package core.")

    # Link-time wrappers: the list comes from the __wrap_ definitions, and every
    # wrapper must have its signature check, so source and flags cannot drift.
    wrapped, checked = _collect_wrappers()
    if not wrapped or wrapped != checked:
        raise core.BuildError(
            f"Host wrappers ({', '.join(wrapped)}) and signature checks ({', '.join(checked)}) differ."
        )
    if "castleminerZ-nx: performance monitor" not in makefile_text:
        perf_block = (
            "\n# castleminerZ-nx: performance monitor and SDL audio hooks (link-time wrappers)\n"
            f"CXXFLAGS += -I{msys_fna3d}/include\n"
            "LDFLAGS += " + " ".join(f"-Wl,--wrap={name}" for name in wrapped) + "\n"
        )
        core.write_text(makefile, makefile_text + perf_block)
    non_fna3d = [name for name in wrapped if not name.startswith("FNA3D_")]
    core.say(f"Link-time wrappers: {len(wrapped)} ({', '.join(non_fna3d)} and FNA3D)")

    command = (
        "set -e; "
        f"export DEVKITPRO='{msys_devkit}'; "
        f"export DEVKITA64='{msys_devkit}/devkitA64'; "
        f"export PATH='{msys_devkit}/tools/bin:{msys_devkit}/devkitA64/bin:/usr/bin:$PATH'; "
        f"export MONO_NX_ROOT='{msys_mono_root}'; "
        f"export ICU_NX_INSTALL_DIR='{msys_icu_root}'; "
        f"cd '{msys_aot}'; "
        "make -j4 TARGET=castleminerz "
        "APP_TITLE='CastleMiner Z' APP_AUTHOR='castleminerZ-nx' APP_VERSION='0.5.2'"
    )
    result = core.run([core.devkit_bash(devkitpro), "-lc", command], check=False)
    if result.returncode != 0:
        raise core.BuildError(f"Game NRO link failed (make exit {result.returncode}).")

    stage_nro = stage_aot / "castleminerz.nro"
    core.require_file(stage_nro, f"The build did not produce an NRO: {stage_nro}")
    output_directory.mkdir(parents=True, exist_ok=True)
    nro = output_directory / "castleminerz.nro"
    nro.write_bytes(stage_nro.read_bytes())

    core.say(f"Built {nro}")
    core.say("Copy it to sdmc:/switch/castleminerz.nro. The game assemblies are inside it; nothing else is staged.")
    return nro
