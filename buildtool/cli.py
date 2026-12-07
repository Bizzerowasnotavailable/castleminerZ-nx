"""Command line interface for the build orchestration."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, core


def _workspace(value: str) -> Path:
    return Path(value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m buildtool",
        description="castleminerZ-nx build orchestration (replaces the PowerShell scripts).",
    )
    parser.add_argument("--version", action="version", version=f"buildtool {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    verify = commands.add_parser("verify-install", help="check a prepared install against its manifest")
    verify.add_argument("--sd-root", required=True, type=Path)

    commands.add_parser("check-repository", help="reject game data and key material visible to Git")

    effects = commands.add_parser("effects", help="compile the project-authored replacement effects")
    effects.add_argument("--workspace", default=core.default_workspace(), type=_workspace)
    effects.add_argument("--output", default=None, type=Path)

    native = commands.add_parser("native-deps", help="build FNA3D and FAudio for the Switch")
    native.add_argument("--devkitpro", default=core.DEFAULT_DEVKITPRO, type=Path)
    native.add_argument("--workspace", default=core.default_workspace(), type=_workspace)
    native.add_argument("--clean", action="store_true")

    setup = commands.add_parser("setup", help="fetch and verify the pinned dependencies")
    setup.add_argument("--workspace", default=core.default_workspace(), type=_workspace)
    setup.add_argument("--verify-only", action="store_true")
    setup.add_argument("--wsl-dotnet", action="store_true")

    patches = commands.add_parser("patches", help="apply the repository patches to the dependencies")
    patches.add_argument("--workspace", default=core.default_workspace(), type=_workspace)
    patches.add_argument(
        "--dependency",
        default="All",
        choices=["All", "FNA", "FNA3D", "MojoShader", "FAudio", "mono-nx"],
    )

    bridge = commands.add_parser("bridge", help="create the WSL wrappers for devkitA64")
    bridge.add_argument("--devkitpro", default=core.DEFAULT_DEVKITPRO, type=Path)
    bridge.add_argument("--workspace", default=core.default_workspace(), type=_workspace)

    relink = commands.add_parser("relink", help="relink the user's game assemblies")
    relink.add_argument("--assembly", required=True, action="append", type=Path)
    relink.add_argument("--output", default=None, type=Path)
    relink.add_argument("--workspace", default=core.default_workspace(), type=_workspace)
    relink.add_argument("--framework", default=None, type=Path)

    game = commands.add_parser("build-game", help="build the development NRO")
    game.add_argument("--managed-source", required=True, type=Path)
    game.add_argument("--devkitpro", default=core.DEFAULT_DEVKITPRO, type=Path)
    game.add_argument("--workspace", default=core.default_workspace(), type=_workspace)
    game.add_argument("--output-directory", default=core.REPO, type=Path)
    game.add_argument("--icon", default=None, type=Path)

    prepare = commands.add_parser("prepare", help="prepare a private SD folder from your package")
    prepare.add_argument("--package", required=True, type=Path)
    prepare.add_argument("--output-root", default=None, type=Path)
    prepare.add_argument("--workspace", default=core.default_workspace(), type=_workspace)
    prepare.add_argument("--devkitpro", default=core.DEFAULT_DEVKITPRO, type=Path)
    prepare.add_argument("--cmztool", default=None, type=Path)
    prepare.add_argument("--icon", default=None, type=Path)
    prepare.add_argument("--dependencies-ready", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    try:
        if arguments.command == "verify-install":
            from .verify import verify_install

            verify_install(arguments.sd_root)
        elif arguments.command == "check-repository":
            from .check import check_repository

            check_repository()
        elif arguments.command == "effects":
            from .effects import build_effects

            build_effects(arguments.workspace, arguments.output)
        elif arguments.command == "native-deps":
            from .nativedeps import build_native_dependencies

            build_native_dependencies(arguments.devkitpro, arguments.workspace, arguments.clean)
        elif arguments.command == "setup":
            from .setup_deps import setup_dependencies

            setup_dependencies(arguments.workspace, arguments.verify_only, arguments.wsl_dotnet)
        elif arguments.command == "patches":
            from .patches import apply_patches

            apply_patches(arguments.workspace, arguments.dependency)
        elif arguments.command == "bridge":
            from .bridge import create_bridge

            create_bridge(arguments.devkitpro, arguments.workspace)
        elif arguments.command == "relink":
            from .relink import relink

            relink(arguments.assembly, arguments.workspace, arguments.output, arguments.framework)
        elif arguments.command == "build-game":
            from .build_game import build_game

            build_game(
                managed_source=arguments.managed_source,
                workspace=arguments.workspace,
                devkitpro=arguments.devkitpro,
                output_directory=arguments.output_directory,
                icon=arguments.icon,
            )
        elif arguments.command == "prepare":
            from .prepare import prepare

            prepare(
                package=arguments.package,
                output_root=arguments.output_root,
                workspace=arguments.workspace,
                devkitpro=arguments.devkitpro,
                cmztool=arguments.cmztool,
                icon=arguments.icon,
                dependencies_ready=arguments.dependencies_ready,
            )
        else:  # pragma: no cover - argparse enforces the choices
            return 2
    except core.BuildError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0
