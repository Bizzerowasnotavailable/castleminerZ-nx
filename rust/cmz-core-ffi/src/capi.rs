//! C ABI for the Rust core.
//!
//! `source/cmz_rust.cpp` is the only caller: it implements `cmz::StfsPackage`,
//! `cmz::inspect_game_image` and `cmz::content_directory_path` on top of these
//! functions, so the rest of the C++ host keeps its existing interface.
//!
//! Ownership: `cmz_rust_package_open` returns a handle owned by the caller and
//! released with `cmz_rust_package_close`; entry names and paths borrow from the
//! package and stay valid until it is closed. Errors are written to a
//! caller-supplied NUL-terminated buffer.

use alloc::boxed::Box;
use alloc::ffi::CString;
use alloc::vec::Vec;
use cmz_core::game_image::{self, Report};
use cmz_core::stfs::{self, Package};
use core::ffi::{c_char, c_int, c_void, CStr};
use core::ptr;

/// Mirrors `StfsEntry` in `include/cmz/stfs.hpp`.
#[repr(C)]
pub struct CEntry {
    pub table_index: u16,
    pub parent_index: u16,
    pub size: u32,
    pub start_block: u32,
    pub block_count: u32,
    pub is_directory: u8,
    pub is_contiguous: u8,
    pub name: *const c_char,
    pub path: *const c_char,
}

/// Mirrors the report fields of `GameImageReport` in `include/cmz/game_image.hpp`.
#[repr(C)]
pub struct CReport {
    pub recognized: c_int,
    pub managed_executable: c_int,
    pub supported_build: c_int,
    pub assets_ready: c_int,
    pub file_count: usize,
    pub content_file_count: usize,
    pub missing_count: usize,
    pub problem_count: usize,
}

struct ReportHandle {
    report: Report,
    missing: Vec<CString>,
    problems: Vec<CString>,
}

unsafe fn bytes<'a>(value: *const c_char) -> Option<&'a [u8]> {
    if value.is_null() {
        None
    } else {
        Some(unsafe { CStr::from_ptr(value) }.to_bytes())
    }
}

unsafe fn write_raw(value: &[u8], buffer: *mut c_char, length: usize) -> bool {
    if buffer.is_null() || length == 0 {
        return false;
    }
    let amount = core::cmp::min(value.len(), length - 1);
    unsafe {
        ptr::copy_nonoverlapping(value.as_ptr(), buffer.cast::<u8>(), amount);
        *buffer.add(amount) = 0;
    }
    true
}

unsafe fn write_message(message: &str, buffer: *mut c_char, length: usize) {
    unsafe {
        write_raw(message.as_bytes(), buffer, length);
    }
}

unsafe fn clear_error(buffer: *mut c_char, length: usize) {
    if !buffer.is_null() && length > 0 {
        unsafe { *buffer = 0 };
    }
}

#[no_mangle]
pub extern "C" fn cmz_rust_has_stfs_magic(path: *const c_char) -> u8 {
    let Some(path) = (unsafe { bytes(path) }) else {
        return 0;
    };
    stfs::has_stfs_magic(path) as u8
}

/// Opens a package. Returns null and fills `error` on failure.
#[no_mangle]
pub unsafe extern "C" fn cmz_rust_package_open(
    path: *const c_char,
    error: *mut c_char,
    error_length: usize,
) -> *mut c_void {
    unsafe { clear_error(error, error_length) };

    let Some(path) = (unsafe { bytes(path) }) else {
        unsafe { write_message("Package path is null", error, error_length) };
        return ptr::null_mut();
    };

    match Package::open(path) {
        Ok(package) => Box::into_raw(Box::new(package)).cast(),
        Err(message) => {
            unsafe { write_message(message, error, error_length) };
            ptr::null_mut()
        }
    }
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_package_close(package: *mut c_void) {
    if package.is_null() {
        return;
    }
    drop(unsafe { Box::from_raw(package.cast::<Package>()) });
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_package_magic(package: *const c_void) -> *const c_char {
    if package.is_null() {
        return ptr::null();
    }
    let package = unsafe { &*(package as *const Package) };
    package.magic_cstr()
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_package_file_size(package: *const c_void) -> u64 {
    if package.is_null() {
        return 0;
    }
    let package = unsafe { &*(package as *const Package) };
    package.file_size()
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_package_data_start(package: *const c_void) -> u32 {
    if package.is_null() {
        return 0;
    }
    let package = unsafe { &*(package as *const Package) };
    package.data_start()
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_entry_count(package: *const c_void) -> usize {
    if package.is_null() {
        return 0;
    }
    let package = unsafe { &*(package as *const Package) };
    package.entries().len()
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_entry(
    package: *const c_void,
    index: usize,
    out: *mut CEntry,
) -> u8 {
    if package.is_null() || out.is_null() {
        return 0;
    }
    let package = unsafe { &*(package as *const Package) };
    let Some(entry) = package.entry(index) else {
        return 0;
    };
    let (name, path) = package.entry_strings(index);
    unsafe {
        *out = CEntry {
            table_index: entry.table_index,
            parent_index: entry.parent_index,
            size: entry.size,
            start_block: entry.start_block,
            block_count: entry.block_count,
            is_directory: entry.is_directory as u8,
            is_contiguous: entry.is_contiguous as u8,
            name,
            path,
        };
    }
    1
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_find(
    package: *const c_void,
    path: *const c_char,
    index: *mut usize,
) -> u8 {
    if package.is_null() || index.is_null() {
        return 0;
    }
    let Some(path) = (unsafe { bytes(path) }) else {
        return 0;
    };
    let package = unsafe { &*(package as *const Package) };
    match package.find(path) {
        Some(found) => {
            unsafe { *index = found };
            1
        }
        None => 0,
    }
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_find_ignore_case(
    package: *const c_void,
    path: *const c_char,
    index: *mut usize,
) -> u8 {
    if package.is_null() || index.is_null() {
        return 0;
    }
    let Some(path) = (unsafe { bytes(path) }) else {
        return 0;
    };
    let package = unsafe { &*(package as *const Package) };
    match package.find_ignore_case(path) {
        Some(found) => {
            unsafe { *index = found };
            1
        }
        None => 0,
    }
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_read_range(
    package: *mut c_void,
    index: usize,
    offset: u64,
    output: *mut c_void,
    length: usize,
    error: *mut c_char,
    error_length: usize,
) -> u8 {
    unsafe { clear_error(error, error_length) };
    if package.is_null() || (output.is_null() && length > 0) {
        unsafe { write_message("Invalid STFS read arguments", error, error_length) };
        return 0;
    }

    let package = unsafe { &mut *(package as *mut Package) };
    let buffer: &mut [u8] = if length == 0 {
        &mut []
    } else {
        unsafe { core::slice::from_raw_parts_mut(output.cast::<u8>(), length) }
    };

    match package.read_range(index, offset, buffer) {
        Ok(()) => 1,
        Err(message) => {
            unsafe { write_message(message, error, error_length) };
            0
        }
    }
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_extract(
    package: *mut c_void,
    index: usize,
    output: *const c_char,
    error: *mut c_char,
    error_length: usize,
) -> u8 {
    unsafe { clear_error(error, error_length) };
    if package.is_null() {
        unsafe { write_message("No STFS package is open", error, error_length) };
        return 0;
    }
    let Some(output) = (unsafe { bytes(output) }) else {
        unsafe { write_message("Output path is null", error, error_length) };
        return 0;
    };

    let package = unsafe { &mut *(package as *mut Package) };
    match package.extract(index, output) {
        Ok(()) => 1,
        Err(message) => {
            unsafe { write_message(message, error, error_length) };
            0
        }
    }
}

/// Inspects a package and returns an owned report handle, or null.
#[no_mangle]
pub unsafe extern "C" fn cmz_rust_report_inspect(package: *mut c_void) -> *mut c_void {
    if package.is_null() {
        return ptr::null_mut();
    }
    let package = unsafe { &mut *(package as *mut Package) };
    let report = game_image::inspect(package);

    let mut handle = Box::new(ReportHandle {
        missing: Vec::with_capacity(report.missing.len()),
        problems: Vec::with_capacity(report.problems.len()),
        report,
    });
    for path in handle.report.missing.iter() {
        handle
            .missing
            .push(CString::new(path.as_bytes()).unwrap_or_default());
    }
    for problem in handle.report.problems.iter() {
        handle
            .problems
            .push(CString::new(problem.as_bytes()).unwrap_or_default());
    }
    Box::into_raw(handle).cast()
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_report_free(report: *mut c_void) {
    if report.is_null() {
        return;
    }
    drop(unsafe { Box::from_raw(report.cast::<ReportHandle>()) });
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_report_fill(report: *const c_void, out: *mut CReport) -> u8 {
    if report.is_null() || out.is_null() {
        return 0;
    }
    let report = unsafe { &*(report as *const ReportHandle) };
    unsafe {
        *out = CReport {
            recognized: report.report.recognized as c_int,
            managed_executable: report.report.managed_executable as c_int,
            supported_build: report.report.supported_build as c_int,
            assets_ready: report.report.assets_ready as c_int,
            file_count: report.report.file_count,
            content_file_count: report.report.content_file_count,
            missing_count: report.missing.len(),
            problem_count: report.problems.len(),
        };
    }
    1
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_report_missing(
    report: *const c_void,
    index: usize,
) -> *const c_char {
    if report.is_null() {
        return ptr::null();
    }
    let report = unsafe { &*(report as *const ReportHandle) };
    match report.missing.get(index) {
        Some(value) => value.as_ptr(),
        None => ptr::null(),
    }
}

#[no_mangle]
pub unsafe extern "C" fn cmz_rust_report_problem(
    report: *const c_void,
    index: usize,
) -> *const c_char {
    if report.is_null() {
        return ptr::null();
    }
    let report = unsafe { &*(report as *const ReportHandle) };
    match report.problems.get(index) {
        Some(value) => value.as_ptr(),
        None => ptr::null(),
    }
}

/// Writes the package's Content directory path into `output`; 0 when absent.
#[no_mangle]
pub unsafe extern "C" fn cmz_rust_content_directory(
    package: *const c_void,
    output: *mut c_char,
    length: usize,
) -> u8 {
    if package.is_null() {
        return 0;
    }
    let package = unsafe { &*(package as *const Package) };
    match game_image::content_directory(package) {
        Some(path) if !path.is_empty() => unsafe { write_raw(&path, output, length) as u8 },
        _ => 0,
    }
}
