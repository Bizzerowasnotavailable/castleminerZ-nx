# Rust core

The `rust/` workspace reimplements the project-authored native layer in Rust.
It is not a rewrite of the game: CastleMiner Z ships as IL-only .NET assemblies
inside the user's own STFS package, so the game code stays exactly as it is and
a decompiled rewrite could not be shipped here anyway. What *is* project code
and runs on every asset access is the package reader underneath the game, and
that is what moved to Rust.

## What is in Rust

| Component | Rust | C++ (kept as the fallback) | Why |
| --- | --- | --- | --- |
| STFS package parsing, block-mapped range reads, extract | `rust/cmz-core/src/stfs.rs` | `source/stfs.cpp` | Hot path: FNA, Mono `System.IO` and the devoptab all read through it |
| Package validation (known files, IL-only PE check) | `rust/cmz-core/src/game_image.rs` | `source/game_image.cpp` | Runs on every boot and package change |
| Path lookup | `BTreeMap` index inside `stfs.rs` | linear scan over the entry table | The devoptab resolves a path on every `stat`, `open` and content read |

Everything below the Rust core is unchanged and still C++/C, because it is
platform glue rather than a compute path:

- `source/stfs_devoptab.cpp` and `source/cmz_root_devoptab.cpp`: newlib devoptab
  callbacks, which are C function-pointer ABI and cost nothing to run.
- `source/package_search.cpp`: the directory walk is libnx `dirent` + `stat`.
- `runtime-probe/native/*`: the libnx host, Mono start-up, the SDL audio backend
  (which reaches into SDL 2.28.5 internals) and the SaltyNX FPS publisher.
- FNA, FNA3D, MojoShader, FAudio, mono-nx and the game assemblies: third-party,
  and the game itself is the user's data.

## Layout

```text
rust/
  cmz-core/          no_std + alloc core: io.rs (stdio), stfs.rs, game_image.rs
  cmz-core-ffi/      staticlib crate: capi.rs (C ABI), allocator, panic handler
```

`cmz-core` stays a plain `rlib` so `cargo test` builds it with the standard
harness; `cmz-core-ffi` is the only `staticlib` and is what the C++ host links.
The core has no third-party dependencies and calls `fopen`/`fread` directly, so
the same source builds for the Switch (`aarch64-nintendo-switch-freestanding`)
and for the host tools.

`source/cmz_rust.cpp` implements `cmz::StfsPackage`, `cmz::inspect_game_image`
and `cmz::content_directory_path` on top of the C ABI. The public headers, the
devoptab, the bootstrap NRO, the runtime host and `cmztool` are unchanged, so
nothing else knows which core it was linked against.

## Building and using it

```sh
./scripts/build-rust-core.sh          # host archive + Switch archive
cargo test --manifest-path rust/Cargo.toml -p cmz-core
```

- **Host tools:** `cmake -S . -B build-host` uses the Rust core automatically
  when `cargo` is on `PATH`. Pass `-DCMZ_RUST_CORE=OFF` to build the C++ core.
  `ctest` runs both the C++ suite (`stfs_tests`, which now exercises the Rust
  core) and `rust_core_tests`.
- **Bootstrap NRO:** `make` links the Rust archive and defines `CMZ_RUST_CORE`
  when `rust/target/aarch64-nintendo-switch-freestanding/release/libcmz_core_ffi.a`
  exists, and falls back to the C++ core otherwise. `CMZ_RUST_CORE=0` or `=1`
  forces the choice.
- **Game NRO (`scripts/build-game.ps1`):** run `./scripts/build-rust-core.sh`
  once on the build PC (WSL is fine). If
  `rust/target/aarch64-nintendo-switch-freestanding/release/libcmz_core_ffi.a`
  exists, the script adds `-DCMZ_RUST_CORE` and the archive to the staged
  mono-nx `Makefile`, the same way it adds the FNA libraries. Without the
  archive nothing changes and the C++ core is used.

The two implementations are intentionally interchangeable, so a package that
fails with one core can be diagnosed by rebuilding with the other.

## Verification

- `cargo test -p cmz-core`: 12 tests over synthetic packages in the temporary
  directory (no game data): entry table parsing, hash-table boundary reads,
  chunked reads, out-of-range and fragmented reads, case-insensitive lookup,
  extraction, magic detection, every rejection path, and the PE/COM-descriptor
  inspection including a native (non-IL-only) executable.
- `stfs_tests` from `tests/stfs_tests.cpp` builds and passes against **both**
  cores, which is the compatibility check that matters: the same C++ suite, the
  same expectations.
- `cmztool list|verify|extract` builds and runs against both cores.
- Extraction parity: `cmztool extract` of a 64 MiB synthetic file produced
  byte-identical output from both cores (same SHA-256), and `cmztool verify`
  printed the same report from both.
- **Lookups (measured).** 239-entry table, 71,100 lookups per case, x86_64 host,
  release builds, warm page cache:

  | Case | C++ core | Rust core |
  | --- | --- | --- |
  | exact hit | 262 ns | 62 ns |
  | case-insensitive hit | 1559 ns | 142 ns |
  | miss | 222 ns | 182 ns |

  The exact and case-insensitive hits are 4.2x and 11x faster because the C++
  core compared every entry's path and the Rust core probes an index. A miss
  gains little: the normalised path still has to be built. The devoptab
  resolves a path on every `stat`, `open` and content read, so these are the
  calls that happen most often.
- Sequential reads measure the same in both cores (64 MiB extract to
  `/dev/null`: 12 ms each). The reader loop and stdio buffer are unchanged, so
  expect a difference only where SD-card access dominates, which has not been
  measured.
- No Switch measurement of the Rust core exists yet. The frame rate on retail
  hardware is GPU-bound (see [performance.md](performance.md)), so treat the
  core swap as an I/O and lookup improvement, not a frame-rate fix.

## What is not verified

- The Switch archive compiles (see the script), but no NRO built with it has
  been run on hardware or in Eden from this branch yet.
- MSVC linking of the Rust archive is untested; the C++ core remains the
  fallback there (`-DCMZ_RUST_CORE=OFF`).
- The `build-game.ps1` hook was written but could not be executed here (no
  Windows/PowerShell host). It is guarded by the archive's presence, so a build
  without `scripts/build-rust-core.sh` takes the same C++ path as before.
