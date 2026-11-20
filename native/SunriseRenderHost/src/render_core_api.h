#pragma once

#include <cstdint>

#ifdef _WIN32
#define SPE_RENDER_API extern "C" __declspec(dllexport)
#else
#define SPE_RENDER_API extern "C" __attribute__((visibility("default")))
#endif

SPE_RENDER_API void* SPE_RenderCore_Create();
SPE_RENDER_API void SPE_RenderCore_Destroy(void* handle);
SPE_RENDER_API int SPE_RenderCore_SetGeneration(void* handle, std::uint64_t generation);
SPE_RENDER_API int SPE_RenderCore_Clear(void* handle);
SPE_RENDER_API int SPE_RenderCore_RenderJson(
    void* handle,
    const char* request_json_utf8,
    unsigned char* rgb_out,
    std::uint64_t rgb_capacity,
    char* result_json_utf8,
    std::uint32_t result_capacity);
SPE_RENDER_API const char* SPE_RenderCore_CapabilitiesJson();
