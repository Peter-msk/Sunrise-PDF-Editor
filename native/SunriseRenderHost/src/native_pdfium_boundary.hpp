#pragma once

#include <fpdfview.h>
#include <fpdf_progressive.h>

#include <algorithm>
#include <chrono>
#include <string>

#include "native_request_queue.hpp"

// Phase R5.5 boundary note:
// Keep PDFium session/page/render lifecycle helpers in this header so that
// main.cpp keeps the orchestration role while PdfiumHost remains the single
// owner of FPDF_DOCUMENT and FPDF_PAGE handles.  Do not move ownership of those
// handles into queue/transport/cache modules; those modules must remain PDFium-free.

struct NativeRenderTimingMetrics {
    long long doc_open_ms = 0;
    long long page_load_ms = 0;
    long long bitmap_alloc_ms = 0;
    long long render_ms = 0;
    long long convert_ms = 0;
    long long transport_write_ms = 0;
};

static inline std::string pdfium_last_error_string() {
    unsigned long err = FPDF_GetLastError();
    switch (err) {
    case FPDF_ERR_SUCCESS: return "success";
    case FPDF_ERR_UNKNOWN: return "unknown error";
    case FPDF_ERR_FILE: return "file access or format error";
    case FPDF_ERR_FORMAT: return "PDF format error";
    case FPDF_ERR_PASSWORD: return "password protected PDF";
    case FPDF_ERR_SECURITY: return "PDF security handler unsupported";
    case FPDF_ERR_PAGE: return "page not found or page content error";
    default: return "PDFium error " + std::to_string(err);
    }
}

struct PauseData {
    IFSDK_PAUSE pause;
    SharedState* state = nullptr;
    uint64_t generation = 0;
    int slice_ms = 8;
    std::chrono::steady_clock::time_point last_pause_check;
};

static inline FPDF_BOOL NeedToPauseNow(IFSDK_PAUSE* pThis) {
    if (!pThis) return false;
    auto* p = reinterpret_cast<PauseData*>(pThis);
    if (p->state && p->state->is_stale(p->generation)) return true;
    if (p->slice_ms <= 0) return false;
    auto now = std::chrono::steady_clock::now();
    auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(now - p->last_pause_check).count();
    if (elapsed >= p->slice_ms) {
        p->last_pause_check = now;
        return true;
    }
    return false;
}
