#include "render_core_api.h"

#include <fpdf_progressive.h>
#include <fpdfview.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstring>
#include <list>
#include <memory>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

#include "native_env.hpp"
#include "native_json.hpp"
#include "native_tile_cache.hpp"

namespace {

std::mutex g_pdfium_mutex;
int g_pdfium_users = 0;

void acquire_pdfium() {
    std::lock_guard<std::mutex> lock(g_pdfium_mutex);
    if (g_pdfium_users++ == 0) {
        FPDF_LIBRARY_CONFIG config{};
        config.version = 2;
        config.m_pUserFontPaths = nullptr;
        config.m_pIsolate = nullptr;
        config.m_v8EmbedderSlot = 0;
        FPDF_InitLibraryWithConfig(&config);
    }
}

void release_pdfium() {
    std::lock_guard<std::mutex> lock(g_pdfium_mutex);
    if (g_pdfium_users > 0 && --g_pdfium_users == 0) FPDF_DestroyLibrary();
}

std::string pdfium_error() {
    switch (FPDF_GetLastError()) {
    case FPDF_ERR_SUCCESS: return "success";
    case FPDF_ERR_UNKNOWN: return "unknown error";
    case FPDF_ERR_FILE: return "file access or format error";
    case FPDF_ERR_FORMAT: return "PDF format error";
    case FPDF_ERR_PASSWORD: return "password protected PDF";
    case FPDF_ERR_SECURITY: return "PDF security handler unsupported";
    case FPDF_ERR_PAGE: return "page not found or page content error";
    default: return "PDFium error " + std::to_string(FPDF_GetLastError());
    }
}

long long elapsed_ms(const std::chrono::steady_clock::time_point& start) {
    return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start).count();
}

bool write_result(char* target, std::uint32_t capacity, const std::string& text) {
    if (!target || capacity == 0 || text.size() + 1 > capacity) return false;
    std::memcpy(target, text.data(), text.size());
    target[text.size()] = '\0';
    return true;
}

struct CorePauseData {
    IFSDK_PAUSE pause{};
    std::atomic<std::uint64_t>* latest_generation = nullptr;
    std::uint64_t generation = 0;
    int slice_ms = 8;
    std::chrono::steady_clock::time_point last_check;
};

FPDF_BOOL core_need_pause(IFSDK_PAUSE* raw) {
    if (!raw) return false;
    auto* data = reinterpret_cast<CorePauseData*>(raw);
    if (data->latest_generation && data->generation != data->latest_generation->load(std::memory_order_acquire)) return true;
    if (data->slice_ms <= 0) return false;
    const auto now = std::chrono::steady_clock::now();
    if (elapsed_ms(data->last_check) >= data->slice_ms) {
        data->last_check = now;
        return true;
    }
    return false;
}

class RenderCoreSession {
public:
    RenderCoreSession() {
        acquire_pdfium();
        max_tile_pixels_ = std::max(256 * 256, env_int("SPE_NATIVE_MAX_TILE_PIXELS", 16000000));
        progressive_slice_ms_ = std::max(0, env_int("SPE_NATIVE_PROGRESSIVE_SLICE_MS", 8));
        use_lcd_text_ = env_flag("SPE_NATIVE_LCD_TEXT", true);
        use_limited_image_cache_ = env_flag("SPE_NATIVE_LIMITED_IMAGE_CACHE", true);
        interactive_fast_preview_ = env_flag("SPE_NATIVE_INTERACTIVE_FAST_PREVIEW", true);
        interactive_disable_lcd_ = env_flag("SPE_NATIVE_INTERACTIVE_DISABLE_LCD", true);
        interactive_no_smoothing_ = env_flag("SPE_NATIVE_INTERACTIVE_NO_SMOOTH", true);
        tile_cache_enabled_ = env_flag("SPE_NATIVE_TILE_MEMORY_CACHE", true);
        tile_cache_max_bytes_ = static_cast<std::size_t>(std::max(0, env_int("SPE_NATIVE_TILE_MEMORY_CACHE_MB", 192))) * 1024ull * 1024ull;
        tile_cache_max_items_ = static_cast<std::size_t>(std::max(0, env_int("SPE_NATIVE_TILE_MEMORY_CACHE_ITEMS", 128)));
    }

    ~RenderCoreSession() {
        clear();
        release_pdfium();
    }

    void set_generation(std::uint64_t generation) {
        latest_generation_.store(generation, std::memory_order_release);
    }

    void clear() {
        std::lock_guard<std::mutex> lock(render_mutex_);
        close_doc();
        tile_cache_.clear();
        tile_cache_lru_.clear();
        tile_cache_bytes_ = 0;
    }

    int render(const std::string& line, unsigned char* rgb_out, std::uint64_t rgb_capacity, std::string& result_json) {
        std::lock_guard<std::mutex> lock(render_mutex_);
        const auto total_start = std::chrono::steady_clock::now();
        const std::string request_id = get_string(line, "request_id");
        const std::string doc_token = get_string(line, "doc_token");
        const std::uint64_t generation = get_uint64(line, "native_generation", 0);
        if (generation && generation != latest_generation_.load(std::memory_order_acquire)) {
            result_json = "{\"cancelled\":true,\"reason\":\"stale_before_start\"}";
            return 2;
        }
        try {
            const std::string path = get_string(line, "snapshot_path");
            const std::string transport = get_string(line, "document_transport", "path");
            const std::string identity = get_string(line, "document_identity");
            const std::uint64_t document_generation = get_uint64(line, "document_generation", 0);
            const std::string mapping_name = get_string(line, "document_shm_name");
            const std::uint64_t mapping_size = get_uint64(line, "document_shm_size", 0);
            const bool mapped = transport == "shared_memory_readonly";
            if (mapped && (mapping_name.empty() || mapping_size == 0)) throw std::runtime_error("shared-memory PDF descriptor is incomplete");
            if (!mapped && path.empty()) throw std::runtime_error("snapshot PDF path is empty");
            const std::string document_key = mapped
                ? identity + "|" + std::to_string(document_generation) + "|" + mapping_name + "|" + std::to_string(mapping_size)
                : path;

            const int page_index = get_int(line, "page_index", 0);
            const double zoom = std::max(0.01, get_double(line, "zoom", 1.0));
            const int canvas_width = std::max(1, get_int(line, "canvas_width", 1));
            const int canvas_height = std::max(1, get_int(line, "canvas_height", 1));
            const auto rect = get_int_array4(line, "tile_rect");
            const int tx0 = std::max(0, rect[0]);
            const int ty0 = std::max(0, rect[1]);
            const int tx1 = std::max(tx0 + 1, rect[2]);
            const int ty1 = std::max(ty0 + 1, rect[3]);
            const int tile_w = tx1 - tx0;
            const int tile_h = ty1 - ty0;
            const std::uint64_t required = static_cast<std::uint64_t>(tile_w) * static_cast<std::uint64_t>(tile_h) * 3ull;
            if (static_cast<long long>(tile_w) * static_cast<long long>(tile_h) > max_tile_pixels_) throw std::runtime_error("native tile exceeds safety limit");
            if (!rgb_out || rgb_capacity < required) {
                result_json = "{\"error\":\"RGB output buffer is too small\",\"required_bytes\":" + std::to_string(required) + "}";
                return 4;
            }

            const std::string cache_key = make_cache_key(line, document_key, page_index, zoom, tx0, ty0, tx1, ty1);
            std::vector<unsigned char> rgb;
            int stride = tile_w * 3;
            bool cache_hit = get_cache(cache_key, rgb, stride);
            long long doc_open_ms = 0, page_load_ms = 0, bitmap_alloc_ms = 0, render_ms = 0, convert_ms = 0;
            int flags = 0;
            bool interactive_preview = false;

            if (!cache_hit) {
                const auto doc_start = std::chrono::steady_clock::now();
                ensure_doc(line, path, document_key);
                doc_open_ms = elapsed_ms(doc_start);
                if (page_index < 0 || page_index >= FPDF_GetPageCount(doc_)) throw std::runtime_error("page index out of range");
                check_stale(generation, "stale_after_doc_open");

                const auto page_start = std::chrono::steady_clock::now();
                ensure_page(page_index);
                page_load_ms = elapsed_ms(page_start);
                check_stale(generation, "stale_after_page_load");

                rgb.assign(static_cast<std::size_t>(required), 0xFF);
                const auto bitmap_start = std::chrono::steady_clock::now();
                FPDF_BITMAP bitmap = FPDFBitmap_CreateEx(tile_w, tile_h, FPDFBitmap_BGR, rgb.data(), stride);
                if (!bitmap) throw std::runtime_error("PDFium bitmap allocation failed");
                FPDFBitmap_FillRect(bitmap, 0, 0, tile_w, tile_h, 0xFFFFFFFFu);
                bitmap_alloc_ms = elapsed_ms(bitmap_start);

                const int full_w = std::max(1, static_cast<int>(FPDF_GetPageWidth(page_) * zoom + 0.5));
                const int full_h = std::max(1, static_cast<int>(FPDF_GetPageHeight(page_) * zoom + 0.5));
                std::string profile = lower_copy(get_string(line, "render_profile", "interactive"));
                interactive_preview = interactive_fast_preview_ && (get_bool(line, "interactive_preview", false) || profile == "interactive" || profile == "fast" || profile == "preview");
                flags = FPDF_ANNOT;
                if (use_lcd_text_ && !(interactive_preview && interactive_disable_lcd_)) flags |= FPDF_LCD_TEXT;
                if (use_limited_image_cache_) flags |= FPDF_RENDER_LIMITEDIMAGECACHE;
                if (interactive_preview && interactive_no_smoothing_) {
#ifdef FPDF_RENDER_NO_SMOOTHTEXT
                    flags |= FPDF_RENDER_NO_SMOOTHTEXT;
#endif
#ifdef FPDF_RENDER_NO_SMOOTHIMAGE
                    flags |= FPDF_RENDER_NO_SMOOTHIMAGE;
#endif
#ifdef FPDF_RENDER_NO_SMOOTHPATH
                    flags |= FPDF_RENDER_NO_SMOOTHPATH;
#endif
                }

                CorePauseData pause{};
                pause.pause.version = 1;
                pause.pause.NeedToPauseNow = core_need_pause;
                pause.latest_generation = &latest_generation_;
                pause.generation = generation;
                pause.slice_ms = progressive_slice_ms_;
                pause.last_check = std::chrono::steady_clock::now();
                const auto render_start = std::chrono::steady_clock::now();
                int status = FPDF_RenderPageBitmap_Start(bitmap, page_, -tx0, -ty0, full_w, full_h, 0, flags, &pause.pause);
                while (status == FPDF_RENDER_TOBECONTINUED) {
                    if (generation && generation != latest_generation_.load(std::memory_order_acquire)) {
                        FPDF_RenderPage_Close(page_);
                        FPDFBitmap_Destroy(bitmap);
                        result_json = "{\"cancelled\":true,\"reason\":\"stale_during_progressive_render\"}";
                        return 2;
                    }
                    status = FPDF_RenderPage_Continue(page_, &pause.pause);
                }
                FPDF_RenderPage_Close(page_);
                render_ms = elapsed_ms(render_start);
                if (status == FPDF_RENDER_FAILED) {
                    FPDFBitmap_Destroy(bitmap);
                    throw std::runtime_error("PDFium progressive render failed");
                }
                FPDFBitmap_Destroy(bitmap);
                check_stale(generation, "stale_after_render");

                const auto convert_start = std::chrono::steady_clock::now();
                for (std::size_t i = 0; i + 2 < rgb.size(); i += 3) std::swap(rgb[i], rgb[i + 2]);
                convert_ms = elapsed_ms(convert_start);
                put_cache(cache_key, rgb, tile_w, tile_h, stride);
            }

            std::memcpy(rgb_out, rgb.data(), rgb.size());
            std::ostringstream out;
            out << "{\"ok\":true"
                << ",\"request_id\":\"" << json_escape(request_id) << "\""
                << ",\"doc_token\":\"" << json_escape(doc_token) << "\""
                << ",\"backend\":\"pdfium_inprocess\""
                << ",\"width\":" << tile_w
                << ",\"height\":" << tile_h
                << ",\"stride\":" << stride
                << ",\"sample_nbytes\":" << rgb.size()
                << ",\"canvas_width\":" << canvas_width
                << ",\"canvas_height\":" << canvas_height
                << ",\"tile_rect\":[" << tx0 << "," << ty0 << "," << tx1 << "," << ty1 << "]"
                << ",\"metrics\":{"
                << "\"native_doc_open_ms\":" << doc_open_ms
                << ",\"native_page_load_ms\":" << page_load_ms
                << ",\"native_bitmap_alloc_ms\":" << bitmap_alloc_ms
                << ",\"native_tile_render_ms\":" << render_ms
                << ",\"native_rgb_convert_ms\":" << convert_ms
                << ",\"native_total_ms\":" << elapsed_ms(total_start)
                << ",\"native_tile_cache_hit\":" << (cache_hit ? "true" : "false")
                << ",\"native_interactive_preview\":" << (interactive_preview ? "true" : "false")
                << ",\"native_render_flags\":" << flags
                << "}}";
            result_json = out.str();
            return 0;
        } catch (const Cancelled& c) {
            result_json = "{\"cancelled\":true,\"reason\":\"" + json_escape(c.what()) + "\"}";
            return 2;
        } catch (const std::exception& exc) {
            result_json = "{\"error\":\"" + json_escape(exc.what()) + "\",\"request_id\":\"" + json_escape(request_id) + "\",\"doc_token\":\"" + json_escape(doc_token) + "\"}";
            return 1;
        }
    }

private:
    struct Cancelled : public std::runtime_error { using std::runtime_error::runtime_error; };

    std::mutex render_mutex_;
    std::atomic<std::uint64_t> latest_generation_{0};
    FPDF_DOCUMENT doc_ = nullptr;
    FPDF_PAGE page_ = nullptr;
    std::string doc_key_;
    int page_index_ = -1;
#ifdef _WIN32
    HANDLE mapping_handle_ = nullptr;
#else
    int mapping_fd_ = -1;
#endif
    void* mapping_view_ = nullptr;
    std::size_t mapping_size_ = 0;
    int max_tile_pixels_ = 16000000;
    int progressive_slice_ms_ = 8;
    bool use_lcd_text_ = true;
    bool use_limited_image_cache_ = true;
    bool interactive_fast_preview_ = true;
    bool interactive_disable_lcd_ = true;
    bool interactive_no_smoothing_ = true;
    bool tile_cache_enabled_ = true;
    std::size_t tile_cache_max_bytes_ = 192ull * 1024ull * 1024ull;
    std::size_t tile_cache_max_items_ = 128;
    std::size_t tile_cache_bytes_ = 0;
    std::list<std::string> tile_cache_lru_;
    std::unordered_map<std::string, TileCacheEntry> tile_cache_;

    void check_stale(std::uint64_t generation, const char* reason) const {
        if (generation && generation != latest_generation_.load(std::memory_order_acquire)) throw Cancelled(reason);
    }

    std::string make_cache_key(const std::string& line, const std::string& document_key, int page_index, double zoom, int x0, int y0, int x1, int y1) const {
        std::ostringstream key;
        key << get_string(line, "snapshot_key") << '|' << get_string(line, "base_key") << '|'
            << get_string(line, "layer_hash") << '|' << document_key << "|p" << page_index
            << "|z" << double_key(zoom) << "|r" << x0 << ',' << y0 << ',' << x1 << ',' << y1;
        return key.str();
    }

    bool get_cache(const std::string& key, std::vector<unsigned char>& rgb, int& stride) {
        if (!tile_cache_enabled_ || tile_cache_max_bytes_ == 0 || tile_cache_max_items_ == 0) return false;
        auto it = tile_cache_.find(key);
        if (it == tile_cache_.end()) return false;
        tile_cache_lru_.erase(it->second.lru_it);
        tile_cache_lru_.push_front(key);
        it->second.lru_it = tile_cache_lru_.begin();
        rgb = it->second.rgb;
        stride = it->second.stride;
        return true;
    }

    void put_cache(const std::string& key, const std::vector<unsigned char>& rgb, int width, int height, int stride) {
        if (!tile_cache_enabled_ || rgb.empty() || rgb.size() > tile_cache_max_bytes_) return;
        auto old = tile_cache_.find(key);
        if (old != tile_cache_.end()) {
            tile_cache_bytes_ -= old->second.nbytes;
            tile_cache_lru_.erase(old->second.lru_it);
            tile_cache_.erase(old);
        }
        tile_cache_lru_.push_front(key);
        TileCacheEntry entry;
        entry.rgb = rgb;
        entry.width = width;
        entry.height = height;
        entry.stride = stride;
        entry.nbytes = rgb.size();
        entry.lru_it = tile_cache_lru_.begin();
        tile_cache_[key] = std::move(entry);
        tile_cache_bytes_ += rgb.size();
        while (!tile_cache_lru_.empty() && (tile_cache_bytes_ > tile_cache_max_bytes_ || tile_cache_.size() > tile_cache_max_items_)) {
            const std::string victim = tile_cache_lru_.back();
            tile_cache_lru_.pop_back();
            auto it = tile_cache_.find(victim);
            if (it != tile_cache_.end()) {
                tile_cache_bytes_ -= it->second.nbytes;
                tile_cache_.erase(it);
            }
        }
    }

    void ensure_doc(const std::string& line, const std::string& path, const std::string& key) {
        if (doc_ && doc_key_ == key) return;
        close_doc();
        const std::string transport = get_string(line, "document_transport", "path");
        if (transport == "shared_memory_readonly") {
            const std::string name = get_string(line, "document_shm_name");
            const std::uint64_t size = get_uint64(line, "document_shm_size", 0);
            if (name.empty() || size == 0 || size > static_cast<std::uint64_t>(SIZE_MAX)) throw std::runtime_error("invalid shared-memory PDF descriptor");
            mapping_size_ = static_cast<std::size_t>(size);
#ifdef _WIN32
            std::wstring wide(name.begin(), name.end());
            mapping_handle_ = OpenFileMappingW(FILE_MAP_READ, FALSE, wide.c_str());
            if (!mapping_handle_) throw std::runtime_error("OpenFileMappingW(document) failed: " + std::to_string(GetLastError()));
            mapping_view_ = MapViewOfFile(mapping_handle_, FILE_MAP_READ, 0, 0, mapping_size_);
            if (!mapping_view_) throw std::runtime_error("MapViewOfFile(document) failed: " + std::to_string(GetLastError()));
#else
            std::string posix_name = name;
            if (posix_name.front() != '/') posix_name.insert(posix_name.begin(), '/');
            mapping_fd_ = shm_open(posix_name.c_str(), O_RDONLY, 0);
            if (mapping_fd_ < 0) throw std::runtime_error("shm_open(document) failed");
            mapping_view_ = mmap(nullptr, mapping_size_, PROT_READ, MAP_SHARED, mapping_fd_, 0);
            if (mapping_view_ == MAP_FAILED) { mapping_view_ = nullptr; throw std::runtime_error("mmap(document) failed"); }
#endif
            doc_ = FPDF_LoadMemDocument64(mapping_view_, mapping_size_, nullptr);
        } else {
            doc_ = FPDF_LoadDocument(path.c_str(), nullptr);
        }
        doc_key_ = key;
        if (!doc_) {
            const std::string error = "PDFium document open failed: " + pdfium_error();
            close_doc();
            throw std::runtime_error(error);
        }
    }

    void ensure_page(int page_index) {
        if (page_ && page_index_ == page_index) return;
        close_page();
        page_ = FPDF_LoadPage(doc_, page_index);
        if (!page_) throw std::runtime_error("FPDF_LoadPage failed: " + pdfium_error());
        page_index_ = page_index;
    }

    void close_page() {
        if (page_) FPDF_ClosePage(page_);
        page_ = nullptr;
        page_index_ = -1;
    }

    void close_doc() {
        close_page();
        if (doc_) FPDF_CloseDocument(doc_);
        doc_ = nullptr;
        if (mapping_view_) {
#ifdef _WIN32
            UnmapViewOfFile(mapping_view_);
#else
            munmap(mapping_view_, mapping_size_);
#endif
        }
        mapping_view_ = nullptr;
#ifdef _WIN32
        if (mapping_handle_) CloseHandle(mapping_handle_);
        mapping_handle_ = nullptr;
#else
        if (mapping_fd_ >= 0) close(mapping_fd_);
        mapping_fd_ = -1;
#endif
        mapping_size_ = 0;
        doc_key_.clear();
    }
};

const char* kCapabilities = "{\"backend\":\"pdfium_inprocess\",\"protocol\":1,\"document_input\":[\"path\",\"shared_memory_readonly\"],\"transport\":[\"inline_rgb\"],\"features\":[\"viewport_tile\",\"progressive_cancel\",\"document_cache\",\"page_cache\",\"tile_memory_cache\",\"limited_image_cache\",\"lcd_text\",\"single_process_secure_read\"]}";

} // namespace

void* SPE_RenderCore_Create() {
    try { return new RenderCoreSession(); } catch (...) { return nullptr; }
}

void SPE_RenderCore_Destroy(void* handle) {
    delete static_cast<RenderCoreSession*>(handle);
}

int SPE_RenderCore_SetGeneration(void* handle, std::uint64_t generation) {
    if (!handle) return 1;
    static_cast<RenderCoreSession*>(handle)->set_generation(generation);
    return 0;
}

int SPE_RenderCore_Clear(void* handle) {
    if (!handle) return 1;
    try { static_cast<RenderCoreSession*>(handle)->clear(); return 0; } catch (...) { return 1; }
}

int SPE_RenderCore_RenderJson(void* handle, const char* request_json_utf8, unsigned char* rgb_out,
                             std::uint64_t rgb_capacity, char* result_json_utf8, std::uint32_t result_capacity) {
    if (!handle || !request_json_utf8) {
        write_result(result_json_utf8, result_capacity, "{\"error\":\"invalid render core arguments\"}");
        return 1;
    }
    std::string result;
    const int rc = static_cast<RenderCoreSession*>(handle)->render(request_json_utf8, rgb_out, rgb_capacity, result);
    if (!write_result(result_json_utf8, result_capacity, result)) return 3;
    return rc;
}

const char* SPE_RenderCore_CapabilitiesJson() { return kCapabilities; }
