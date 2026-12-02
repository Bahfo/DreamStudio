cmake_minimum_required(VERSION 3.16)

project(binary_inspector
    VERSION 0.1.0
    LANGUAGES CXX
)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(binary_inspector SHARED
    src/inspector.cpp
)

target_include_directories(binary_inspector
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}/include
)

set(INSPECTOR_OUTPUT_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../native/build/lib")

set_target_properties(binary_inspector PROPERTIES
    OUTPUT_NAME "inspector"
    LIBRARY_OUTPUT_DIRECTORY "${INSPECTOR_OUTPUT_DIR}"
    ARCHIVE_OUTPUT_DIRECTORY "${INSPECTOR_OUTPUT_DIR}"
    # Windows: a DLL is a RUNTIME artifact, and MSVC exports no symbols unless asked to.
    RUNTIME_OUTPUT_DIRECTORY "${INSPECTOR_OUTPUT_DIR}"
    WINDOWS_EXPORT_ALL_SYMBOLS ON
    C_VISIBILITY_PRESET default
    VISIBILITY_INLINES_HIDDEN OFF
)

# Keep single-configuration paths for multi-configuration generators (Visual Studio).
foreach(config_type ${CMAKE_CONFIGURATION_TYPES})
    string(TOUPPER "${config_type}" config_upper)
    set_target_properties(binary_inspector PROPERTIES
        LIBRARY_OUTPUT_DIRECTORY_${config_upper} "${INSPECTOR_OUTPUT_DIR}"
        ARCHIVE_OUTPUT_DIRECTORY_${config_upper} "${INSPECTOR_OUTPUT_DIR}"
        RUNTIME_OUTPUT_DIRECTORY_${config_upper} "${INSPECTOR_OUTPUT_DIR}"
    )
endforeach()

if(MSVC)
    target_compile_options(binary_inspector PRIVATE /O2 /W4)
else()
    target_compile_options(binary_inspector PRIVATE -fPIC -O2 -Wall -Wextra)
endif()