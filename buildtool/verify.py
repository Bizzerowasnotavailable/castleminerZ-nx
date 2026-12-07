"""Check a prepared install against its private build manifest."""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import core

PACKAGE_PATH = re.compile(r"^switch/castleminerz/game/[0-9A-F]{8}/[0-9A-F]{8}/[^/]+$")
NRO_PATH = "switch/castleminerz.nro"


def verify_install(sd_root: Path) -> None:
    sd_root = core.resolve(sd_root)
    manifest_path = sd_root / "switch" / "castleminerz" / "build-manifest.json"
    if not manifest_path.is_file():
        raise core.BuildError(
            "Missing build-manifest.json. Run scripts/prepare-game.ps1 with your own "
            "package and copy the prepared switch folder."
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files") or []
    if manifest.get("format") != 1 or len(files) != 2:
        raise core.BuildError(
            "Unsupported or incomplete build manifest; regenerate with scripts/prepare-game.ps1."
        )

    # Only two install shapes are accepted: the NRO, and one GOD-style package at
    # switch/castleminerz/game/<title ID>/<content type>/<file>. Arbitrary paths
    # in a manifest are never trusted.
    nro_records = [record for record in files if record.get("path") == NRO_PATH]
    package_records = [
        record for record in files if PACKAGE_PATH.match(str(record.get("path", "")))
    ]
    if len(nro_records) != 1 or len(package_records) != 1:
        raise core.BuildError("The manifest must list exactly one NRO and one GOD-style package.")

    for record in (nro_records[0], package_records[0]):
        relative = record["path"]
        full_path = sd_root / relative
        if not full_path.is_file():
            raise core.BuildError(
                f"Missing installation file: {relative}. Copy switch\\castleminerz.nro and "
                "the switch\\castleminerz folder from the same prepared build."
            )
        try:
            digest = core.hash_file(full_path)
        except OSError as error:
            raise core.BuildError(
                f"Cannot read installation file: {relative}. Close the running game/Eden "
                f"before verification and check file permissions. {error}"
            ) from error
        size = full_path.stat().st_size
        if size == 0 or size != record["length"] or digest.lower() != str(record["sha256"]).lower():
            raise core.BuildError(
                f"Build mismatch or damaged file: {relative}. Restore it from the SAME "
                "prepared build."
            )

    package_path = sd_root / package_records[0]["path"]
    game_directory = sd_root / "switch" / "castleminerz" / "game"
    extras = [path for path in game_directory.rglob("*") if path.is_file() and path != package_path]
    if extras:
        raise core.BuildError(
            "Other files remain under switch\\castleminerz\\game. Move old packages out of "
            "that folder so discovery cannot select a different package."
        )
    if (sd_root / "switch" / "castleminerz" / "managed").exists():
        core.warn(
            "switch\\castleminerz\\managed is from an older build and is no longer read. "
            "Delete it so it cannot be mistaken for the current game code."
        )
    if (sd_root / "switch" / "castleminerz-logs" / "aot_config.ini").exists():
        core.warn(
            "An SD aot_config.ini overrides the embedded config. Check it for stale "
            "assembly paths if launch fails."
        )
    core.say("Verified: the NRO and the GOD-style package match the private build manifest.")
