// C++ view over the Rust core in rust/cmz-core.
//
// CMZ_RUST_CORE selects this implementation: CMake sets it when cargo is
// available, and the Switch Makefile sets it when the Switch archive has been
// built (scripts/build-rust-core.sh). source/stfs.cpp and source/game_image.cpp
// then compile to nothing, and this file provides the same cmz::StfsPackage,
// cmz::inspect_game_image and cmz::content_directory_path behaviour on top of
// the Rust implementations.
//
// The public interface is unchanged, so the STFS devoptab, the bootstrap NRO,
// the runtime host and the host tools do not need to know which core they were
// linked against.

#ifdef CMZ_RUST_CORE

#include "cmz/game_image.hpp"
#include "cmz/stfs.hpp"

#include <cstddef>
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

namespace {

extern "C" {

struct CmzRustEntry {
    std::uint16_t table_index;
    std::uint16_t parent_index;
    std::uint32_t size;
    std::uint32_t start_block;
    std::uint32_t block_count;
    std::uint8_t is_directory;
    std::uint8_t is_contiguous;
    const char* name;
    const char* path;
};

struct CmzRustReport {
    int recognized;
    int managed_executable;
    int supported_build;
    int assets_ready;
    std::size_t file_count;
    std::size_t content_file_count;
    std::size_t missing_count;
    std::size_t problem_count;
};

std::uint8_t cmz_rust_has_stfs_magic(const char* path);
void* cmz_rust_package_open(const char* path, char* error,
                            std::size_t error_length);
void cmz_rust_package_close(void* package);
const char* cmz_rust_package_magic(const void* package);
std::uint64_t cmz_rust_package_file_size(const void* package);
std::uint32_t cmz_rust_package_data_start(const void* package);
std::size_t cmz_rust_entry_count(const void* package);
std::uint8_t cmz_rust_entry(const void* package, std::size_t index,
                            CmzRustEntry* entry);
std::uint8_t cmz_rust_find(const void* package, const char* path,
                           std::size_t* index);
std::uint8_t cmz_rust_find_ignore_case(const void* package, const char* path,
                                       std::size_t* index);
std::uint8_t cmz_rust_read_range(void* package, std::size_t index,
                                 std::uint64_t offset, void* output,
                                 std::size_t length, char* error,
                                 std::size_t error_length);
std::uint8_t cmz_rust_extract(void* package, std::size_t index,
                              const char* output, char* error,
                              std::size_t error_length);
void* cmz_rust_report_inspect(void* package);
void cmz_rust_report_free(void* report);
std::uint8_t cmz_rust_report_fill(const void* report, CmzRustReport* out);
const char* cmz_rust_report_missing(const void* report, std::size_t index);
const char* cmz_rust_report_problem(const void* report, std::size_t index);
std::uint8_t cmz_rust_content_directory(const void* package, char* output,
                                        std::size_t length);

} // extern "C"

constexpr std::size_t kMessageSize = 512;

std::string message_or(const char* message, const char* fallback) {
    return message != nullptr && message[0] != '\0' ? std::string(message)
                                                    : std::string(fallback);
}

// Entries live in one contiguous vector and find() hands out pointers into it,
// so the position is the index itself. The table-index scan covers a caller
// that kept an entry pointer from somewhere else.
std::size_t index_of(const std::vector<cmz::StfsEntry>& entries,
                     const cmz::StfsEntry& entry) {
    if (!entries.empty()) {
        const cmz::StfsEntry* base = entries.data();
        if (&entry >= base && &entry < base + entries.size()) {
            return static_cast<std::size_t>(&entry - base);
        }
    }
    for (std::size_t index = 0; index < entries.size(); ++index) {
        if (entries[index].table_index == entry.table_index) {
            return index;
        }
    }
    return entries.size();
}

} // namespace

namespace cmz {

StfsPackage::~StfsPackage() {
    close();
}

bool StfsPackage::has_stfs_magic(const std::string& path) {
    return cmz_rust_has_stfs_magic(path.c_str()) != 0;
}

bool StfsPackage::open(const std::string& path, std::string& error) {
    close();
    error.clear();

    char message[kMessageSize] = {};
    void* handle = cmz_rust_package_open(path.c_str(), message, sizeof(message));
    if (handle == nullptr) {
        error = message_or(message, "Unable to open STFS package");
        return false;
    }
    rust_handle_ = handle;

    const char* magic = cmz_rust_package_magic(handle);
    package_magic_ = magic != nullptr ? magic : "";
    package_path_ = path;
    file_size_ = cmz_rust_package_file_size(handle);
    data_start_ = cmz_rust_package_data_start(handle);

    const std::size_t count = cmz_rust_entry_count(handle);
    entries_.reserve(count);
    for (std::size_t index = 0; index < count; ++index) {
        CmzRustEntry native{};
        if (cmz_rust_entry(handle, index, &native) == 0) {
            error = "Unable to read an STFS entry from the Rust core";
            close();
            return false;
        }

        StfsEntry entry;
        entry.table_index = native.table_index;
        entry.parent_index = native.parent_index;
        entry.size = native.size;
        entry.start_block = native.start_block;
        entry.block_count = native.block_count;
        entry.is_directory = native.is_directory != 0;
        entry.is_contiguous = native.is_contiguous != 0;
        entry.name = native.name != nullptr ? native.name : "";
        entry.path = native.path != nullptr ? native.path : "";
        entries_.push_back(std::move(entry));
    }

    return true;
}

void StfsPackage::close() {
    if (rust_handle_ != nullptr) {
        cmz_rust_package_close(rust_handle_);
        rust_handle_ = nullptr;
    }
    entries_.clear();
    entries_.shrink_to_fit();
    package_path_.clear();
    package_magic_.clear();
    file_size_ = 0;
    data_start_ = 0;
}

const StfsEntry* StfsPackage::find(const std::string& path) const {
    if (rust_handle_ == nullptr) {
        return nullptr;
    }

    std::size_t index = 0;
    if (cmz_rust_find(rust_handle_, path.c_str(), &index) == 0 ||
        index >= entries_.size()) {
        return nullptr;
    }
    return &entries_[index];
}

const StfsEntry* StfsPackage::find_ignore_case(const std::string& path) const {
    if (rust_handle_ == nullptr) {
        return nullptr;
    }

    std::size_t index = 0;
    if (cmz_rust_find_ignore_case(rust_handle_, path.c_str(), &index) == 0 ||
        index >= entries_.size()) {
        return nullptr;
    }
    return &entries_[index];
}

bool StfsPackage::read(const StfsEntry& entry,
                       std::vector<std::uint8_t>& output,
                       std::string& error) const {
    output.assign(entry.size, 0);
    if (entry.size == 0) {
        error.clear();
        return !entry.is_directory;
    }
    if (!read_range(entry, 0, output.data(), output.size(), error)) {
        output.clear();
        return false;
    }
    return true;
}

bool StfsPackage::read_range(const StfsEntry& entry, std::size_t offset,
                             void* output, std::size_t length,
                             std::string& error) const {
    error.clear();
    if (rust_handle_ == nullptr) {
        error = "No STFS package is open";
        return false;
    }

    const std::size_t index = index_of(entries_, entry);
    if (index >= entries_.size()) {
        error = "No such STFS entry";
        return false;
    }

    char message[kMessageSize] = {};
    if (cmz_rust_read_range(rust_handle_, index,
                            static_cast<std::uint64_t>(offset), output, length,
                            message, sizeof(message)) == 0) {
        error = message_or(message, "Unable to read the STFS entry");
        return false;
    }
    return true;
}

bool StfsPackage::extract(const StfsEntry& entry,
                          const std::string& output_path,
                          std::string& error) const {
    error.clear();
    if (rust_handle_ == nullptr) {
        error = "No STFS package is open";
        return false;
    }

    const std::size_t index = index_of(entries_, entry);
    if (index >= entries_.size()) {
        error = "No such STFS entry";
        return false;
    }

    char message[kMessageSize] = {};
    if (cmz_rust_extract(rust_handle_, index, output_path.c_str(), message,
                         sizeof(message)) == 0) {
        error = message_or(message, "Unable to extract the STFS entry");
        return false;
    }
    return true;
}

GameImageReport inspect_game_image(const StfsPackage& package) {
    GameImageReport report;
    void* handle = cmz_rust_report_inspect(package.rust_handle());
    if (handle == nullptr) {
        report.problems.emplace_back("Could not inspect the STFS package");
        return report;
    }

    CmzRustReport native{};
    if (cmz_rust_report_fill(handle, &native) != 0) {
        report.recognized = native.recognized != 0;
        report.managed_executable = native.managed_executable != 0;
        report.supported_build = native.supported_build != 0;
        report.assets_ready = native.assets_ready != 0;
        report.file_count = native.file_count;
        report.content_file_count = native.content_file_count;

        for (std::size_t index = 0; index < native.missing_count; ++index) {
            if (const char* path = cmz_rust_report_missing(handle, index)) {
                report.missing_files.emplace_back(path);
            }
        }
        for (std::size_t index = 0; index < native.problem_count; ++index) {
            if (const char* problem = cmz_rust_report_problem(handle, index)) {
                report.problems.emplace_back(problem);
            }
        }
    }
    cmz_rust_report_free(handle);
    return report;
}

std::string content_directory_path(const StfsPackage& package) {
    if (package.rust_handle() == nullptr) {
        return std::string();
    }

    char buffer[kMessageSize] = {};
    if (cmz_rust_content_directory(package.rust_handle(), buffer,
                                   sizeof(buffer)) == 0) {
        return std::string();
    }
    return std::string(buffer);
}

} // namespace cmz

#endif // CMZ_RUST_CORE
