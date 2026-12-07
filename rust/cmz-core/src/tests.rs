//! Unit tests for the Rust core.
//!
//! They build small synthetic packages in the temporary directory, mirroring
//! `tests/stfs_tests.cpp`, so the C++ and Rust cores are checked against the
//! same expectations. No game data is used or produced.

use crate::game_image;
use crate::stfs::{self, Package};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU32, Ordering};

const DATA_START: usize = 0xC000;
const PACKAGE_SIZE: usize = 0xC0000;
const BLOCK: usize = 0x1000;
const ROOT_PARENT: u16 = 0xFFFF;

static COUNTER: AtomicU32 = AtomicU32::new(0);

/// A temporary file that removes itself when the test ends.
struct TempFile {
    path: PathBuf,
}

impl TempFile {
    fn new() -> TempFile {
        let id = COUNTER.fetch_add(1, Ordering::SeqCst);
        let path = std::env::temp_dir().join(format!(
            "cmz-core-{}-{}.bin",
            std::process::id(),
            id
        ));
        TempFile { path }
    }

    fn path(&self) -> &Path {
        &self.path
    }

    fn argument(&self) -> Vec<u8> {
        self.path.to_string_lossy().into_owned().into_bytes()
    }
}

impl Drop for TempFile {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.path);
    }
}

fn write_be16(data: &mut [u8], offset: usize, value: u32) {
    data[offset] = (value >> 8) as u8;
    data[offset + 1] = value as u8;
}

fn write_be32(data: &mut [u8], offset: usize, value: u32) {
    data[offset] = (value >> 24) as u8;
    data[offset + 1] = (value >> 16) as u8;
    data[offset + 2] = (value >> 8) as u8;
    data[offset + 3] = value as u8;
}

fn write_le16(data: &mut [u8], offset: usize, value: u32) {
    data[offset] = value as u8;
    data[offset + 1] = (value >> 8) as u8;
}

fn write_le24(data: &mut [u8], offset: usize, value: u32) {
    data[offset] = value as u8;
    data[offset + 1] = (value >> 8) as u8;
    data[offset + 2] = (value >> 16) as u8;
}

fn write_le32(data: &mut [u8], offset: usize, value: u32) {
    data[offset] = value as u8;
    data[offset + 1] = (value >> 8) as u8;
    data[offset + 2] = (value >> 16) as u8;
    data[offset + 3] = (value >> 24) as u8;
}

/// Builds a package image with a LIVE header and one file-table block.
struct Builder {
    data: Vec<u8>,
    next: usize,
}

impl Builder {
    fn new() -> Builder {
        let mut data = vec![0u8; PACKAGE_SIZE];
        data[..4].copy_from_slice(b"LIVE");
        write_be16(&mut data, 0xC032, ROOT_PARENT as u32);
        Builder { data, next: 0 }
    }

    fn entry(
        &mut self,
        name: &[u8],
        directory: bool,
        contiguous: bool,
        parent: u16,
        start_block: u32,
        size: u32,
    ) -> usize {
        let index = self.next;
        self.next += 1;
        let base = DATA_START + index * 64;
        let length = name.len().min(63);
        self.data[base..base + length].copy_from_slice(&name[..length]);

        let mut flags = length as u8;
        if contiguous {
            flags |= 0x40;
        }
        if directory {
            flags |= 0x80;
        }
        self.data[base + 40] = flags;

        let blocks = if size == 0 { 0 } else { (size + 0xFFF) / 0x1000 };
        write_le24(&mut self.data, base + 41, blocks);
        write_le24(&mut self.data, base + 44, blocks);
        write_le24(&mut self.data, base + 47, start_block);
        write_be16(&mut self.data, base + 50, parent as u32);
        write_be32(&mut self.data, base + 52, size);
        index
    }

    fn set_secondary_blocks(&mut self, index: usize, blocks: u32) {
        let base = DATA_START + index * 64;
        write_le24(&mut self.data, base + 44, blocks);
    }

    /// Stores bytes at the physical position of `start_block` (before any hash
    /// table), so a caller can place data that crosses a hash-table boundary.
    fn store(&mut self, start_block: u32, bytes: &[u8]) {
        let base = DATA_START + start_block as usize * BLOCK;
        self.data[base..base + bytes.len()].copy_from_slice(bytes);
    }

    fn save(&self) -> TempFile {
        let file = TempFile::new();
        std::fs::write(&file.path, &self.data).expect("synthetic package is writable");
        file
    }
}

/// The same package `tests/stfs_tests.cpp` builds.
fn simple_package() -> TempFile {
    let mut builder = Builder::new();
    builder.entry(b"root", true, true, ROOT_PARENT, 0, 0);
    builder.entry(b"hello.bin", false, true, 0, 16, 5);
    builder.entry(b"crosses-hash-table.bin", false, true, 0, 169, 0x1001);
    builder.entry(b"Content", true, true, 0, 0, 0);
    builder.entry(b"LoadScreen.xnb", false, true, 3, 32, 3);
    builder.store(16, b"hello");
    builder.store(32, b"XNB");
    builder.store(169, &[b'A'; BLOCK]);
    // Logical block 170 is the first block after a hash table, so it is stored
    // at physical block 172 with the default 0x1000-byte hash stride.
    builder.store(172, b"Z");
    builder.save()
}

/// A minimal IL-only PE32+ image, enough for the COM descriptor inspection.
fn pe_image(flags: u32) -> Vec<u8> {
    const PE_OFFSET: usize = 0x80;
    const OPTIONAL: usize = 0x98;

    let mut image = vec![0u8; 0x400];
    image[0] = b'M';
    image[1] = b'Z';
    write_le32(&mut image, 0x3C, PE_OFFSET as u32);
    image[PE_OFFSET..PE_OFFSET + 4].copy_from_slice(b"PE\0\0");
    write_le16(&mut image, PE_OFFSET + 6, 0); // section count
    write_le16(&mut image, PE_OFFSET + 20, 0xF0); // optional header size
    write_le16(&mut image, OPTIONAL, 0x20B); // PE32+
    write_le32(&mut image, OPTIONAL + 60, 0x200); // size of headers
    write_le32(&mut image, OPTIONAL + 108, 16); // data directory count
    let cli = OPTIONAL + 112 + 14 * 8;
    write_le32(&mut image, cli, 0x100); // CLI directory RVA
    write_le32(&mut image, cli + 4, 0x48); // CLI directory size
    write_le32(&mut image, 0x100, 0x48); // CLI header size
    write_le32(&mut image, 0x110, flags); // COM image flags
    image
}

#[test]
fn opens_and_reads_the_entry_table() {
    let file = simple_package();
    let mut package = Package::open(&file.argument()).expect("package opens");

    assert_eq!(package.magic(), b"LIVE");
    assert_eq!(package.entries().len(), 5);
    assert_eq!(package.file_size(), PACKAGE_SIZE as u64);
    assert_eq!(package.data_start(), DATA_START as u32);

    let index = package.find(b"/root//hello.bin/").expect("normalised lookup");
    assert_eq!(package.entries()[index].size, 5);
    assert_eq!(package.entries()[index].table_index, 1);

    let mut bytes = vec![0u8; 5];
    package.read_range(index, 0, &mut bytes).expect("read");
    assert_eq!(bytes, b"hello".to_vec());

    package.read(index, &mut bytes).expect("read whole entry");
    assert_eq!(bytes, b"hello".to_vec());
}

#[test]
fn reads_across_a_hash_table_boundary() {
    let file = simple_package();
    let mut package = Package::open(&file.argument()).expect("package opens");
    let crossing = package
        .find(b"root/crosses-hash-table.bin")
        .expect("crossing entry");

    let mut whole = vec![0u8; 0x1001];
    package.read_range(crossing, 0, &mut whole).expect("whole read");
    assert_eq!(whole[0], b'A');
    assert_eq!(whole[0xFFF], b'A');
    assert_eq!(whole[0x1000], b'Z');

    let mut boundary = [0u8; 3];
    package
        .read_range(crossing, 0xFFE, &mut boundary)
        .expect("partial boundary read");
    assert_eq!(boundary, [b'A', b'A', b'Z']);

    // Sequential chunks start where the previous read stopped, so they skip the
    // seek, and the last chunk splits at the hash-table boundary inside a run.
    let mut chunked = vec![0u8; whole.len()];
    let mut offset = 0usize;
    while offset < chunked.len() {
        let amount = (chunked.len() - offset).min(0x700);
        package
            .read_range(crossing, offset as u64, &mut chunked[offset..offset + amount])
            .expect("chunked read");
        offset += amount;
    }
    assert_eq!(chunked, whole);
}

#[test]
fn rejects_reads_outside_the_entry() {
    let file = simple_package();
    let mut package = Package::open(&file.argument()).expect("package opens");
    let crossing = package
        .find(b"root/crosses-hash-table.bin")
        .expect("crossing entry");

    let mut byte = [0u8; 1];
    let error = package
        .read_range(crossing, 0x1001, &mut byte)
        .expect_err("out-of-range read is rejected");
    assert!(!error.is_empty());
}

#[test]
fn lookup_is_exact_then_case_insensitive() {
    let file = simple_package();
    let package = Package::open(&file.argument()).expect("package opens");

    assert!(package.find(b"ROOT/HELLO.BIN").is_none());
    let insensitive = package
        .find_ignore_case(b"ROOT/Hello.Bin")
        .expect("case-insensitive lookup");
    assert_eq!(
        package.entries()[insensitive].path.as_slice(),
        b"root/hello.bin".as_slice()
    );
    assert!(package.find_ignore_case(b"root/missing.bin").is_none());
}

#[test]
fn finds_the_content_directory() {
    let file = simple_package();
    let package = Package::open(&file.argument()).expect("package opens");
    assert_eq!(
        game_image::content_directory(&package).as_deref(),
        Some(b"root/Content".as_slice())
    );
}

#[test]
fn extracts_exactly_the_entry_bytes() {
    let file = simple_package();
    let mut package = Package::open(&file.argument()).expect("package opens");
    let output = TempFile::new();

    let hello = package.find(b"root/hello.bin").expect("hello entry");
    package.extract(hello, &output.argument()).expect("extract");
    assert_eq!(std::fs::read(output.path()).unwrap(), b"hello".to_vec());

    let root = package.find(b"root").expect("root entry");
    assert!(package.extract(root, &output.argument()).is_err());
}

#[test]
fn detects_package_magic_only() {
    let file = simple_package();
    assert!(stfs::has_stfs_magic(&file.argument()));

    let other = TempFile::new();
    std::fs::write(other.path(), b"not a package").unwrap();
    assert!(!stfs::has_stfs_magic(&other.argument()));
    assert!(!stfs::has_stfs_magic(b"/nonexistent/cmz-core-test-package"));
}

#[test]
fn rejects_packages_that_fail_validation() {
    let tiny = TempFile::new();
    std::fs::write(tiny.path(), b"LIVE").unwrap();
    assert!(Package::open(&tiny.argument()).is_err());

    let mut bad_magic = Builder::new();
    bad_magic.entry(b"root", true, true, ROOT_PARENT, 0, 0);
    let data = bad_magic.save();
    std::fs::write(data.path(), {
        let mut bytes = std::fs::read(data.path()).unwrap();
        bytes[..4].copy_from_slice(b"JUNK");
        bytes
    })
    .unwrap();
    assert!(Package::open(&data.argument()).is_err());

    let mut unsafe_name = Builder::new();
    unsafe_name.entry(b"root", true, true, ROOT_PARENT, 0, 0);
    unsafe_name.entry(b"bad:name", false, true, 0, 8, 1);
    let unsafe_package = unsafe_name.save();
    assert!(Package::open(&unsafe_package.argument()).is_err());

    let mut inconsistent = Builder::new();
    inconsistent.entry(b"root", true, true, ROOT_PARENT, 0, 0);
    inconsistent.entry(b"file.bin", false, true, 0, 8, 1);
    inconsistent.set_secondary_blocks(1, 7);
    let inconsistent_package = inconsistent.save();
    assert!(Package::open(&inconsistent_package.argument()).is_err());

    let mut orphan = Builder::new();
    orphan.entry(b"root", true, true, ROOT_PARENT, 0, 0);
    orphan.entry(b"file.bin", false, true, 5, 8, 1);
    let orphan_package = orphan.save();
    assert!(Package::open(&orphan_package.argument()).is_err());

    let mut long_name = Builder::new();
    long_name.entry(b"root", true, true, ROOT_PARENT, 0, 0);
    long_name.entry(&[b'x'; 41], false, true, 0, 8, 1);
    let long_name_package = long_name.save();
    assert!(Package::open(&long_name_package.argument()).is_err());

    let empty = Builder::new().save();
    assert!(Package::open(&empty.argument()).is_err());
    drop(data);
}

#[test]
fn rejects_fragmented_files() {
    let mut builder = Builder::new();
    builder.entry(b"root", true, true, ROOT_PARENT, 0, 0);
    builder.entry(b"fragmented.bin", false, false, 0, 8, 4);
    builder.store(8, b"data");
    let file = builder.save();

    let mut package = Package::open(&file.argument()).expect("package opens");
    let index = package.find(b"root/fragmented.bin").expect("entry");
    let mut bytes = [0u8; 4];
    let error = package
        .read_range(index, 0, &mut bytes)
        .expect_err("fragmented read is rejected");
    assert!(error.contains("Fragmented"));
}

#[test]
fn accepts_an_empty_file() {
    let mut builder = Builder::new();
    builder.entry(b"root", true, true, ROOT_PARENT, 0, 0);
    builder.entry(b"empty.bin", false, true, 0, 0, 0);
    let file = builder.save();

    let mut package = Package::open(&file.argument()).expect("package opens");
    let index = package.find(b"root/empty.bin").expect("entry");
    package.read_range(index, 0, &mut []).expect("empty read");
}

#[test]
fn inspects_game_image_metadata() {
    let mut builder = Builder::new();
    builder.entry(b"584E07D1", true, true, ROOT_PARENT, 0, 0);
    builder.entry(b"CastleMinerZ.exe", false, true, 0, 8, 0x400);
    builder.entry(b"DNA.Common.dll", false, true, 0, 9, 16);
    builder.entry(b"Content", true, true, 0, 0, 0);
    builder.entry(b"LoadScreen.xnb", false, true, 3, 10, 4);
    builder.store(8, &pe_image(1));
    builder.store(9, b"managed-payload!");
    builder.store(10, b"XNBx");
    let file = builder.save();

    let mut package = Package::open(&file.argument()).expect("package opens");
    assert_eq!(
        game_image::content_directory(&package).as_deref(),
        Some(b"584E07D1/Content".as_slice())
    );

    let report = game_image::inspect(&mut package);
    assert!(report.recognized);
    assert!(report.managed_executable);
    assert!(!report.supported_build);
    assert!(!report.assets_ready);
    assert_eq!(report.file_count, 3);
    assert_eq!(report.content_file_count, 1);
    assert!(report
        .missing
        .iter()
        .any(|path| path == "584E07D1/Content/Sounds.xwb"));
    assert!(report
        .problems
        .iter()
        .any(|problem| problem.contains("unsupported size")));
}

#[test]
fn rejects_a_native_executable() {
    let mut builder = Builder::new();
    builder.entry(b"584E07D1", true, true, ROOT_PARENT, 0, 0);
    builder.entry(b"CastleMinerZ.exe", false, true, 0, 8, 0x400);
    builder.entry(b"DNA.Common.dll", false, true, 0, 9, 16);
    builder.store(8, &pe_image(0x10)); // COMIMAGE_FLAGS_NATIVE_ENTRY_POINT
    builder.store(9, b"managed-payload!");
    let file = builder.save();

    let mut package = Package::open(&file.argument()).expect("package opens");
    let report = game_image::inspect(&mut package);
    assert!(report.recognized);
    assert!(!report.managed_executable);
    assert!(report
        .problems
        .iter()
        .any(|problem| problem.contains("not an IL-only PE image")));
}
