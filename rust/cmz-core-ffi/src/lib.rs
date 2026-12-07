//! C ABI archive over [`cmz_core`].
//!
//! Building this crate as a `staticlib` gives the C++ host
//! (`source/cmz_rust.cpp`) one archive to link. It stays separate from
//! `cmz-core` so the core can remain a plain `rlib` and `cargo test` can build
//! it with the standard test harness.

#![no_std]

extern crate alloc;

pub mod capi;

/// The allocator used when this archive is linked into a C++ binary.
///
/// `no_std` has no global allocator of its own, and both the Switch runtime
/// (newlib) and the host tools already provide `malloc`/`free`.
struct CAllocator;

unsafe impl alloc::alloc::GlobalAlloc for CAllocator {
    unsafe fn alloc(&self, layout: alloc::alloc::Layout) -> *mut u8 {
        extern "C" {
            fn memalign(alignment: usize, size: usize) -> *mut core::ffi::c_void;
        }
        // newlib and glibc both provide memalign.
        let alignment = core::cmp::max(layout.align(), 8);
        let size = core::cmp::max(layout.size(), alignment);
        unsafe { memalign(alignment, size).cast() }
    }

    unsafe fn dealloc(&self, pointer: *mut u8, _layout: alloc::alloc::Layout) {
        extern "C" {
            fn free(pointer: *mut core::ffi::c_void);
        }
        unsafe { free(pointer.cast()) }
    }
}

#[global_allocator]
static ALLOCATOR: CAllocator = CAllocator;

/// A `staticlib` keeps a DWARF reference to the personality routine even with
/// `panic = "abort"`. Nothing unwinds here, so a stub satisfies the linker and
/// keeps the archive free of an unwinder dependency the Switch runtime does not
/// provide.
#[no_mangle]
pub extern "C" fn rust_eh_personality() {}

/// Panics abort: the C++ host has no way to unwind a Rust frame.
#[panic_handler]
fn panic(_info: &core::panic::PanicInfo) -> ! {
    extern "C" {
        fn abort() -> !;
    }
    unsafe { abort() }
}
