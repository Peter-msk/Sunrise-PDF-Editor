#include <fpdfview.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cctype>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <functional>
#include <cstdint>
#include <iostream>
#include <mutex>
#include <regex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>
#include <list>
#include <unordered_map>
#include <iomanip>
#include <memory>
#include <cstring>
#include <deque>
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

#include "native_json.hpp"
#include "native_env.hpp"
#include "native_request_queue.hpp"
#include "native_transport.hpp"
#include "native_tile_cache.hpp"
#include "native_pdfium_boundary.hpp"

namespace fs = std::filesystem;

static void emit_capabilities() {
    emit_json_line("{\"type\":\"capabilities\",\"backend\":\"pdfium_native\",\"protocol\":6,\"transport\":[\"file_rgb\",\"mmap_file_rgb\",\"shared_memory\"],\"document_input\":[\"path\",\"shared_memory_readonly\"],\"features\":[\"viewport_tile\",\"progressive_cancel\",\"latest_wins_internal_queue\",\"priority_render_queue\",\"queue_depth_limit\",\"obsolete_request_drop\",\"transport_abstraction\",\"mmap_file_transport\",\"native_shared_memory_transport\",\"release_transport_handshake\",\"document_path_fast_path\",\"document_shared_memory_input\",\"document_cache\",\"page_cache\",\"limited_image_cache\",\"lcd_text\",\"timing_metrics\",\"pdfium_boundary_audit\"]}");
}

class PdfiumHost {
public:
    PdfiumHost() {
        FPDF_LIBRARY_CONFIG config;
        config.version = 2;
        config.m_pUserFontPaths = nullptr;
        config.m_pIsolate = nullptr;
        config.m_v8EmbedderSlot = 0;
        FPDF_InitLibraryWithConfig(&config);
        max_tile_pixels_ = std::max(256 * 256, env_int("SPE_NATIVE_MAX_TILE_PIXELS", 16000000));
        progressive_slice_ms_ = std::max(0, env_int("SPE_NATIVE_PROGRESSIVE_SLICE_MS", 8));
        use_lcd_text_ = env_flag("SPE_NATIVE_LCD_TEXT", true);
        use_limited_image_cache_ = env_flag("SPE_NATIVE_LIMITED_IMAGE_CACHE", true);
        interactive_fast_preview_ = env_flag("SPE_NATIVE_INTERACTIVE_FAST_PREVIEW", true);
        interactive_disable_lcd_ = env_flag("SPE_NATIVE_INTERACTIVE_DISABLE_LCD", true);
        interactive_no_smoothing_ = env_flag("SPE_NATIVE_INTERACTIVE_NO_SMOOTH", true);
        tile_cache_enabled_ = env_flag("SPE_NATIVE_TILE_MEMORY_CACHE", true);
        tile_cache_max_bytes_ = static_cast<size_t>(std::max(0, env_int("SPE_NATIVE_TILE_MEMORY_CACHE_MB", 192))) * 1024ull * 1024ull;
        tile_cache_max_items_ = static_cast<size_t>(std::max(0, env_int("SPE_NATIVE_TILE_MEMORY_CACHE_ITEMS", 128)));
        emit_trace("native_render_host_config", "{\"max_tile_pixels\":" + std::to_string(max_tile_pixels_) +
                   ",\"progressive_slice_ms\":" + std::to_string(progressive_slice_ms_) +
                   ",\"lcd_text\":" + std::string(use_lcd_text_ ? "true" : "false") +
                   ",\"limited_image_cache\":" + std::string(use_limited_image_cache_ ? "true" : "false") +
                   ",\"interactive_fast_preview\":" + std::string(interactive_fast_preview_ ? "true" : "false") +
                   ",\"interactive_disable_lcd\":" + std::string(interactive_disable_lcd_ ? "true" : "false") +
                   ",\"interactive_no_smoothing\":" + std::string(interactive_no_smoothing_ ? "true" : "false") +
                   ",\"tile_memory_cache\":" + std::string(tile_cache_enabled_ ? "true" : "false") +
                   ",\"tile_memory_cache_bytes\":" + std::to_string(static_cast<unsigned long long>(tile_cache_max_bytes_)) +
                   ",\"tile_memory_cache_items\":" + std::to_string(static_cast<unsigned long long>(tile_cache_max_items_)) + "}");
    }

    ~PdfiumHost() {
        close_doc();
        FPDF_DestroyLibrary();
    }

    void clear() {
        close_doc();
        clear_tile_cache();
        emit_trace("native_render_host_cleared");
    }

    void render(const std::string& line, uint64_t generation, SharedState& state) {
        const auto total_start = std::chrono::steady_clock::now();
        const std::string request_id = get_string(line, "request_id");
        const std::string doc_token = get_string(line, "doc_token");
        long long doc_open_ms = 0;
        long long page_load_ms = 0;
        long long bitmap_alloc_ms = 0;
        long long render_ms = 0;
        long long convert_ms = 0;
        long long write_ms = 0;
        try {
            if (state.is_stale(generation)) {
                emit_cancelled(request_id, doc_token, "stale_before_start", generation);
                return;
            }
            const std::string path = get_string(line, "snapshot_path");
            const std::string document_transport = get_string(line, "document_transport", "path");
            const std::string document_shm_name = get_string(line, "document_shm_name");
            const uint64_t document_shm_size = get_uint64(line, "document_shm_size", 0);
            const std::string document_identity = get_string(line, "document_identity");
            const uint64_t document_generation = get_uint64(line, "document_generation", 0);
            const bool mapped_document = document_transport == "shared_memory_readonly";
            if (mapped_document) {
                if (document_shm_name.empty() || document_shm_size == 0) {
                    throw std::runtime_error("shared-memory PDF descriptor is incomplete");
                }
            } else if (path.empty() || !fs::exists(fs::u8path(path))) {
                throw std::runtime_error("snapshot PDF not found");
            }
            const std::string document_key = mapped_document
                ? (document_identity + "|" + std::to_string(document_generation) + "|" + document_shm_name + "|" + std::to_string(document_shm_size))
                : path;

            const int page_index = get_int(line, "page_index", 0);
            const double zoom = std::max(0.01, get_double(line, "zoom", 1.0));
            const int canvas_width = std::max(1, get_int(line, "canvas_width", 1));
            const int canvas_height = std::max(1, get_int(line, "canvas_height", 1));
            const auto tr = get_int_array4(line, "tile_rect");
            const int tx0 = std::max(0, tr[0]);
            const int ty0 = std::max(0, tr[1]);
            const int tx1 = std::max(tx0 + 1, tr[2]);
            const int ty1 = std::max(ty0 + 1, tr[3]);
            const int tile_w = std::max(1, tx1 - tx0);
            const int tile_h = std::max(1, ty1 - ty0);
            const long long tile_pixels = static_cast<long long>(tile_w) * static_cast<long long>(tile_h);
            if (tile_pixels > max_tile_pixels_) {
                throw std::runtime_error("native tile is too large: " + std::to_string(tile_pixels));
            }

            const std::string cache_key = make_tile_cache_key(line, document_key, page_index, zoom, tx0, ty0, tx1, ty1);
            // The renderer owns this cache and handles one render at a time.
            // Use the cached buffer directly during the synchronous transport write:
            // copying a 16MP RGB tile here would move up to 48MB per hit.
            int cached_stride = tile_w * 3;
            const auto* cached_rgb = get_tile_cache(cache_key, cached_stride);
            if (cached_rgb != nullptr) {
                const NativeTileTransportResult transport = transport_.write(request_id, *cached_rgb, true, get_string(line, "preferred_transport", ""));
                write_ms = transport.elapsed_ms;
                const long long total_ms = ms_since(total_start);
                if (state.is_stale(generation)) {
                    release_transport_result(transport, "stale_after_cache_write");
                    emit_cancelled(request_id, doc_token, "stale_after_cache_write", generation);
                    return;
                }
                std::ostringstream ready;
                ready << "{\"type\":\"ready\""
                      << ",\"request_id\":\"" << json_escape(request_id) << "\""
                      << ",\"doc_token\":\"" << json_escape(doc_token) << "\""
                      << ",\"snapshot_path\":\"" << json_escape(path) << "\""
                      << ",\"snapshot_key\":\"" << json_escape(get_string(line, "snapshot_key")) << "\""
                      << ",\"document_transport\":\"" << json_escape(document_transport) << "\""
                      << ",\"document_identity\":\"" << json_escape(document_identity) << "\""
                      << ",\"document_generation\":" << document_generation
                      << ",\"base_key\":\"" << json_escape(get_string(line, "base_key")) << "\""
                      << ",\"tile_key\":\"" << json_escape(get_string(line, "tile_key")) << "\""
                      << ",\"backend\":\"pdfium_native\""
                      << ",\"transport\":\"" << json_escape(transport.transport) << "\""
                      << ",\"transport_id\":\"" << json_escape(transport.transport_id) << "\""
                      << ",\"render_profile\":\"" << json_escape(get_string(line, "render_profile", "interactive")) << "\""
                      << ",\"file_path\":\"" << json_escape(transport.file_path.u8string()) << "\""
                      << ",\"shm_name\":\"" << json_escape(transport.shm_name) << "\""
                      << ",\"shm_size\":" << static_cast<unsigned long long>(transport.nbytes)
                      << ",\"page_index\":" << page_index
                      << ",\"zoom\":" << zoom
                      << ",\"canvas_width\":" << canvas_width
                      << ",\"canvas_height\":" << canvas_height
                      << ",\"tile_rect\":[" << tx0 << "," << ty0 << "," << tx1 << "," << ty1 << "]"
                      << ",\"width\":" << tile_w
                      << ",\"height\":" << tile_h
                      << ",\"stride\":" << cached_stride
                      << ",\"elapsed_ms\":" << total_ms
                      << ",\"sample_nbytes\":" << cached_rgb->size()
                      << ",\"generation\":" << generation
                      << ",\"metrics\":{"
                      << "\"native_doc_open_ms\":0"
                      << ",\"native_page_load_ms\":0"
                      << ",\"native_bitmap_alloc_ms\":0"
                      << ",\"native_tile_render_ms\":0"
                      << ",\"native_rgb_convert_ms\":0"
                      << ",\"native_file_write_ms\":" << write_ms
                      << ",\"native_transport_write_ms\":" << write_ms
                      << ",\"native_transport\":\"" << json_escape(transport.transport) << "\""
                      << ",\"native_total_ms\":" << total_ms
                      << ",\"native_tile_cache_hit\":true"
                      << ",\"native_interactive_preview\":false"
                      << "}}";
                emit_json_line(ready.str());
                emit_trace("native_render_host_tile_cache_hit", "{\"request_id\":\"" + json_escape(request_id) + "\",\"bytes\":" + std::to_string(static_cast<unsigned long long>(cached_rgb->size())) + ",\"native_total_ms\":" + std::to_string(total_ms) + "}");
                return;
            }

            const auto doc_start = std::chrono::steady_clock::now();
            ensure_doc(line, path, document_key);
            doc_open_ms = ms_since(doc_start);
            if (!doc_) throw std::runtime_error("PDFium document open failed");
            if (page_index < 0 || page_index >= FPDF_GetPageCount(doc_)) throw std::runtime_error("page index out of range");
            if (state.is_stale(generation)) {
                emit_cancelled(request_id, doc_token, "stale_after_doc_open", generation);
                return;
            }

            const auto page_start = std::chrono::steady_clock::now();
            ensure_page(page_index);
            page_load_ms = ms_since(page_start);
            if (!page_) throw std::runtime_error("PDFium page open failed");
            if (state.is_stale(generation)) {
                emit_cancelled(request_id, doc_token, "stale_after_page_load", generation);
                return;
            }

            std::vector<unsigned char> rgb(static_cast<size_t>(tile_w) * static_cast<size_t>(tile_h) * 3u);
            const auto bitmap_start = std::chrono::steady_clock::now();
            FPDF_BITMAP bitmap = FPDFBitmap_CreateEx(tile_w, tile_h, FPDFBitmap_BGR, rgb.data(), tile_w * 3);
            if (!bitmap) throw std::runtime_error("PDFium bitmap allocation failed");
            FPDFBitmap_FillRect(bitmap, 0, 0, tile_w, tile_h, 0xFFFFFFFFu);
            bitmap_alloc_ms = ms_since(bitmap_start);

            const double page_w_pt = FPDF_GetPageWidth(page_);
            const double page_h_pt = FPDF_GetPageHeight(page_);
            const int full_w = std::max(1, static_cast<int>(page_w_pt * zoom + 0.5));
            const int full_h = std::max(1, static_cast<int>(page_h_pt * zoom + 0.5));
            std::string render_profile = get_string(line, "render_profile", "interactive");
            std::transform(render_profile.begin(), render_profile.end(), render_profile.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
            const bool interactive_preview = interactive_fast_preview_ && (get_bool(line, "interactive_preview", false) || render_profile == "interactive" || render_profile == "fast" || render_profile == "preview");
            int flags = FPDF_ANNOT;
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

            emit_trace("native_render_host_tile_render_begin", "{\"request_id\":\"" + json_escape(request_id) +
                       "\",\"generation\":" + std::to_string(generation) +
                       ",\"zoom\":" + std::to_string(zoom) +
                       ",\"tile_rect\":[" + std::to_string(tx0) + "," + std::to_string(ty0) + "," + std::to_string(tx1) + "," + std::to_string(ty1) + "]" +
                       ",\"render_profile\":\"" + json_escape(render_profile) + "\"" +
                       ",\"interactive_preview\":" + std::string(interactive_preview ? "true" : "false") +
                       ",\"flags\":" + std::to_string(flags) + "}");

            const auto render_start = std::chrono::steady_clock::now();
            PauseData pause{};
            pause.pause.version = 1;
            pause.pause.NeedToPauseNow = NeedToPauseNow;
            pause.state = &state;
            pause.generation = generation;
            pause.slice_ms = progressive_slice_ms_;
            pause.last_pause_check = std::chrono::steady_clock::now();

            int status = FPDF_RenderPageBitmap_Start(bitmap, page_, -tx0, -ty0, full_w, full_h, 0, flags, &pause.pause);
            while (status == FPDF_RENDER_TOBECONTINUED) {
                if (state.is_stale(generation)) {
                    FPDF_RenderPage_Close(page_);
                    FPDFBitmap_Destroy(bitmap);
                    emit_cancelled(request_id, doc_token, "stale_during_progressive_render", generation);
                    emit_trace("native_render_host_progressive_cancelled", "{\"request_id\":\"" + json_escape(request_id) + "\",\"generation\":" + std::to_string(generation) + "}");
                    return;
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(1));
                status = FPDF_RenderPage_Continue(page_, &pause.pause);
            }
            FPDF_RenderPage_Close(page_);
            render_ms = ms_since(render_start);
            if (status == FPDF_RENDER_FAILED) {
                FPDFBitmap_Destroy(bitmap);
                throw std::runtime_error("PDFium progressive render failed");
            }
            if (state.is_stale(generation)) {
                FPDFBitmap_Destroy(bitmap);
                emit_cancelled(request_id, doc_token, "stale_after_render", generation);
                return;
            }

            FPDFBitmap_Destroy(bitmap);
            const auto convert_start = std::chrono::steady_clock::now();
            for (size_t i = 0; i + 2 < rgb.size(); i += 3) std::swap(rgb[i], rgb[i + 2]);
            convert_ms = ms_since(convert_start);
            // Write first: the transport consumes the live raster synchronously.
            // Once it succeeds and this request is still current, transfer
            // ownership into the LRU instead of copying tens of MB into it.
            const size_t rendered_sample_nbytes = rgb.size();
            const NativeTileTransportResult transport = transport_.write(request_id, rgb, false, get_string(line, "preferred_transport", ""));
            write_ms = transport.elapsed_ms;
            const long long total_ms = ms_since(total_start);

            if (state.is_stale(generation)) {
                release_transport_result(transport, "stale_after_write");
                emit_cancelled(request_id, doc_token, "stale_after_write", generation);
                return;
            }
            put_tile_cache(cache_key, std::move(rgb), tile_w, tile_h, tile_w * 3, request_id);

            std::ostringstream ready;
            ready << "{\"type\":\"ready\""
                  << ",\"request_id\":\"" << json_escape(request_id) << "\""
                  << ",\"doc_token\":\"" << json_escape(doc_token) << "\""
                  << ",\"snapshot_path\":\"" << json_escape(path) << "\""
                  << ",\"snapshot_key\":\"" << json_escape(get_string(line, "snapshot_key")) << "\""
                  << ",\"document_transport\":\"" << json_escape(document_transport) << "\""
                  << ",\"document_identity\":\"" << json_escape(document_identity) << "\""
                  << ",\"document_generation\":" << document_generation
                  << ",\"base_key\":\"" << json_escape(get_string(line, "base_key")) << "\""
                  << ",\"tile_key\":\"" << json_escape(get_string(line, "tile_key")) << "\""
                  << ",\"backend\":\"pdfium_native\""
                  << ",\"transport\":\"" << json_escape(transport.transport) << "\""
                  << ",\"transport_id\":\"" << json_escape(transport.transport_id) << "\""
                  << ",\"render_profile\":\"" << json_escape(render_profile) << "\""
                  << ",\"file_path\":\"" << json_escape(transport.file_path.u8string()) << "\""
                  << ",\"shm_name\":\"" << json_escape(transport.shm_name) << "\""
                  << ",\"shm_size\":" << static_cast<unsigned long long>(transport.nbytes)
                  << ",\"page_index\":" << page_index
                  << ",\"zoom\":" << zoom
                  << ",\"canvas_width\":" << canvas_width
                  << ",\"canvas_height\":" << canvas_height
                  << ",\"tile_rect\":[" << tx0 << "," << ty0 << "," << tx1 << "," << ty1 << "]"
                  << ",\"width\":" << tile_w
                  << ",\"height\":" << tile_h
                  << ",\"stride\":" << (tile_w * 3)
                  << ",\"elapsed_ms\":" << total_ms
                  << ",\"sample_nbytes\":" << rendered_sample_nbytes
                  << ",\"generation\":" << generation
                  << ",\"metrics\":{"
                  << "\"native_doc_open_ms\":" << doc_open_ms
                  << ",\"native_page_load_ms\":" << page_load_ms
                  << ",\"native_bitmap_alloc_ms\":" << bitmap_alloc_ms
                  << ",\"native_tile_render_ms\":" << render_ms
                  << ",\"native_rgb_convert_ms\":" << convert_ms
                  << ",\"native_file_write_ms\":" << write_ms
                  << ",\"native_transport_write_ms\":" << write_ms
                  << ",\"native_transport\":\"" << json_escape(transport.transport) << "\""
                  << ",\"native_total_ms\":" << total_ms
                  << ",\"native_interactive_preview\":" << (interactive_preview ? "true" : "false")
                  << ",\"native_render_flags\":" << flags
                  << "}}";
            emit_json_line(ready.str());
            emit_trace("native_render_host_tile_render_done", "{\"request_id\":\"" + json_escape(request_id) +
                       "\",\"generation\":" + std::to_string(generation) +
                       ",\"native_tile_render_ms\":" + std::to_string(render_ms) +
                       ",\"native_total_ms\":" + std::to_string(total_ms) + "}");
        } catch (const std::exception& e) {
            emit_failed(request_id, doc_token, e.what());
            emit_trace("native_render_host_tile_render_failed", "{\"request_id\":\"" + json_escape(request_id) + "\",\"generation\":" + std::to_string(generation) + ",\"error\":\"" + json_escape(e.what()) + "\"}");
        }
    }

private:
    FPDF_DOCUMENT doc_ = nullptr;
    FPDF_PAGE page_ = nullptr;
    std::string doc_path_;
    std::string doc_key_;
    std::string doc_transport_ = "path";
#ifdef _WIN32
    HANDLE document_mapping_handle_ = nullptr;
#else
    int document_mapping_fd_ = -1;
#endif
    void* document_mapping_view_ = nullptr;
    size_t document_mapping_size_ = 0;
    int page_index_ = -1;
    int max_tile_pixels_ = 16000000;
    int progressive_slice_ms_ = 8;
    bool use_lcd_text_ = true;
    bool use_limited_image_cache_ = true;
    bool interactive_fast_preview_ = true;
    bool interactive_disable_lcd_ = true;
    bool interactive_no_smoothing_ = true;
    NativeTileTransport transport_;
    bool tile_cache_enabled_ = true;
    size_t tile_cache_max_bytes_ = 192ull * 1024ull * 1024ull;
    size_t tile_cache_max_items_ = 128;
    size_t tile_cache_bytes_ = 0;
    std::list<std::string> tile_cache_lru_;
    std::unordered_map<std::string, TileCacheEntry> tile_cache_;

    static long long ms_since(const std::chrono::steady_clock::time_point& start) {
        return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start).count();
    }

    static fs::path make_output_path(const std::string& request_id) {
        return fs::temp_directory_path() / ("spe_native_tile_" + std::to_string(static_cast<unsigned long long>(std::hash<std::thread::id>{}(std::this_thread::get_id()))) + "_" + sanitize_filename(request_id) + ".rgb");
    }

    static std::string make_tile_cache_key(const std::string& line, const std::string& document_key, int page_index, double zoom, int tx0, int ty0, int tx1, int ty1) {
        std::ostringstream k;
        k << get_string(line, "snapshot_key") << "|" << get_string(line, "base_key")
          << "|" << get_string(line, "layer_hash") << "|" << document_key
          << "|p" << page_index << "|z" << double_key(zoom)
          << "|r" << tx0 << "," << ty0 << "," << tx1 << "," << ty1;
        return k.str();
    }

    void clear_tile_cache() {
        tile_cache_.clear();
        tile_cache_lru_.clear();
        tile_cache_bytes_ = 0;
        emit_trace("native_render_host_tile_cache_cleared");
    }

    // Read-only borrowed buffer: valid until the next cache mutation.
    // Only the single render thread touches tile_cache_ and transport_.write()
    // consumes its argument synchronously before any cache mutation.
    const std::vector<unsigned char>* get_tile_cache(const std::string& key, int& stride) {
        if (!tile_cache_enabled_ || tile_cache_max_bytes_ == 0 || tile_cache_max_items_ == 0) return nullptr;
        auto it = tile_cache_.find(key);
        if (it == tile_cache_.end()) return nullptr;
        tile_cache_lru_.splice(tile_cache_lru_.begin(), tile_cache_lru_, it->second.lru_it);
        stride = it->second.stride;
        return &it->second.rgb;
    }

    void put_tile_cache(const std::string& key, std::vector<unsigned char>&& rgb, int width, int height, int stride, const std::string& request_id) {
        if (!tile_cache_enabled_ || tile_cache_max_bytes_ == 0 || tile_cache_max_items_ == 0) return;
        size_t n = rgb.size();
        if (n == 0 || n > tile_cache_max_bytes_) return;
        auto old = tile_cache_.find(key);
        if (old != tile_cache_.end()) {
            tile_cache_bytes_ -= old->second.nbytes;
            tile_cache_lru_.erase(old->second.lru_it);
            tile_cache_.erase(old);
        }
        tile_cache_lru_.push_front(key);
        TileCacheEntry e;
        e.rgb = std::move(rgb);
        e.width = width;
        e.height = height;
        e.stride = stride;
        e.nbytes = n;
        e.lru_it = tile_cache_lru_.begin();
        tile_cache_[key] = std::move(e);
        tile_cache_bytes_ += n;
        while ((!tile_cache_lru_.empty()) && (tile_cache_bytes_ > tile_cache_max_bytes_ || tile_cache_.size() > tile_cache_max_items_)) {
            std::string victim = tile_cache_lru_.back();
            tile_cache_lru_.pop_back();
            auto vit = tile_cache_.find(victim);
            if (vit != tile_cache_.end()) {
                tile_cache_bytes_ -= vit->second.nbytes;
                tile_cache_.erase(vit);
            }
        }
        emit_trace("native_render_host_tile_cache_store", "{\"request_id\":\"" + json_escape(request_id) + "\",\"bytes\":" + std::to_string(static_cast<unsigned long long>(n)) + ",\"cache_bytes\":" + std::to_string(static_cast<unsigned long long>(tile_cache_bytes_)) + ",\"items\":" + std::to_string(static_cast<unsigned long long>(tile_cache_.size())) + "}");
    }

    void close_page() {
        if (page_) {
            FPDF_ClosePage(page_);
            page_ = nullptr;
        }
        page_index_ = -1;
    }

    void close_doc() {
        close_page();
        if (doc_) {
            FPDF_CloseDocument(doc_);
            doc_ = nullptr;
        }
        if (document_mapping_view_) {
#ifdef _WIN32
            UnmapViewOfFile(document_mapping_view_);
#else
            munmap(document_mapping_view_, document_mapping_size_);
#endif
            document_mapping_view_ = nullptr;
        }
#ifdef _WIN32
        if (document_mapping_handle_) {
            CloseHandle(document_mapping_handle_);
            document_mapping_handle_ = nullptr;
        }
#else
        if (document_mapping_fd_ >= 0) {
            close(document_mapping_fd_);
            document_mapping_fd_ = -1;
        }
#endif
        document_mapping_size_ = 0;
        doc_path_.clear();
        doc_key_.clear();
        doc_transport_ = "path";
    }

    void ensure_doc(const std::string& line, const std::string& path, const std::string& document_key) {
        const std::string transport = get_string(line, "document_transport", "path");
        if (doc_ && doc_key_ == document_key) {
            emit_trace("native_render_host_doc_reuse", "{\"path\":\"" + json_escape(path) + "\",\"document_transport\":\"" + json_escape(transport) + "\"}");
            return;
        }
        close_doc();
        emit_trace("native_render_host_doc_open_begin", "{\"path\":\"" + json_escape(path) + "\",\"document_transport\":\"" + json_escape(transport) + "\"}");
        doc_transport_ = transport;
        if (transport == "shared_memory_readonly") {
            const std::string mapping_name = get_string(line, "document_shm_name");
            const uint64_t mapping_size_u64 = get_uint64(line, "document_shm_size", 0);
            if (mapping_name.empty() || mapping_size_u64 == 0 || mapping_size_u64 > static_cast<uint64_t>(SIZE_MAX)) {
                throw std::runtime_error("invalid shared-memory PDF descriptor");
            }
            document_mapping_size_ = static_cast<size_t>(mapping_size_u64);
#ifdef _WIN32
            std::wstring wide_name(mapping_name.begin(), mapping_name.end());
            document_mapping_handle_ = OpenFileMappingW(FILE_MAP_READ, FALSE, wide_name.c_str());
            if (!document_mapping_handle_) {
                throw std::runtime_error("OpenFileMappingW(document) failed: " + std::to_string(GetLastError()));
            }
            document_mapping_view_ = MapViewOfFile(document_mapping_handle_, FILE_MAP_READ, 0, 0, document_mapping_size_);
            if (!document_mapping_view_) {
                const DWORD code = GetLastError();
                CloseHandle(document_mapping_handle_);
                document_mapping_handle_ = nullptr;
                throw std::runtime_error("MapViewOfFile(document) failed: " + std::to_string(code));
            }
#else
            std::string posix_name = mapping_name;
            if (posix_name.empty() || posix_name.front() != '/') posix_name.insert(posix_name.begin(), '/');
            document_mapping_fd_ = shm_open(posix_name.c_str(), O_RDONLY, 0);
            if (document_mapping_fd_ < 0) {
                throw std::runtime_error("shm_open(document) failed");
            }
            document_mapping_view_ = mmap(nullptr, document_mapping_size_, PROT_READ, MAP_SHARED, document_mapping_fd_, 0);
            if (document_mapping_view_ == MAP_FAILED) {
                document_mapping_view_ = nullptr;
                close(document_mapping_fd_);
                document_mapping_fd_ = -1;
                throw std::runtime_error("mmap(document) failed");
            }
#endif
            doc_ = FPDF_LoadMemDocument64(document_mapping_view_, document_mapping_size_, nullptr);
        } else {
            // Established normal On-Map fast path: direct PDFium path open.
            doc_ = FPDF_LoadDocument(path.c_str(), nullptr);
            doc_path_ = path;
        }
        doc_key_ = document_key;
        if (!doc_) {
            const std::string error = transport == "shared_memory_readonly"
                ? "FPDF_LoadMemDocument64 failed: " + pdfium_last_error_string()
                : "FPDF_LoadDocument failed: " + pdfium_last_error_string();
            close_doc();
            throw std::runtime_error(error);
        }
        emit_trace("native_render_host_doc_open_done", "{\"pages\":" + std::to_string(FPDF_GetPageCount(doc_)) + ",\"document_transport\":\"" + json_escape(transport) + "\",\"document_bytes\":" + std::to_string(static_cast<unsigned long long>(document_mapping_size_)) + "}");
    }

    void ensure_page(int page_index) {
        if (page_ && page_index_ == page_index) {
            emit_trace("native_render_host_page_reuse", "{\"page_index\":" + std::to_string(page_index) + "}");
            return;
        }
        close_page();
        emit_trace("native_render_host_page_load_begin", "{\"page_index\":" + std::to_string(page_index) + "}");
        page_ = FPDF_LoadPage(doc_, page_index);
        page_index_ = page_index;
        if (!page_) {
            page_index_ = -1;
            throw std::runtime_error("FPDF_LoadPage failed: " + pdfium_last_error_string());
        }
        emit_trace("native_render_host_page_load_done", "{\"page_index\":" + std::to_string(page_index) + "}");
    }
};

static void reader_loop(SharedState& state) {
    emit_trace("native_render_host_reader_started");
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.find("\"cmd\":\"stop\"") != std::string::npos) {
            state.request_stop();
            break;
        }
        if (line.find("\"cmd\":\"capabilities\"") != std::string::npos) {
            emit_capabilities();
            continue;
        }
        if (line.find("\"cmd\":\"clear\"") != std::string::npos) {
            g_shared_memory_registry.release_all("clear_command");
            state.request_clear();
            continue;
        }
        if (line.find("\"cmd\":\"release_transport\"") != std::string::npos) {
            const std::string transport_id = get_string(line, "transport_id");
            const std::string reason = get_string(line, "reason", "client_release");
            g_shared_memory_registry.release(transport_id, reason);
            continue;
        }
        if (line.find("\"cmd\":\"render\"") != std::string::npos) {
            state.submit_render(std::move(line));
            line.clear();
            continue;
        }
    }
    state.request_stop();
    emit_trace("native_render_host_reader_stopped");
}

static void render_loop(SharedState& state) {
    PdfiumHost host;
    emit_trace("native_render_host_render_thread_started");
    while (true) {
        std::string line;
        uint64_t generation = 0;
        bool clear_requested = false;
        if (!state.wait_next(line, generation, clear_requested)) break;
        if (clear_requested) {
            host.clear();
            continue;
        }
        if (line.empty()) continue;
        host.render(line, generation, state);
    }
    emit_trace("native_render_host_render_thread_stopped");
}

int main() {
    std::ios::sync_with_stdio(false);
    emit_trace("native_render_host_started", "{\"protocol\":6,\"backend\":\"pdfium_native\",\"architecture\":\"threaded_priority_queue_latest_wins_progressive_transport_release_secure_document_input\"}");
    emit_capabilities();
    SharedState state;
    std::thread render_thread(render_loop, std::ref(state));
    reader_loop(state);
    if (render_thread.joinable()) render_thread.join();
    g_shared_memory_registry.release_all("host_shutdown");
    emit_trace("native_render_host_stopped");
    return 0;
}
