"""Reject proprietary game data, packages and key material visible to Git."""

from __future__ import annotations

from pathlib import Path

from . import core

FORBIDDEN_NAMES = {"CastleMinerZ.exe", "DNA.Common.dll", "prod.keys", "title.keys"}
FORBIDDEN_EXTENSIONS = {
    ".xex", ".xexp", ".xnb", ".xwb", ".xsb", ".xgs", ".stfs", ".live",
    ".pirs", ".god", ".fxb", ".pfx", ".p12", ".pem", ".key", ".keys", ".tik",
}
PACKAGE_MAGIC = {b"LIVE", b"PIRS", b"CON "}


def check_repository() -> None:
    candidates = core.git(["ls-files", "--cached", "--others", "--exclude-standard"])
    bad: list[str] = []
    for relative in candidates.splitlines():
        if not relative:
            continue
        path = Path(relative)
        if path.name in FORBIDDEN_NAMES or path.suffix.lower() in FORBIDDEN_EXTENSIONS:
            bad.append(relative)
            continue
        # GOD/STFS package files commonly have no extension. Check their magic so
        # an accidentally copied package is caught before it is staged.
        full_path = core.REPO / relative
        if full_path.is_file():
            try:
                with full_path.open("rb") as handle:
                    magic = handle.read(4)
            except OSError:
                continue
            if magic in PACKAGE_MAGIC:
                bad.append(relative)

    if bad:
        raise core.BuildError(
            "Forbidden proprietary or secret-looking repository files:\n" + "\n".join(bad)
        )
    core.say("Repository check passed: no blocked game-data or key files are visible to Git.")
