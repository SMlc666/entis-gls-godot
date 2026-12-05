cmake_minimum_required(VERSION 3.18)
project(yzk_codec LANGUAGES CXX)

option(YZK_BUILD_GDEXTENSION "Build the Godot C++ adapter" ON)
option(YZK_CODEC_CORE_TESTS "Build standalone codec tests and benchmark" OFF)
option(YZK_CODEC_LOT_REFERENCE "Build the evidence-only LOT codec witnesses" OFF)
option(YZK_CODEC_LOT_CORE_API "Build the explicit guarded standalone LOT codec API" OFF)
option(YZK_LOT_GODOT_WITNESS "Build a fixture-only Godot LOT test extension (never yzk_codec)" OFF)
set(YZK_LOT_WORKER_TRANSPORT_DIR "" CACHE PATH "Pinned D transport headers for the test-only LOT worker witness")
if((YZK_CODEC_LOT_REFERENCE OR YZK_CODEC_LOT_CORE_API) AND YZK_BUILD_GDEXTENSION)
  message(FATAL_ERROR "The gated LOT support builds only for standalone codec consumers.")
endif()
if(YZK_LOT_GODOT_WITNESS AND (YZK_BUILD_GDEXTENSION OR NOT YZK_CODEC_LOT_CORE_API OR
    NOT YZK_LOT_WORKER_TRANSPORT_DIR OR NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR
    NOT CMAKE_SYSTEM_PROCESSOR MATCHES "^(x86_64|AMD64)$"))
  message(FATAL_ERROR "The Godot LOT witness requires a separate Linux x86-64 guarded core and pinned D transport build.")
endif()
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
list(FILTER AU_ENTIS_SOURCES EXCLUDE REGEX "/common/gamma_decoder\\.cc$")
list(FILTER AU_ENTIS_SOURCES EXCLUDE REGEX "/image/lossless\\.cc$")
include("${CMAKE_CURRENT_LIST_DIR}/prepare_arc_gamma.cmake")
yzk_prepare_arc_gamma("${AU_SOURCE_DIR}/src" "${CMAKE_CURRENT_BINARY_DIR}/yzk-au-overlay"
  YZK_GAMMA_SOURCES)
include("${CMAKE_CURRENT_LIST_DIR}/prepare_arc_pcm8.cmake")
yzk_prepare_arc_pcm8("${AU_SOURCE_DIR}/src" "${CMAKE_CURRENT_BINARY_DIR}/yzk-au-overlay"
  YZK_PCM8_SOURCES)
include("${CMAKE_CURRENT_LIST_DIR}/prepare_arc_lossy_audio.cmake")
yzk_prepare_arc_lossy_audio("${AU_SOURCE_DIR}/src" "${CMAKE_CURRENT_BINARY_DIR}/yzk-au-overlay"
  YZK_LOSSY_AUDIO_SOURCE)

# Native Win32 reference PCM rounds the LOT operations separately.
# On AArch64, contracted multiply-adds otherwise change signed PCM by 1 LSB.
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
  set_property(SOURCE "${YZK_LOSSY_AUDIO_SOURCE}" APPEND PROPERTY
    COMPILE_OPTIONS "-ffp-contract=off")
endif()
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
  ${YZK_GAMMA_SOURCES}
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
target_include_directories(yzk_codec_core_objects BEFORE PRIVATE "${YZK_ERISAN_INCLUDE_DIR}")
target_include_directories(yzk_codec_core_objects PRIVATE "${CMAKE_CURRENT_LIST_DIR}" "${AU_SOURCE_DIR}/src")
target_compile_options(yzk_codec_core_objects PRIVATE -include cstdint)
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

if(YZK_CODEC_LOT_CORE_API)
  target_sources(yzk_codec_core_objects PRIVATE core/lot_movie.cc)
  target_compile_definitions(yzk_codec_core_objects PRIVATE YZK_CODEC_LOT_CORE_API)
  target_compile_definitions(yzk_codec_core INTERFACE YZK_CODEC_LOT_CORE_API)
endif()

if(YZK_CODEC_LOT_REFERENCE)
  target_compile_definitions(yzk_codec_core_objects PRIVATE YZK_CODEC_LOT_REFERENCE)
  foreach(witness IN ITEMS lot_i_witness lot_playback_witness)
    add_executable(codec_${witness} core/research/${witness}.cc)
    target_link_libraries(codec_${witness} PRIVATE yzk_codec_core)
    if(YZK_CODEC_SANITIZERS)
      target_compile_options(codec_${witness} PRIVATE
        -g -O1 -fno-omit-frame-pointer -fno-pie
        -fsanitize=address,undefined -fno-sanitize-recover=all)
      target_link_options(codec_${witness} PRIVATE -no-pie)
    endif()
  endforeach()
endif()

if(YZK_LOT_WORKER_TRANSPORT_DIR)
  if(NOT YZK_CODEC_LOT_CORE_API OR YZK_BUILD_GDEXTENSION)
    message(FATAL_ERROR "The LOT worker witness requires the guarded standalone core.")
  endif()
  # Pin the unchanged D worker/seek/lease transport from ed578e1. Changing
  # those inputs requires a deliberate requalification of this witness.
  set(pin_mei_prefetch.h e78af963fd5fbfa36ebaf2e057eee6bf0ab5e97aadbd6f3e10a165993ab3dff1)
  set(pin_decode_worker.h a8686c6f72b7fdc45d8c462e92f3b4cba179aec527c7291146d2f3e2c741694b)
  set(pin_media_budget.h 5b96c5fb558bb2c30550d250034f208f6913657f7383c6b87cb7968b8c4003b6)
  foreach(header IN ITEMS mei_prefetch.h decode_worker.h media_budget.h)
    if(NOT EXISTS "${YZK_LOT_WORKER_TRANSPORT_DIR}/${header}")
      message(FATAL_ERROR "Missing D worker header: ${header}")
    endif()
    file(SHA256 "${YZK_LOT_WORKER_TRANSPORT_DIR}/${header}" actual)
    if(NOT "${actual}" STREQUAL "${pin_${header}}")
      message(FATAL_ERROR "Unqualified D worker header: ${header}")
    endif()
  endforeach()
  find_package(Threads REQUIRED)
  find_package(OpenSSL REQUIRED COMPONENTS Crypto)
  add_executable(codec_lot_worker_witness core/research/lot_worker_witness.cc)
  target_include_directories(codec_lot_worker_witness PRIVATE "${YZK_LOT_WORKER_TRANSPORT_DIR}")
  target_link_libraries(codec_lot_worker_witness PRIVATE yzk_codec_core Threads::Threads OpenSSL::Crypto)
  if(YZK_CODEC_SANITIZERS)
    target_compile_options(codec_lot_worker_witness PRIVATE
      -g -O1 -fno-omit-frame-pointer -fno-pie
      -fsanitize=address,undefined -fno-sanitize-recover=all)
    target_link_options(codec_lot_worker_witness PRIVATE -no-pie)
  endif()
endif()

if(YZK_CODEC_CORE_TESTS)
  enable_testing()
  # This is a normal static-library client: no private include or compiler flags.
  add_executable(codec_public_consumer_test core/tests/public_consumer_test.cc)
  target_link_libraries(codec_public_consumer_test PRIVATE yzk_codec_core)
  add_test(NAME codec_public_consumer COMMAND codec_public_consumer_test)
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
  add_custom_target(codec_core_check_targets DEPENDS codec_public_consumer_test
    codec_shading_test codec_container_test codec_decode_test codec_valid_corpus_test)
  add_executable(codec_core_benchmark core/tests/core_benchmark.cc)
  target_link_libraries(codec_core_benchmark PRIVATE yzk_codec_core)
  if(YZK_CODEC_SANITIZERS)
    foreach(test IN ITEMS codec_public_consumer_test codec_shading_test codec_container_test codec_decode_test codec_valid_corpus_test)
      target_compile_options(${test} PRIVATE
        -g -O1 -fno-omit-frame-pointer -fno-pie
        -fsanitize=address,undefined -fno-sanitize-recover=all)
      target_link_options(${test} PRIVATE -no-pie)
    endforeach()
  endif()
endif()

if(YZK_LOT_GODOT_WITNESS)
  if(NOT DEFINED GODOTCPP_SOURCE_DIR OR NOT EXISTS "${GODOTCPP_SOURCE_DIR}/CMakeLists.txt")
    message(FATAL_ERROR "GODOTCPP_SOURCE_DIR must point to the pinned godot-cpp source tree")
  endif()
  set(GODOTCPP_DEFAULT_API_VERSION "4.7" CACHE STRING "Godot GDExtension API version")
  set(GODOTCPP_API_VERSION "4.7" CACHE STRING "Godot GDExtension API version")
  set(GODOTCPP_TARGET "template_release" CACHE STRING "godot-cpp target profile")
  set(GODOTCPP_BUILD_PROFILE "${CMAKE_CURRENT_SOURCE_DIR}/godot-bindings.json"
    CACHE FILEPATH "Restricted Godot binding profile for the LOT witness")
  add_subdirectory("${GODOTCPP_SOURCE_DIR}" "${CMAKE_BINARY_DIR}/godot-cpp")
  add_library(yzk_lot_fixture_witness SHARED core/research/lot_godot_witness.cc)
  target_compile_features(yzk_lot_fixture_witness PRIVATE cxx_std_17)
  target_include_directories(yzk_lot_fixture_witness PRIVATE "${YZK_LOT_WORKER_TRANSPORT_DIR}")
  target_link_libraries(yzk_lot_fixture_witness PRIVATE yzk_codec_core godot-cpp Threads::Threads OpenSSL::Crypto)
  target_link_options(yzk_lot_fixture_witness PRIVATE -Wl,--no-undefined)
  set_target_properties(yzk_lot_fixture_witness PROPERTIES
    CXX_VISIBILITY_PRESET hidden VISIBILITY_INLINES_HIDDEN ON)
  if(YZK_CODEC_SANITIZERS)
    target_compile_definitions(godot-cpp PUBLIC ASAN_ENABLED UBSAN_ENABLED)
    foreach(target IN ITEMS godot-cpp yzk_lot_fixture_witness)
      target_compile_options(${target} PRIVATE -g -O1 -fno-omit-frame-pointer
        -fsanitize=address,undefined -fno-sanitize-recover=all)
    endforeach()
    target_link_options(yzk_lot_fixture_witness PRIVATE -fsanitize=address,undefined)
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
target_link_libraries(yzk_codec PRIVATE godot-cpp yzk_codec_core_objects)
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
