//! Package validation, ported from `source/game_image.cpp`.
//!
//! A package is only trusted once its required files are present at their known
//! sizes and `CastleMinerZ.exe` is an IL-only AnyCPU PE image, which is what the
//! relink/AOT pipeline needs. Nothing here reads game content beyond a few
//! hundred header bytes.

use crate::io::Error;
use crate::stfs::Package;
use alloc::format;
use alloc::string::{String, ToString};
use alloc::vec::Vec;

const CONTENT_DIRECTORY: &[u8] = b"Content";
const CONTENT_PREFIX: &[u8] = b"584E07D1/Content/";
const EXECUTABLE_PATH: &[u8] = b"584E07D1/CastleMinerZ.exe";
const COMMON_PATH: &[u8] = b"584E07D1/DNA.Common.dll";
const LOAD_SCREEN_PATH: &[u8] = b"584E07D1/Content/LoadScreen.xnb";
const EXPECTED_FILE_COUNT: usize = 239;

const HEADER_SIZE: usize = 4096;

struct RequiredFile {
    path: &'static [u8],
    expected_size: u32,
}

const REQUIRED_FILES: [RequiredFile; 6] = [
    RequiredFile { path: EXECUTABLE_PATH, expected_size: 439_296 },
    RequiredFile { path: COMMON_PATH, expected_size: 610_304 },
    RequiredFile { path: LOAD_SCREEN_PATH, expected_size: 108_468 },
    RequiredFile { path: b"584E07D1/Content/Sounds.xwb", expected_size: 10_247_444 },
    RequiredFile { path: b"584E07D1/Content/Terrain/Textures.xnb", expected_size: 2_468_858 },
    RequiredFile { path: b"GameInfo.xml", expected_size: 2_422 },
];

/// What the host learned about a package.
#[derive(Default, Debug)]
pub struct Report {
    pub recognized: bool,
    pub managed_executable: bool,
    pub supported_build: bool,
    pub assets_ready: bool,
    pub file_count: usize,
    pub content_file_count: usize,
    pub missing: Vec<String>,
    pub problems: Vec<String>,
}

fn read_le16(bytes: &[u8]) -> u16 {
    bytes[0] as u16 | ((bytes[1] as u16) << 8)
}

fn read_le32(bytes: &[u8]) -> u32 {
    bytes[0] as u32
        | ((bytes[1] as u32) << 8)
        | ((bytes[2] as u32) << 16)
        | ((bytes[3] as u32) << 24)
}

fn display(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes).into_owned()
}

/// Inspects an open package without extracting anything.
pub fn inspect(package: &mut Package) -> Report {
    let mut report = Report::default();

    for entry in package.entries() {
        if entry.is_directory {
            continue;
        }
        report.file_count += 1;
        if entry.path.starts_with(CONTENT_PREFIX) {
            report.content_file_count += 1;
        }
    }

    let mut sizes_match = true;
    for required in REQUIRED_FILES.iter() {
        let index = match package.find(required.path) {
            Some(index) => index,
            None => {
                report.missing.push(display(required.path));
                continue;
            }
        };
        let entry = match package.entry(index) {
            Some(entry) => entry,
            None => continue,
        };
        if entry.is_directory {
            report.missing.push(display(required.path));
            continue;
        }
        if entry.size != required.expected_size {
            sizes_match = false;
            report
                .problems
                .push(format!("{} has an unsupported size", display(required.path)));
        }
    }

    report.recognized =
        package.find(EXECUTABLE_PATH).is_some() && package.find(COMMON_PATH).is_some();

    if let Some(index) = package.find(EXECUTABLE_PATH) {
        match is_il_only_anycpu_pe(package, index) {
            Ok(true) => report.managed_executable = true,
            Ok(false) => report
                .problems
                .push("CastleMinerZ.exe is not an IL-only PE image".to_string()),
            Err(message) => report
                .problems
                .push(format!("Could not inspect CastleMinerZ.exe: {}", message)),
        }
    }

    if let Some(index) = package.find(LOAD_SCREEN_PATH) {
        match has_prefix(package, index, b"XNBx") {
            Ok(true) => {}
            Ok(false) | Err(_) => report
                .problems
                .push("LoadScreen.xnb has an unexpected header".to_string()),
        }
    }

    report.supported_build = report.recognized
        && report.managed_executable
        && report.missing.is_empty()
        && sizes_match
        && report.file_count == EXPECTED_FILE_COUNT;
    report.assets_ready = report.supported_build && report.problems.is_empty();
    report
}

/// Package-relative path of the game's `Content` directory, if it has one.
pub fn content_directory(package: &Package) -> Option<Vec<u8>> {
    for entry in package.entries() {
        if !entry.is_directory {
            continue;
        }
        if entry.path == CONTENT_DIRECTORY {
            return Some(entry.path.clone());
        }
        if entry.path.len() > CONTENT_DIRECTORY.len()
            && entry.path.ends_with(CONTENT_DIRECTORY)
            && entry.path[entry.path.len() - CONTENT_DIRECTORY.len() - 1] == b'/'
        {
            return Some(entry.path.clone());
        }
    }
    None
}

fn has_prefix(package: &mut Package, index: usize, expected: &[u8]) -> Result<bool, Error> {
    let size = match package.entry(index) {
        Some(entry) => entry.size as usize,
        None => return Ok(false),
    };
    if expected.len() > 8 || size < expected.len() {
        return Ok(false);
    }

    let mut prefix = [0u8; 8];
    package.read_range(index, 0, &mut prefix[..expected.len()])?;
    Ok(&prefix[..expected.len()] == expected)
}

fn is_il_only_anycpu_pe(package: &mut Package, index: usize) -> Result<bool, Error> {
    const COM_IMAGE_FLAGS_IL_ONLY: u32 = 0x0000_0001;
    const COM_IMAGE_FLAGS_32BIT_REQUIRED: u32 = 0x0000_0002;
    const COM_IMAGE_FLAGS_NATIVE_ENTRY_POINT: u32 = 0x0000_0010;

    let entry_size = match package.entry(index) {
        Some(entry) => entry.size as usize,
        None => return Ok(false),
    };
    let amount = core::cmp::min(entry_size, HEADER_SIZE);
    if amount < 256 {
        return Ok(false);
    }

    let mut header = [0u8; HEADER_SIZE];
    package.read_range(index, 0, &mut header[..amount])?;
    if header[0] != b'M' || header[1] != b'Z' {
        return Ok(false);
    }

    let pe_offset = read_le32(&header[0x3C..]) as usize;
    if pe_offset > amount - 24 || &header[pe_offset..pe_offset + 4] != b"PE\0\0" {
        return Ok(false);
    }

    let optional = pe_offset + 24;
    let optional_size = read_le16(&header[pe_offset + 20..]) as usize;
    if optional_size < 2 || optional > amount || optional_size > amount - optional {
        return Ok(false);
    }

    let (directory_offset, directory_count_offset) = match read_le16(&header[optional..]) {
        0x10B => (96usize, 92usize),
        0x20B => (112usize, 108usize),
        _ => return Ok(false),
    };
    if optional_size < directory_offset + 15 * 8
        || read_le32(&header[optional + directory_count_offset..]) < 15
    {
        return Ok(false);
    }

    let directory_base = optional + directory_offset;
    let cli_directory = directory_base + 14 * 8;
    let cli_rva = read_le32(&header[cli_directory..]);
    let cli_size = read_le32(&header[cli_directory + 4..]);
    if cli_rva == 0 || cli_size < 0x48 {
        return Ok(false);
    }

    let cli_offset = if cli_rva < read_le32(&header[optional + 60..]) {
        cli_rva
    } else {
        let section_count = read_le16(&header[pe_offset + 6..]) as usize;
        let section_table = optional + optional_size;
        if section_table > amount || section_count > (amount - section_table) / 40 {
            return Ok(false);
        }

        let mut mapped = None;
        for section in 0..section_count {
            let base = section_table + section * 40;
            let virtual_size = read_le32(&header[base + 8..]);
            let virtual_address = read_le32(&header[base + 12..]);
            let raw_size = read_le32(&header[base + 16..]);
            let raw_offset = read_le32(&header[base + 20..]);
            let span = core::cmp::max(virtual_size, raw_size);
            if cli_rva < virtual_address {
                continue;
            }
            let relative = cli_rva - virtual_address;
            if relative < span && relative < raw_size && raw_offset <= u32::MAX - relative {
                mapped = Some(raw_offset + relative);
                break;
            }
        }
        match mapped {
            Some(offset) => offset,
            None => return Ok(false),
        }
    };

    let mut cli_header = [0u8; 24];
    package.read_range(index, cli_offset as u64, &mut cli_header)?;
    if read_le32(&cli_header) < 0x48 {
        return Ok(false);
    }

    let flags = read_le32(&cli_header[16..]);
    Ok(flags & COM_IMAGE_FLAGS_IL_ONLY != 0
        && flags & (COM_IMAGE_FLAGS_32BIT_REQUIRED | COM_IMAGE_FLAGS_NATIVE_ENTRY_POINT) == 0)
}
