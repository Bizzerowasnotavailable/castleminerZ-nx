"""Apply the repository's patches to the pinned dependency checkouts."""

from __future__ import annotations

from pathlib import Path

from . import core

TARGETS = (
    ("FNA", "FNA", "patches/fna"),
    ("FNA3D", "FNA3D", "patches/fna3d"),
    ("MojoShader", "FNA3D/MojoShader", "patches/mojoshader"),
    ("FAudio", "FAudio", "patches/faudio"),
    ("mono-nx", "mono-nx", "patches/mono-nx"),
)


def apply_patches(workspace: Path, dependency: str = "All") -> None:
    workspace = core.ensure_outside_repo(workspace, "The dependency workspace")
    for name, source_name, patch_directory in TARGETS:
        if dependency != "All" and dependency != name:
            continue
        source = workspace / source_name
        patches = sorted((core.REPO / patch_directory).glob("*.patch"))
        if not patches:
            continue
        # Committed patches use LF. A CRLF checkout makes git reject their
        # context lines, so git always reads an LF copy kept in the workspace.
        normalized = workspace / "normalized-patches"
        normalized.mkdir(parents=True, exist_ok=True)
        for patch in patches:
            patch_file = normalized / f"{name}-{patch.name}"
            text = patch.read_text(encoding="utf-8", errors="replace")
            core.write_text(patch_file, text)

            reverse = core.run(
                ["git", "-C", source, "apply", "--reverse", "--check", patch_file],
                capture=True,
                check=False,
            )
            if reverse.returncode == 0:
                core.say(f"{name} patch already applied: {patch.name}")
                continue
            check = core.run(
                ["git", "-C", source, "apply", "--check", patch_file],
                capture=True,
                check=False,
            )
            if check.returncode != 0:
                raise core.BuildError(
                    f"{name} source does not match {patch.name}; inspect local dependency changes."
                )
            core.run(["git", "-C", source, "apply", patch_file], label=f"{name} patch")
            core.say(f"Applied {name} patch: {patch.name}")
