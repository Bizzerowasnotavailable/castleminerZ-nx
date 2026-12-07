cmake_minimum_required(VERSION 3.20)
project(castleminerz_tools VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# The STFS package reader, package discovery and game-image inspection also have
# a Rust implementation in rust/cmz-core, linked through a C ABI by
# source/cmz_rust.cpp. It is used automatically when cargo is on PATH; pass
# -DCMZ_RUST_CORE=OFF to build the original C++ implementation instead.
find_program(CMZ_CARGO_EXECUTABLE cargo)
if(CMZ_CARGO_EXECUTABLE)
    set(CMZ_RUST_CORE_DEFAULT ON)
else()
    set(CMZ_RUST_CORE_DEFAULT OFF)
endif()
option(CMZ_RUST_CORE
    "Use the Rust core in rust/cmz-core instead of the C++ STFS core"
    ${CMZ_RUST_CORE_DEFAULT})

if(CMZ_RUST_CORE AND NOT CMZ_CARGO_EXECUTABLE)
    message(FATAL_ERROR "CMZ_RUST_CORE=ON requires cargo on PATH.")
endif()

add_library(cmz_stfs
    source/stfs.cpp
    source/stfs_devoptab.cpp
    source/game_image.cpp
    source/package_search.cpp
    source/cmz_rust.cpp
)
target_include_directories(cmz_stfs PUBLIC include)

if(MSVC)
    target_compile_options(cmz_stfs PRIVATE /W4 /permissive-)
else()
    target_compile_options(cmz_stfs PRIVATE -Wall -Wextra -Wpedantic)
endif()

if(CMZ_RUST_CORE)
    if(MSVC)
        set(CMZ_RUST_LIBRARY "${CMAKE_CURRENT_SOURCE_DIR}/rust/target/release/cmz_core_ffi.lib")
    else()
        set(CMZ_RUST_LIBRARY "${CMAKE_CURRENT_SOURCE_DIR}/rust/target/release/libcmz_core_ffi.a")
    endif()

    add_custom_target(cmz_rust_core
        COMMAND ${CMZ_CARGO_EXECUTABLE} build --release
                --manifest-path ${CMAKE_CURRENT_SOURCE_DIR}/rust/Cargo.toml
                -p cmz-core-ffi
        BYPRODUCTS ${CMZ_RUST_LIBRARY}
        COMMENT "Building the Rust core (rust/cmz-core)"
        VERBATIM)

    target_compile_definitions(cmz_stfs PUBLIC CMZ_RUST_CORE=1)
    target_link_libraries(cmz_stfs PRIVATE ${CMZ_RUST_LIBRARY})
    add_dependencies(cmz_stfs cmz_rust_core)

    if(NOT MSVC)
        find_package(Threads REQUIRED)
        target_link_libraries(cmz_stfs PRIVATE m Threads::Threads ${CMAKE_DL_LIBS})
    endif()

    message(STATUS "STFS core: Rust (rust/cmz-core)")
else()
    message(STATUS "STFS core: C++")
endif()

add_executable(cmztool tools/cmztool.cpp)
target_link_libraries(cmztool PRIVATE cmz_stfs)

include(CTest)
if(BUILD_TESTING)
    add_executable(stfs_tests tests/stfs_tests.cpp)
    target_link_libraries(stfs_tests PRIVATE cmz_stfs)
    add_test(NAME stfs_tests COMMAND stfs_tests)

    if(CMZ_RUST_CORE)
        add_test(NAME rust_core_tests
            COMMAND ${CMZ_CARGO_EXECUTABLE} test --release
                    --manifest-path ${CMAKE_CURRENT_SOURCE_DIR}/rust/Cargo.toml
                    -p cmz-core)
    endif()
endif()
