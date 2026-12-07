//! Read-only STFS package access.
//!
//! This mirrors `source/stfs.cpp` behaviour exactly: same header layout, same
//! file-table parsing and validation, same path normalisation, and the same
//! block-to-physical mapping (each group of 170 data blocks is followed by
//! hash-table blocks). The one addition is an index over the entry table, so a
//! path lookup is a map probe instead of a linear scan over every entry; the
//! devoptab resolves a path on every `stat`, `open` and content read.

use crate::io::{self, Error, Reader, Writer};
use alloc::collections::BTreeMap;
use alloc::ffi::CString;
use alloc::vec;
use alloc::vec::Vec;

/// Every logical block is one 4 KiB package block.
pub const BLOCK_SIZE: u32 = 0x1000;

const MINIMUM_PACKAGE_SIZE: u64 = 0xD000;
const MINIMUM_TABLE_BLOCKS: u32 = 16;
const MAXIMUM_TABLE_BLOCKS: u32 = 4096;
const ENTRY_SIZE: usize = 64;
// Data blocks covered by one hash table block; the physical layout restarts
// after each group (see block_adjustment).
const BLOCKS_PER_HASH_TABLE: u32 = 170;
const MAXIMUM_NAME_LENGTH: usize = 40;
const ROOT_PARENT: u16 = 0xFFFF;

fn read_be16(bytes: &[u8]) -> u16 {
    ((bytes[0] as u16) << 8) | bytes[1] as u16
}

fn read_be32(bytes: &[u8]) -> u32 {
    ((bytes[0] as u32) << 24)
        | ((bytes[1] as u32) << 16)
        | ((bytes[2] as u32) << 8)
        | bytes[3] as u32
}

fn read_le16(bytes: &[u8]) -> u16 {
    bytes[0] as u16 | ((bytes[1] as u16) << 8)
}

fn read_le24(bytes: &[u8]) -> u32 {
    bytes[0] as u32 | ((bytes[1] as u32) << 8) | ((bytes[2] as u32) << 16)
}

/// One file-table entry. Names and paths are byte strings, exactly as they are
/// stored: a package is not required to use UTF-8 for either.
#[derive(Clone, Debug)]
pub struct Entry {
    pub table_index: u16,
    pub parent_index: u16,
    pub size: u32,
    pub start_block: u32,
    pub block_count: u32,
    pub is_directory: bool,
    pub is_contiguous: bool,
    pub name: Vec<u8>,
    pub path: Vec<u8>,
}

/// An open, validated package.
pub struct Package {
    reader: Reader,
    magic: [u8; 4],
    magic_c: CString,
    entries: Vec<Entry>,
    // NUL-terminated copies handed to the C ABI; index-parallel to entries.
    strings: Vec<(CString, CString)>,
    exact: BTreeMap<Vec<u8>, usize>,
    folded: BTreeMap<Vec<u8>, usize>,
    data_start: u32,
    hash_stride: u32,
}

impl Package {
    /// Opens a package and parses its file table. Nothing is extracted and no
    /// game data is copied: only the 4 KiB-aligned table is read.
    pub fn open(path: &[u8]) -> Result<Package, Error> {
        let mut reader = Reader::open(path)?;
        let file_size = reader.size();
        if file_size < MINIMUM_PACKAGE_SIZE {
            return Err("File is too small to be an STFS package");
        }

        let mut magic = [0u8; 4];
        reader.read_at(0, &mut magic)?;
        if &magic != b"LIVE" && &magic != b"PIRS" && &magic != b"CON " {
            return Err("Unsupported package magic (expected LIVE, PIRS, or CON)");
        }

        let mut indicator = [0u8; 2];
        reader.read_at(0xC032, &mut indicator)?;
        let data_start = if read_be16(&indicator) == ROOT_PARENT {
            0xC000
        } else {
            0xD000
        };
        let hash_stride = if data_start == 0xC000 { 0x1000 } else { 0x2000 };

        let mut cluster = [0u8; 2];
        reader.read_at(data_start as u64 + 0x2F, &mut cluster)?;
        let table_blocks = core::cmp::max(read_le16(&cluster) as u32, MINIMUM_TABLE_BLOCKS);
        let available_blocks = (file_size - data_start as u64) / BLOCK_SIZE as u64;
        if table_blocks > MAXIMUM_TABLE_BLOCKS || table_blocks as u64 > available_blocks {
            return Err("STFS file table block count is outside safe bounds");
        }

        let mut table = vec![0u8; table_blocks as usize * BLOCK_SIZE as usize];
        reader.read_at(data_start as u64, &mut table)?;

        let slot_count = table.len() / ENTRY_SIZE;
        let mut directory_paths: Vec<Option<Vec<u8>>> = vec![None; slot_count];
        let mut entries: Vec<Entry> = Vec::new();

        for index in 0..slot_count {
            let raw = &table[index * ENTRY_SIZE..(index + 1) * ENTRY_SIZE];
            let name_flags = raw[40];
            let name_length = (name_flags & 0x3F) as usize;
            if name_length == 0 {
                break;
            }
            if name_length > MAXIMUM_NAME_LENGTH {
                return Err("STFS entry has an invalid name length");
            }

            let name = raw[..name_length].to_vec();
            let is_directory = name_flags & 0x80 != 0;
            let is_contiguous = name_flags & 0x40 != 0;
            let block_count = read_le24(&raw[41..]);
            let secondary_block_count = read_le24(&raw[44..]);
            let start_block = read_le24(&raw[47..]);
            let parent_index = read_be16(&raw[50..]);
            // The entry size is big-endian, like the parent index; the block
            // fields above are little-endian.
            let size = read_be32(&raw[52..]);

            if !safe_component(&name) {
                return Err("STFS entry contains an unsafe path component");
            }
            if block_count != secondary_block_count {
                return Err("STFS entry contains inconsistent block counts");
            }

            let mut entry_path: Vec<u8> = Vec::new();
            if parent_index != ROOT_PARENT {
                match directory_paths.get(parent_index as usize) {
                    Some(Some(parent)) => {
                        entry_path.extend_from_slice(parent);
                        entry_path.push(b'/');
                    }
                    _ => return Err("STFS entry refers to an unknown parent directory"),
                }
            }
            entry_path.extend_from_slice(&name);

            if is_directory {
                directory_paths[index] = Some(entry_path.clone());
            }

            entries.push(Entry {
                table_index: index as u16,
                parent_index,
                size,
                start_block,
                block_count,
                is_directory,
                is_contiguous,
                name,
                path: entry_path,
            });
        }

        if entries.is_empty() {
            return Err("STFS package contains no readable file-table entries");
        }

        // Lookup index. A duplicate path keeps its first entry, which is what
        // the C++ linear scan returned.
        let mut exact: BTreeMap<Vec<u8>, usize> = BTreeMap::new();
        let mut folded: BTreeMap<Vec<u8>, usize> = BTreeMap::new();
        let mut strings = Vec::with_capacity(entries.len());
        for (index, entry) in entries.iter().enumerate() {
            exact.entry(entry.path.clone()).or_insert(index);
            folded.entry(fold_ascii(&entry.path)).or_insert(index);
            strings.push((
                CString::new(entry.name.clone()).unwrap_or_default(),
                CString::new(entry.path.clone()).unwrap_or_default(),
            ));
        }

        Ok(Package {
            reader,
            magic,
            magic_c: CString::new(&magic[..]).unwrap_or_default(),
            entries,
            strings,
            exact,
            folded,
            data_start,
            hash_stride,
        })
    }

    pub fn magic(&self) -> &[u8; 4] {
        &self.magic
    }

    /// The magic as a NUL-terminated string for the C ABI.
    pub fn magic_cstr(&self) -> *const core::ffi::c_char {
        self.magic_c.as_ptr()
    }

    pub fn file_size(&self) -> u64 {
        self.reader.size()
    }

    pub fn data_start(&self) -> u32 {
        self.data_start
    }

    pub fn entries(&self) -> &[Entry] {
        &self.entries
    }

    pub fn entry(&self, index: usize) -> Option<&Entry> {
        self.entries.get(index)
    }

    /// NUL-terminated name and path for the C ABI.
    pub fn entry_strings(&self, index: usize) -> (*const core::ffi::c_char, *const core::ffi::c_char) {
        match self.strings.get(index) {
            Some((name, path)) => (name.as_ptr(), path.as_ptr()),
            None => (
                core::ptr::null(),
                core::ptr::null(),
            ),
        }
    }

    /// Exact match on the normalised path.
    pub fn find(&self, path: &[u8]) -> Option<usize> {
        let wanted = normalize_path(path);
        self.exact.get(&wanted).copied()
    }

    /// Exact match first, then an ASCII case-insensitive match. STFS paths are
    /// matched case-insensitively by the console filesystem and by XNA/XACT
    /// content APIs that do not preserve case.
    pub fn find_ignore_case(&self, path: &[u8]) -> Option<usize> {
        if let Some(index) = self.find(path) {
            return Some(index);
        }
        let wanted = fold_ascii(&normalize_path(path));
        self.folded.get(&wanted).copied()
    }

    /// Reads a range of one entry, skipping hash-table blocks.
    ///
    /// Blocks stay physically consecutive up to the next hash table, so one
    /// read covers a whole run instead of one seek and read per block.
    pub fn read_range(&mut self, index: usize, offset: u64, out: &mut [u8]) -> Result<(), Error> {
        let (size, block_count, is_directory, is_contiguous, start_block) = match self.entries.get(index) {
            Some(entry) => (
                entry.size as u64,
                entry.block_count,
                entry.is_directory,
                entry.is_contiguous,
                entry.start_block,
            ),
            None => return Err("No such STFS entry"),
        };

        if is_directory {
            return Err("Cannot read a directory entry");
        }
        if !is_contiguous && size != 0 {
            return Err("Fragmented STFS files are not implemented");
        }
        if offset > size || out.len() as u64 > size - offset {
            return Err("Requested range is outside the STFS entry");
        }
        if out.is_empty() {
            return Ok(());
        }

        let needed_blocks = (size + BLOCK_SIZE as u64 - 1) / BLOCK_SIZE as u64;
        if (block_count as u64) < needed_blocks {
            return Err("STFS entry does not contain enough blocks for its declared size");
        }

        let data_start = self.data_start as u64;
        let hash_stride = self.hash_stride;
        let mut file_offset = offset;
        let mut written = 0usize;

        while written < out.len() {
            let relative_block = (file_offset / BLOCK_SIZE as u64) as u32;
            let offset_in_block = (file_offset % BLOCK_SIZE as u64) as usize;
            let logical_block = start_block + relative_block;
            let physical = data_start
                + logical_block as u64 * BLOCK_SIZE as u64
                + block_adjustment(logical_block, hash_stride)
                + offset_in_block as u64;

            let blocks_in_run = BLOCKS_PER_HASH_TABLE - logical_block % BLOCKS_PER_HASH_TABLE;
            let run_bytes = blocks_in_run as usize * BLOCK_SIZE as usize - offset_in_block;
            let amount = core::cmp::min(out.len() - written, run_bytes);

            self.reader.read_at(physical, &mut out[written..written + amount])?;
            written += amount;
            file_offset += amount as u64;
        }

        Ok(())
    }

    /// Reads a whole entry into `out`, which must be `entry.size` bytes long.
    pub fn read(&mut self, index: usize, out: &mut [u8]) -> Result<(), Error> {
        let (size, is_directory) = match self.entries.get(index) {
            Some(entry) => (entry.size as usize, entry.is_directory),
            None => return Err("No such STFS entry"),
        };
        if size == 0 {
            return if is_directory {
                Err("Cannot read a directory entry")
            } else {
                Ok(())
            };
        }
        if out.len() != size {
            return Err("Output buffer does not match the STFS entry size");
        }
        self.read_range(index, 0, out)
    }

    /// Writes one entry to `output`. A failed extract leaves no partial file.
    pub fn extract(&mut self, index: usize, output: &[u8]) -> Result<(), Error> {
        let (size, is_directory) = match self.entries.get(index) {
            Some(entry) => (entry.size as u64, entry.is_directory),
            None => return Err("No such STFS entry"),
        };
        if is_directory {
            return Err("Cannot extract a directory entry");
        }

        let mut writer = Writer::create(output)?;
        let mut buffer = vec![0u8; BLOCK_SIZE as usize];
        let mut offset = 0u64;
        let mut failure: Option<Error> = None;

        while offset < size {
            let amount = core::cmp::min(buffer.len() as u64, size - offset) as usize;
            if let Err(error) = self.read_range(index, offset, &mut buffer[..amount]) {
                failure = Some(error);
                break;
            }
            if let Err(error) = writer.write_all(&buffer[..amount]) {
                failure = Some(error);
                break;
            }
            offset += amount as u64;
        }

        if let Some(error) = failure {
            drop(writer);
            io::delete(output);
            return Err(error);
        }

        match writer.finish() {
            Ok(()) => Ok(()),
            Err(error) => {
                io::delete(output);
                Err(error)
            }
        }
    }
}

/// True when the first four bytes are an STFS package magic.
pub fn has_stfs_magic(path: &[u8]) -> bool {
    let mut reader = match Reader::open(path) {
        Ok(reader) => reader,
        Err(_) => return false,
    };
    let mut magic = [0u8; 4];
    reader.read_at(0, &mut magic).is_ok()
        && (&magic == b"LIVE" || &magic == b"PIRS" || &magic == b"CON ")
}

/// Physical offset of the hash tables that precede `block`.
fn block_adjustment(mut block: u32, hash_stride: u32) -> u64 {
    let mut result = 0u64;
    while block >= BLOCKS_PER_HASH_TABLE {
        block /= BLOCKS_PER_HASH_TABLE;
        result += (block as u64 + 1) * hash_stride as u64;
    }
    result
}

/// Collapses backslashes, repeated separators and trailing separators.
pub fn normalize_path(path: &[u8]) -> Vec<u8> {
    let mut result = Vec::with_capacity(path.len());
    let mut previous_slash = false;
    for &value in path {
        let c = if value == b'\\' { b'/' } else { value };
        if c == b'/' {
            if result.is_empty() || previous_slash {
                continue;
            }
            previous_slash = true;
        } else {
            previous_slash = false;
        }
        result.push(c);
    }
    while result.last() == Some(&b'/') {
        result.pop();
    }
    result
}

/// ASCII-only case folding, matching the C++ comparison.
fn fold_ascii(path: &[u8]) -> Vec<u8> {
    path.iter()
        .map(|&c| if c.is_ascii_uppercase() { c + 32 } else { c })
        .collect()
}

/// Rejects empty, relative and separator-carrying components.
fn safe_component(name: &[u8]) -> bool {
    if name.is_empty() || name == b"." || name == b".." {
        return false;
    }
    name.iter()
        .all(|&c| c >= 0x20 && c != 0x7F && c != b'/' && c != b'\\' && c != b':')
}
