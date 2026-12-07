//! Rust core for castleminerZ-nx.
//!
//! The game itself is managed IL that comes from the user's own STFS package,
//! so it cannot be rewritten here. What this crate replaces is the
//! project-authored native layer that sits under it and that runs on every
//! asset access:
//!
//! - [`stfs`]: the read-only STFS package, its file table and the block-mapped
//!   range reader that FNA, Mono's `System.IO` and the devoptab all go through.
//! - [`game_image`]: package validation (known layout, IL-only executable) used
//!   before a package is trusted.
//!
//! The C ABI that the C++ host links against lives in `cmz-core-ffi`. This
//! crate is `no_std` + `alloc` so the same code builds for
//! `aarch64-nintendo-switch-freestanding` and for the host tools. It has no
//! third-party dependencies: I/O goes straight to the C runtime the host
//! already links.

#![cfg_attr(not(test), no_std)]

extern crate alloc;

pub mod game_image;
pub mod io;
pub mod stfs;

#[cfg(test)]
mod tests;
