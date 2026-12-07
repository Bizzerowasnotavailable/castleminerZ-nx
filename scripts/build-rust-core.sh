#!/usr/bin/env bash
# Builds the Rust core (rust/cmz-core) for the host tools and for the Switch.
#
# The Switch archive replaces the C++ STFS/game-image implementation in the
# libnx builds: the repository Makefile picks it up automatically once it
# exists, and build-game.ps1 does the same when its stage is rebuilt.
#
# The Switch target is tier 3, so the core and alloc are built from source with
# nightly. Nothing here needs devkitPro: a static archive is produced, and the
# devkitA64 linker consumes it when the NRO is linked.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

switch_target="aarch64-nintendo-switch-freestanding"
manifest="rust/Cargo.toml"

echo "Building the Rust core for the host..."
cargo build --release --manifest-path "$manifest" -p cmz-core-ffi

echo "Building the Rust core for ${switch_target}..."
if ! rustup toolchain list | grep -q '^nightly'; then
    rustup toolchain install nightly --profile minimal --component rust-src
fi
cargo +nightly build --release \
    -Z build-std=core,alloc \
    --target "$switch_target" \
    --manifest-path "$manifest" \
    -p cmz-core-ffi

echo
echo "Rust core archives:"
ls -l "rust/target/release/libcmz_core_ffi.a" \
      "rust/target/${switch_target}/release/libcmz_core_ffi.a"
