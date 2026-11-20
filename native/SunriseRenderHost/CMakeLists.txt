cmake_minimum_required(VERSION 3.20)
project(SunriseNativeRender LANGUAGES CXX)

find_package(Threads REQUIRED)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# PDFium is intentionally not downloaded by this CMake project. The Python
# build driver stages the verified bundle under a short local workspace.
set(PDFIUM_ROOT "${CMAKE_CURRENT_LIST_DIR}/../../third_party/pdfium" CACHE PATH "PDFium root directory")

set(SUNRISE_NATIVE_COMMON_HEADERS
    src/native_json.hpp
    src/native_env.hpp
    src/native_request_queue.hpp
    src/native_transport.hpp
    src/native_tile_cache.hpp
    src/native_pdfium_boundary.hpp
)

set(SUNRISE_RENDER_HOST_SOURCES
    src/main.cpp
    ${SUNRISE_NATIVE_COMMON_HEADERS}
)
if(WIN32)
    list(APPEND SUNRISE_RENDER_HOST_SOURCES src/SunriseRenderHost.rc)
endif()

add_executable(SunriseRenderHost ${SUNRISE_RENDER_HOST_SOURCES})
target_compile_definitions(SunriseRenderHost PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
target_include_directories(SunriseRenderHost PRIVATE "${CMAKE_CURRENT_LIST_DIR}/src" "${PDFIUM_ROOT}/include")

set(SUNRISE_RENDER_CORE_SOURCES
    src/render_core_api.cpp
    src/render_core_api.h
    src/native_json.hpp
    src/native_env.hpp
    src/native_tile_cache.hpp
)
if(WIN32)
    list(APPEND SUNRISE_RENDER_CORE_SOURCES src/SunriseRenderCore.rc)
endif()

add_library(SunriseRenderCore SHARED ${SUNRISE_RENDER_CORE_SOURCES})
target_compile_definitions(SunriseRenderCore PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN SPE_RENDER_CORE_BUILD=1)
target_include_directories(SunriseRenderCore PRIVATE "${CMAKE_CURRENT_LIST_DIR}/src" "${PDFIUM_ROOT}/include")
set_target_properties(SunriseRenderCore PROPERTIES OUTPUT_NAME "SunriseRenderCore")

if(WIN32)
    target_link_directories(SunriseRenderHost PRIVATE "${PDFIUM_ROOT}/lib" "${PDFIUM_ROOT}/bin")
    target_link_directories(SunriseRenderCore PRIVATE "${PDFIUM_ROOT}/lib" "${PDFIUM_ROOT}/bin")
    target_link_libraries(SunriseRenderHost PRIVATE pdfium Threads::Threads)
    target_link_libraries(SunriseRenderCore PRIVATE pdfium Threads::Threads)
    foreach(target SunriseRenderHost SunriseRenderCore)
        add_custom_command(TARGET ${target} POST_BUILD
            COMMAND ${CMAKE_COMMAND} -E copy_if_different "${PDFIUM_ROOT}/bin/pdfium.dll" "$<TARGET_FILE_DIR:${target}>/pdfium.dll"
            COMMENT "Copy pdfium.dll next to ${target}")
    endforeach()
else()
    target_link_directories(SunriseRenderHost PRIVATE "${PDFIUM_ROOT}/lib")
    target_link_directories(SunriseRenderCore PRIVATE "${PDFIUM_ROOT}/lib")
    target_link_libraries(SunriseRenderHost PRIVATE pdfium Threads::Threads)
    target_link_libraries(SunriseRenderCore PRIVATE pdfium Threads::Threads)
endif()
