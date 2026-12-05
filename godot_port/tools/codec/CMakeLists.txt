cmake_minimum_required(VERSION 3.18)
project(yzk_codec LANGUAGES CXX)

# The independent legacy witnesses qualify these kernels on native
# Linux x86-64. A target/ISA check avoids changing the scalar fallback for
# cross-builds, Android, AArch64, or a compiler with SSE2 disabled.
set(_yzk_mei_linux_sse2_default OFF)
if(CMAKE_SYSTEM_NAME STREQUAL "Linux" AND NOT CMAKE_CROSSCOMPILING
    AND CMAKE_SYSTEM_PROCESSOR MATCHES "^(x86_64|amd64|AMD64)$")
  include(CheckCXXSourceCompiles)
  check_cxx_source_compiles([=[
    #if !defined(__x86_64__) || !defined(__SSE2__)
    #error "This compiler target does not expose the Linux x86-64 SSE2 backend"
    #endif
    int main() { return 0; }
  ]=] YZK_CODEC_NATIVE_X86_64_SSE2)
  if(YZK_CODEC_NATIVE_X86_64_SSE2)
    set(_yzk_mei_linux_sse2_default ON)
  endif()
endif()
option(YZK_CODEC_EXPERIMENTAL_MEI_IDCT "Exact sparse and native SIMD MEI IDCT"
  "${_yzk_mei_linux_sse2_default}")
option(YZK_CODEC_EXPERIMENTAL_MEI_FILTER "Rolling-row exact MEI loop filter"
  "${_yzk_mei_linux_sse2_default}")
option(YZK_CODEC_EXPERIMENTAL_MEI_PREDICTION "Exact native MEI motion prediction and immutable borrowed references"
  "${_yzk_mei_linux_sse2_default}")

# Fetch the BSD-3-Clause header-only backend only for explicit opt-in. An
# unbuilt SOURCE_SUBDIR makes this a source dependency, not a nested CMake
# project with its own tests, installation policy or global target names.
option(YZK_CODEC_MEI_XSIMD "Use xsimd for supported MEI byte SIMD kernels" OFF)
if(YZK_CODEC_MEI_XSIMD)
  include(CheckCXXSourceCompiles)
  check_cxx_source_compiles([=[
    #if !((defined(__x86_64__) && defined(__SSE2__)) || (defined(__aarch64__) && defined(__ARM_NEON)))
    #error "No verified 128-bit MEI xsimd architecture"
    #endif
    int main() { return 0; }
  ]=] YZK_CODEC_HAS_MEI_BYTE_SIMD)
  if(YZK_CODEC_HAS_MEI_BYTE_SIMD)
    include(FetchContent)
    if(POLICY CMP0135)
      cmake_policy(SET CMP0135 NEW)
    endif()
    # xsimd v13.2.0 (annotated tag resolves to this immutable commit).
    FetchContent_Declare(yzk_xsimd
      URL "https://codeload.github.com/xtensor-stack/xsimd/tar.gz/1f8dd9c8e162968d9b4ff0251c56d431b8777f36"
      URL_HASH SHA256=65b05061930289ee7dd12108bd897700f5fedba608768d1a664ac5fe453075fd
      SOURCE_SUBDIR no-build-system)
    FetchContent_MakeAvailable(yzk_xsimd)
  else()
    message(STATUS "xsimd MEI byte backend unavailable for this target; using existing fallback")
  endif()
endif()

function(yzk_enable_mei_xsimd target)
  if(YZK_CODEC_MEI_XSIMD AND YZK_CODEC_HAS_MEI_BYTE_SIMD)
    target_include_directories(${target} SYSTEM PRIVATE "${yzk_xsimd_SOURCE_DIR}/include")
    target_compile_definitions(${target} PRIVATE YZK_CODEC_MEI_XSIMD)
  endif()
endfunction()

option(YZK_BUILD_GDEXTENSION "Build the Godot C++ adapter" ON)
option(YZK_CODEC_CORE_TESTS "Build standalone codec tests and benchmark" OFF)
option(YZK_CODEC_SANITIZERS "Instrument the Linux codec with AddressSanitizer and UndefinedBehaviorSanitizer" OFF)
if(YZK_CODEC_SANITIZERS AND
    (NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_CXX_COMPILER_ID STREQUAL "GNU"))
  message(FATAL_ERROR "YZK_CODEC_SANITIZERS currently requires Linux GCC")
endif()

if(NOT DEFINED AU_SOURCE_DIR OR NOT EXISTS "${AU_SOURCE_DIR}/src/dec/entis/common/erisan_decoder.cc")
  message(FATAL_ERROR "AU_SOURCE_DIR must point to the pinned arc_unpacker source tree")
endif()

file(GLOB_RECURSE AU_ENTIS_SOURCES CONFIGURE_DEPENDS "${AU_SOURCE_DIR}/src/dec/entis/*.cc")
list(FILTER AU_ENTIS_SOURCES EXCLUDE REGEX "/noa_archive_decoder\\.cc$")
list(FILTER AU_ENTIS_SOURCES EXCLUDE REGEX "/common/erisan_decoder\\.cc$")
list(FILTER AU_ENTIS_SOURCES EXCLUDE REGEX "/audio/lossy\\.cc$")
list(FILTER AU_ENTIS_SOURCES EXCLUDE REGEX "/audio/lossless\\.cc$")
list(FILTER AU_ENTIS_SOURCES EXCLUDE REGEX "/common/huffman_decoder\\.cc$")
include("${CMAKE_CURRENT_LIST_DIR}/prepare_arc_pcm8.cmake")
yzk_prepare_arc_pcm8("${AU_SOURCE_DIR}/src" "${CMAKE_CURRENT_BINARY_DIR}/yzk-au-overlay"
  YZK_PCM8_SOURCES)
include("${CMAKE_CURRENT_LIST_DIR}/prepare_arc_lossy_audio.cmake")
yzk_prepare_arc_lossy_audio("${AU_SOURCE_DIR}/src" "${CMAKE_CURRENT_BINARY_DIR}/yzk-au-overlay"
  YZK_LOSSY_AUDIO_SOURCE)
include("${CMAKE_CURRENT_LIST_DIR}/prepare_arc_erisan.cmake")
yzk_prepare_arc_erisan("${AU_SOURCE_DIR}/src" "${CMAKE_CURRENT_BINARY_DIR}/yzk-au-overlay"
  YZK_ERISAN_SOURCE YZK_ERISAN_INCLUDE_DIR)

# Preserve the extension's historical explicit load of every pinned native
# translation unit (including registration-only AU objects), while allowing
# non-Godot consumers to link a regular static archive.
add_library(yzk_codec_core_objects OBJECT
  core/container.cc
  core/erisan.cc
  core/mei_audio.cc
  core/mei_frame.cc
  core/pcm_output.cc
  core/shading.cc
  core/still_audio.cc
  core/vendor/arc_memory.cc
  "${CMAKE_CURRENT_LIST_DIR}/erisan_literal_encoder.cc"
  "${YZK_ERISAN_SOURCE}"
  "${YZK_LOSSY_AUDIO_SOURCE}"
  ${YZK_PCM8_SOURCES}
  "${AU_SOURCE_DIR}/src/types.cc"
  "${AU_SOURCE_DIR}/src/err.cc"
  "${AU_SOURCE_DIR}/src/algo/format.cc"
  "${AU_SOURCE_DIR}/src/arg_parser_decorator.cc"
  "${AU_SOURCE_DIR}/src/dec/base_audio_decoder.cc"
  "${AU_SOURCE_DIR}/src/dec/base_decoder.cc"
  "${AU_SOURCE_DIR}/src/dec/base_image_decoder.cc"
  "${AU_SOURCE_DIR}/src/dec/registry.cc"
  "${AU_SOURCE_DIR}/src/io/base_bit_stream.cc"
  "${AU_SOURCE_DIR}/src/io/base_byte_stream.cc"
  "${AU_SOURCE_DIR}/src/io/base_stream.cc"
  "${AU_SOURCE_DIR}/src/io/memory_byte_stream.cc"
  "${AU_SOURCE_DIR}/src/io/msb_bit_stream.cc"
  "${AU_SOURCE_DIR}/src/logger.cc"
  "${AU_SOURCE_DIR}/src/logger_dummy.cc"
  "${AU_SOURCE_DIR}/src/res/audio.cc"
  "${AU_SOURCE_DIR}/src/res/image.cc"
  "${AU_SOURCE_DIR}/src/res/palette.cc"
  "${AU_SOURCE_DIR}/src/res/pixel_format.cc"
  ${AU_ENTIS_SOURCES}
)
target_compile_features(yzk_codec_core_objects PUBLIC cxx_std_17)
yzk_enable_mei_xsimd(yzk_codec_core_objects)
target_include_directories(yzk_codec_core_objects BEFORE PRIVATE "${YZK_ERISAN_INCLUDE_DIR}")
target_include_directories(yzk_codec_core_objects PRIVATE "${AU_SOURCE_DIR}/src")
target_compile_options(yzk_codec_core_objects PRIVATE -include cstdint)
foreach(kernel IN ITEMS IDCT FILTER PREDICTION)
  if(YZK_CODEC_EXPERIMENTAL_MEI_${kernel})
    target_compile_definitions(yzk_codec_core_objects PRIVATE YZK_CODEC_EXPERIMENTAL_MEI_${kernel})
  endif()
endforeach()

set_target_properties(yzk_codec_core_objects PROPERTIES
  CXX_VISIBILITY_PRESET hidden
  VISIBILITY_INLINES_HIDDEN ON
  POSITION_INDEPENDENT_CODE ON
)
add_library(yzk_codec_core STATIC $<TARGET_OBJECTS:yzk_codec_core_objects>)
target_compile_features(yzk_codec_core PUBLIC cxx_std_17)
target_include_directories(yzk_codec_core PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/core")

if(YZK_CODEC_SANITIZERS)
  target_compile_options(yzk_codec_core_objects PRIVATE
    -g -O1 -fno-omit-frame-pointer
    -fsanitize=address,undefined -fno-sanitize-recover=all)
  target_link_options(yzk_codec_core INTERFACE -fsanitize=address,undefined)
endif()

if(YZK_CODEC_CORE_TESTS OR YZK_BUILD_GDEXTENSION)
  find_package(Threads REQUIRED)
endif()

if(YZK_CODEC_CORE_TESTS)
  enable_testing()
  add_executable(codec_shading_test core/tests/shading_test.cc)
  target_link_libraries(codec_shading_test PRIVATE yzk_codec_core)
  add_test(NAME codec_shading_parity COMMAND codec_shading_test)
  add_executable(codec_container_test core/tests/container_test.cc)
  target_link_libraries(codec_container_test PRIVATE yzk_codec_core)
  add_test(NAME codec_container_metadata COMMAND codec_container_test)
  add_executable(codec_decode_test core/tests/decode_test.cc)
  target_link_libraries(codec_decode_test PRIVATE yzk_codec_core)
  add_test(NAME codec_positive_decode COMMAND codec_decode_test)
  add_executable(codec_valid_corpus_test core/tests/valid_corpus_test.cc)
  target_link_libraries(codec_valid_corpus_test PRIVATE yzk_codec_core)
  add_test(NAME codec_valid_corpus_properties COMMAND codec_valid_corpus_test)
  add_executable(codec_mei_adaptive_tiles_test core/tests/mei_adaptive_tiles_test.cc)
  target_link_libraries(codec_mei_adaptive_tiles_test PRIVATE yzk_codec_core Threads::Threads)
  add_test(NAME codec_mei_adaptive_tile_policy COMMAND codec_mei_adaptive_tiles_test)
  add_executable(codec_media_worker_test ../../tests/codec_decode_worker_test.cc)
  add_executable(codec_media_prefetch_test ../../tests/codec_mei_prefetch_test.cc)
  foreach(test IN ITEMS codec_media_worker_test codec_media_prefetch_test)
    target_compile_features(${test} PRIVATE cxx_std_17)
    target_link_libraries(${test} PRIVATE Threads::Threads)
    add_test(NAME ${test} COMMAND ${test})
  endforeach()
  add_custom_target(codec_check_targets DEPENDS
    codec_shading_test codec_container_test codec_decode_test codec_valid_corpus_test
    codec_media_worker_test codec_media_prefetch_test codec_mei_adaptive_tiles_test)
  add_executable(codec_core_benchmark core/tests/core_benchmark.cc)
  target_link_libraries(codec_core_benchmark PRIVATE yzk_codec_core)
  foreach(kernel IN ITEMS idct filter prediction)
    add_executable(codec_mei_${kernel}_test "../../tests/codec_mei_${kernel}_test.cc")
    target_compile_features(codec_mei_${kernel}_test PRIVATE cxx_std_17)
    yzk_enable_mei_xsimd(codec_mei_${kernel}_test)
    add_test(NAME codec_mei_${kernel}_exact COMMAND codec_mei_${kernel}_test)
    add_dependencies(codec_check_targets codec_mei_${kernel}_test)
    if(YZK_CODEC_SANITIZERS)
      target_compile_options(codec_mei_${kernel}_test PRIVATE
        -g -O1 -fno-omit-frame-pointer -fno-pie
        -fsanitize=address,undefined -fno-sanitize-recover=all)
      target_link_options(codec_mei_${kernel}_test PRIVATE -no-pie -fsanitize=address,undefined)
    endif()
  endforeach()
  add_executable(codec_mei_tile_probe core/tests/mei_tile_probe.cc)
  target_link_libraries(codec_mei_tile_probe PRIVATE yzk_codec_core Threads::Threads)
  if(YZK_CODEC_SANITIZERS)
    foreach(test IN ITEMS codec_mei_tile_probe codec_shading_test codec_container_test
        codec_decode_test codec_valid_corpus_test codec_media_worker_test codec_media_prefetch_test
        codec_mei_adaptive_tiles_test)
      target_compile_options(${test} PRIVATE
        -g -O1 -fno-omit-frame-pointer -fno-pie
        -fsanitize=address,undefined -fno-sanitize-recover=all)
      target_link_options(${test} PRIVATE -no-pie -fsanitize=address,undefined)
    endforeach()
  endif()
endif()

if(NOT YZK_BUILD_GDEXTENSION)
  return()
endif()

if(NOT DEFINED GODOTCPP_SOURCE_DIR OR NOT EXISTS "${GODOTCPP_SOURCE_DIR}/CMakeLists.txt")
  message(FATAL_ERROR "GODOTCPP_SOURCE_DIR must point to the pinned godot-cpp source tree")
endif()

set(GODOTCPP_DEFAULT_API_VERSION "4.7" CACHE STRING "Godot GDExtension API version")
set(GODOTCPP_API_VERSION "4.7" CACHE STRING "Godot GDExtension API version")
set(GODOTCPP_TARGET "template_release" CACHE STRING "godot-cpp target profile")
# The codec only registers a RefCounted extension and uses Godot value types.
# Restrict wrapper generation to its direct API, not the entire engine surface.
# The codec uses RefCounted and the variant API, not the full engine class tree.
# Keep the Android build unmodified until each NDK ABI is verified.
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  set(GODOTCPP_BUILD_PROFILE "${CMAKE_CURRENT_LIST_DIR}/godot-bindings.json"
    CACHE FILEPATH "Godot-cpp binding profile for yzk_codec (empty builds all bindings)")
endif()
add_subdirectory("${GODOTCPP_SOURCE_DIR}" "${CMAKE_BINARY_DIR}/godot-cpp")

add_library(yzk_codec SHARED
  "${CMAKE_CURRENT_LIST_DIR}/../yzk_codec.cc"

)
target_link_libraries(yzk_codec PRIVATE godot-cpp yzk_codec_core_objects Threads::Threads)
target_compile_features(yzk_codec PRIVATE cxx_std_17)
target_compile_options(yzk_codec PRIVATE -include cstdint)
target_link_options(yzk_codec PRIVATE -Wl,--no-undefined)
if(YZK_CODEC_SANITIZERS)
  # Keep sanitizer-dependent inline Godot C++ bindings consistent across
  # translation units. The official Godot executable is not recompiled.
  target_compile_definitions(godot-cpp PUBLIC ASAN_ENABLED UBSAN_ENABLED)
  foreach(target IN ITEMS godot-cpp yzk_codec)
    target_compile_options(${target} PRIVATE
      -g -O1 -fno-omit-frame-pointer
      -fsanitize=address,undefined -fno-sanitize-recover=all)
  endforeach()
  target_link_options(yzk_codec PRIVATE -fsanitize=address,undefined)
endif()
set_target_properties(yzk_codec PROPERTIES
  CXX_VISIBILITY_PRESET hidden
  VISIBILITY_INLINES_HIDDEN ON
  POSITION_INDEPENDENT_CODE ON
  OUTPUT_NAME "yzk_codec"
)
