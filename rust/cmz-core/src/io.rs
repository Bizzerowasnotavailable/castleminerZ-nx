//! Minimal stdio wrapper for the STFS core.
//!
//! The Switch runtime is newlib and the host tools link the same C runtime that
//! their build already uses, so the core calls `fopen`/`fread` directly instead
//! of pulling in `std`. Each reader keeps the same 64 KiB stdio buffer the C++
//! reader used, because the game issues many small reads from one file and each
//! buffer fill should cost one SD-card access.

use alloc::boxed::Box;
use alloc::ffi::CString;
use alloc::vec;
use core::ffi::{c_char, c_int, c_long, c_void};

/// Errors are static messages: the C ABI copies them into a caller buffer.
pub type Error = &'static str;

#[repr(C)]
struct File {
    _private: [u8; 0],
}

extern "C" {
    fn fopen(path: *const c_char, mode: *const c_char) -> *mut File;
    fn fclose(stream: *mut File) -> c_int;
    fn fseek(stream: *mut File, offset: c_long, origin: c_int) -> c_int;
    fn ftell(stream: *mut File) -> c_long;
    fn fread(ptr: *mut c_void, size: usize, count: usize, stream: *mut File) -> usize;
    fn fwrite(ptr: *const c_void, size: usize, count: usize, stream: *mut File) -> usize;
    fn setvbuf(stream: *mut File, buffer: *mut c_char, mode: c_int, size: usize) -> c_int;
    fn remove(path: *const c_char) -> c_int;
}

const SEEK_SET: c_int = 0;
const SEEK_END: c_int = 2;
// `_IOFBF` is 0 in newlib, glibc and musl.
const IO_FULLY_BUFFERED: c_int = 0;

const READ_BUFFER_SIZE: usize = 0x10000;

/// A read-only file with a known size and a remembered stream position.
pub struct Reader {
    stream: *mut File,
    // Owned here: the stream must not outlive its stdio buffer.
    buffer: Option<Box<[u8]>>,
    // Offset the stream is known to be at, so sequential reads skip the seek.
    position: Option<u64>,
    size: u64,
}

impl Reader {
    pub fn open(path: &[u8]) -> Result<Reader, Error> {
        let c_path = CString::new(path).map_err(|_| "Path contains an interior NUL byte")?;
        let stream = unsafe { fopen(c_path.as_ptr(), b"rb\0".as_ptr().cast()) };
        if stream.is_null() {
            return Err("Unable to open STFS package");
        }

        let mut reader = Reader {
            stream,
            buffer: None,
            position: None,
            size: 0,
        };

        let mut buffer: Box<[u8]> = vec![0u8; READ_BUFFER_SIZE].into_boxed_slice();
        if unsafe { setvbuf(stream, buffer.as_mut_ptr().cast(), IO_FULLY_BUFFERED, READ_BUFFER_SIZE) } == 0 {
            reader.buffer = Some(buffer);
        }

        if unsafe { fseek(stream, 0, SEEK_END) } != 0 {
            return Err("Unable to seek STFS package");
        }
        let end = unsafe { ftell(stream) };
        if end < 0 {
            return Err("Unable to measure STFS package");
        }
        reader.size = end as u64;
        Ok(reader)
    }

    pub fn size(&self) -> u64 {
        self.size
    }

    /// Reads exactly `out.len()` bytes at `offset`, or fails without a short read.
    pub fn read_at(&mut self, offset: u64, out: &mut [u8]) -> Result<(), Error> {
        let length = out.len() as u64;
        if offset > self.size || length > self.size - offset {
            return Err("STFS read would pass the end of the package");
        }
        if offset > c_long::MAX as u64 {
            return Err("STFS offset is not representable on this platform");
        }

        if self.position != Some(offset) {
            self.position = None;
            if unsafe { fseek(self.stream, offset as c_long, SEEK_SET) } != 0 {
                return Err("Unable to seek STFS package");
            }
            self.position = Some(offset);
        }

        if !out.is_empty() {
            let read = unsafe { fread(out.as_mut_ptr().cast(), 1, out.len(), self.stream) };
            if read != out.len() {
                self.position = None;
                return Err("Unable to read STFS package");
            }
        }

        self.position = Some(offset + length);
        Ok(())
    }
}

impl Drop for Reader {
    fn drop(&mut self) {
        if !self.stream.is_null() {
            unsafe { fclose(self.stream) };
            self.stream = core::ptr::null_mut();
        }
        // Only after fclose: the stream must not outlive its buffer.
        self.buffer = None;
    }
}

/// A write-only file used by [`crate::stfs::Package::extract`].
pub struct Writer {
    stream: *mut File,
}

impl Writer {
    pub fn create(path: &[u8]) -> Result<Writer, Error> {
        let c_path = CString::new(path).map_err(|_| "Path contains an interior NUL byte")?;
        let stream = unsafe { fopen(c_path.as_ptr(), b"wb\0".as_ptr().cast()) };
        if stream.is_null() {
            return Err("Unable to create output file");
        }
        Ok(Writer { stream })
    }

    pub fn write_all(&mut self, data: &[u8]) -> Result<(), Error> {
        if data.is_empty() {
            return Ok(());
        }
        let written = unsafe { fwrite(data.as_ptr().cast(), 1, data.len(), self.stream) };
        if written != data.len() {
            return Err("Unable to write output file");
        }
        Ok(())
    }

    pub fn finish(mut self) -> Result<(), Error> {
        let stream = core::mem::replace(&mut self.stream, core::ptr::null_mut());
        if unsafe { fclose(stream) } != 0 {
            return Err("Unable to close output file");
        }
        Ok(())
    }
}

impl Drop for Writer {
    fn drop(&mut self) {
        if !self.stream.is_null() {
            unsafe { fclose(self.stream) };
            self.stream = core::ptr::null_mut();
        }
    }
}

/// Removes a partially written output file.
pub fn delete(path: &[u8]) {
    if let Ok(c_path) = CString::new(path) {
        unsafe { remove(c_path.as_ptr()) };
    }
}
