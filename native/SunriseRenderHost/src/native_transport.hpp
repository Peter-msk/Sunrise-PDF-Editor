#pragma once

#include <algorithm>
#include <chrono>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <memory>
#include <stdexcept>
#include <string>
#include <thread>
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

#include "native_json.hpp"
#include "native_env.hpp"

namespace fs = std::filesystem;

class NativeSharedMemoryRegistry {
public:
    NativeSharedMemoryRegistry()
        : max_entries_(static_cast<size_t>(std::max(1, env_int("SPE_NATIVE_SHARED_MEMORY_MAX_ENTRIES", 16)))),
          max_bytes_(static_cast<size_t>(std::max(1, env_int("SPE_NATIVE_SHARED_MEMORY_MAX_MB", 256))) * 1024ull * 1024ull) {}

    bool create(const std::string& request_id, const std::vector<unsigned char>& rgb, std::string& transport_id, std::string& shm_name) {
        if (rgb.empty()) return false;
        release_expired("before_create");
        std::lock_guard<std::mutex> lock(mu_);
        if (entries_.size() >= max_entries_ || current_bytes_ + rgb.size() > max_bytes_) {
            emit_trace("native_render_host_shared_memory_budget_exceeded",
                       "{\"request_id\":\"" + json_escape(request_id) +
                       "\",\"bytes\":" + std::to_string(static_cast<unsigned long long>(rgb.size())) +
                       ",\"current_bytes\":" + std::to_string(static_cast<unsigned long long>(current_bytes_)) +
                       ",\"entries\":" + std::to_string(static_cast<unsigned long long>(entries_.size())) + "}");
            return false;
        }
        const uint64_t seq = ++sequence_;
        transport_id = "shm_" + std::to_string(static_cast<unsigned long long>(seq)) + "_" + sanitize_filename(request_id);
#ifdef _WIN32
        shm_name = "Local\\SunrisePDFEditorTile_" + std::to_string(static_cast<unsigned long long>(GetCurrentProcessId())) + "_" + transport_id;
        LARGE_INTEGER size;
        size.QuadPart = static_cast<LONGLONG>(rgb.size());
        HANDLE hMap = CreateFileMappingA(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE,
                                         static_cast<DWORD>((static_cast<unsigned long long>(rgb.size()) >> 32) & 0xffffffffu),
                                         static_cast<DWORD>(static_cast<unsigned long long>(rgb.size()) & 0xffffffffu),
                                         shm_name.c_str());
        if (!hMap) return false;
        void* view = MapViewOfFile(hMap, FILE_MAP_WRITE, 0, 0, rgb.size());
        if (!view) {
            CloseHandle(hMap);
            return false;
        }
        std::memcpy(view, rgb.data(), rgb.size());
        FlushViewOfFile(view, rgb.size());
        UnmapViewOfFile(view);
        Entry e;
        e.nbytes = rgb.size();
        e.shm_name = shm_name;
        e.created = std::chrono::steady_clock::now();
        e.handle = hMap;
        entries_[transport_id] = e;
        current_bytes_ += rgb.size();
        emit_trace("native_render_host_shared_memory_created",
                   "{\"request_id\":\"" + json_escape(request_id) +
                   "\",\"transport_id\":\"" + json_escape(transport_id) +
                   "\",\"shm_name\":\"" + json_escape(shm_name) +
                   "\",\"bytes\":" + std::to_string(static_cast<unsigned long long>(rgb.size())) +
                   ",\"entries\":" + std::to_string(static_cast<unsigned long long>(entries_.size())) + "}");
        return true;
#else
        (void)request_id;
        (void)rgb;
        transport_id.clear();
        shm_name.clear();
        return false;
#endif
    }

    bool release(const std::string& transport_id, const std::string& reason = "client_release") {
        if (transport_id.empty()) return false;
        std::lock_guard<std::mutex> lock(mu_);
        auto it = entries_.find(transport_id);
        if (it == entries_.end()) {
            emit_trace("native_render_host_transport_release_miss",
                       "{\"transport_id\":\"" + json_escape(transport_id) + "\",\"reason\":\"" + json_escape(reason) + "\"}");
            return false;
        }
        const size_t nbytes = it->second.nbytes;
#ifdef _WIN32
        if (it->second.handle) CloseHandle(it->second.handle);
#endif
        current_bytes_ = (current_bytes_ >= nbytes) ? (current_bytes_ - nbytes) : 0;
        entries_.erase(it);
        emit_trace("native_render_host_transport_released",
                   "{\"transport_id\":\"" + json_escape(transport_id) +
                   "\",\"reason\":\"" + json_escape(reason) +
                   "\",\"bytes\":" + std::to_string(static_cast<unsigned long long>(nbytes)) +
                   ",\"remaining_entries\":" + std::to_string(static_cast<unsigned long long>(entries_.size())) +
                   ",\"remaining_bytes\":" + std::to_string(static_cast<unsigned long long>(current_bytes_)) + "}");
        return true;
    }

    void release_all(const std::string& reason = "release_all") {
        std::lock_guard<std::mutex> lock(mu_);
#ifdef _WIN32
        for (auto& kv : entries_) {
            if (kv.second.handle) CloseHandle(kv.second.handle);
        }
#endif
        const size_t count = entries_.size();
        const size_t bytes = current_bytes_;
        entries_.clear();
        current_bytes_ = 0;
        emit_trace("native_render_host_transport_release_all",
                   "{\"reason\":\"" + json_escape(reason) +
                   "\",\"count\":" + std::to_string(static_cast<unsigned long long>(count)) +
                   ",\"bytes\":" + std::to_string(static_cast<unsigned long long>(bytes)) + "}");
    }

    void release_expired(const std::string& reason = "ttl_expired") {
        const int ttl_ms = std::max(0, env_int("SPE_NATIVE_SHARED_MEMORY_TTL_MS", 30000));
        if (ttl_ms <= 0) return;
        std::lock_guard<std::mutex> lock(mu_);
        const auto now = std::chrono::steady_clock::now();
        std::vector<std::string> expired;
        for (const auto& kv : entries_) {
            const auto age = std::chrono::duration_cast<std::chrono::milliseconds>(now - kv.second.created).count();
            if (age >= ttl_ms) expired.push_back(kv.first);
        }
        for (const auto& id : expired) {
            auto it = entries_.find(id);
            if (it == entries_.end()) continue;
#ifdef _WIN32
            if (it->second.handle) CloseHandle(it->second.handle);
#endif
            current_bytes_ = (current_bytes_ >= it->second.nbytes) ? (current_bytes_ - it->second.nbytes) : 0;
            entries_.erase(it);
        }
        if (!expired.empty()) {
            emit_trace("native_render_host_transport_release_expired",
                       "{\"reason\":\"" + json_escape(reason) +
                       "\",\"count\":" + std::to_string(static_cast<unsigned long long>(expired.size())) +
                       ",\"remaining_entries\":" + std::to_string(static_cast<unsigned long long>(entries_.size())) +
                       ",\"remaining_bytes\":" + std::to_string(static_cast<unsigned long long>(current_bytes_)) + "}");
        }
    }

private:
    struct Entry {
        size_t nbytes = 0;
        std::string shm_name;
        std::chrono::steady_clock::time_point created;
#ifdef _WIN32
        HANDLE handle = nullptr;
#endif
    };
    std::mutex mu_;
    std::unordered_map<std::string, Entry> entries_;
    size_t current_bytes_ = 0;
    size_t max_entries_ = 16;
    size_t max_bytes_ = 256ull * 1024ull * 1024ull;
    uint64_t sequence_ = 0;
};

static NativeSharedMemoryRegistry g_shared_memory_registry;

struct NativeTileTransportResult {
    std::string transport = "file_rgb";
    fs::path file_path;
    std::string transport_id;
    std::string shm_name;
    size_t nbytes = 0;
    long long elapsed_ms = 0;
    bool file_backed = true;
};

static void release_transport_result(const NativeTileTransportResult& transport, const std::string& reason) {
    try {
        if (transport.transport == "shared_memory") {
            if (!transport.transport_id.empty()) {
                g_shared_memory_registry.release(transport.transport_id, reason);
            }
            return;
        }
        if (!transport.file_path.empty()) {
            fs::remove(transport.file_path);
        }
    } catch (...) {
        emit_trace("native_render_host_transport_cleanup_failed",
                   "{\"transport\":\"" + json_escape(transport.transport) +
                   "\",\"transport_id\":\"" + json_escape(transport.transport_id) +
                   "\",\"reason\":\"" + json_escape(reason) + "\"}");
    }
}

class NativeTileTransport {
public:
    NativeTileTransport()
        : mode_(env_string("SPE_NATIVE_TILE_TRANSPORT", "shared_memory")),
          mmap_min_bytes_(static_cast<size_t>(std::max(0, env_int("SPE_NATIVE_MMAP_FILE_MIN_BYTES", 2 * 1024 * 1024)))),
          shared_memory_requested_(env_flag("SPE_NATIVE_SHARED_MEMORY", true)),
          shared_memory_min_bytes_(static_cast<size_t>(std::max(0, env_int("SPE_NATIVE_SHARED_MEMORY_MIN_BYTES", 4 * 1024 * 1024)))) {
        mode_ = normalize_mode(mode_);
        emit_trace("native_render_host_transport_config",
                   "{\"mode\":\"" + json_escape(mode_) +
                   "\",\"mmap_min_bytes\":" + std::to_string(static_cast<unsigned long long>(mmap_min_bytes_)) +
                   ",\"shared_memory_requested\":" + std::string(shared_memory_requested_ ? "true" : "false") +
                   ",\"shared_memory_min_bytes\":" + std::to_string(static_cast<unsigned long long>(shared_memory_min_bytes_)) + "}");
        if (shared_memory_requested_ || mode_ == "shared_memory") {
            emit_trace("native_render_host_shared_memory_handshake_enabled",
                       "{\"mode\":\"" + json_escape(mode_) +
                       "\",\"release_command\":\"release_transport\"}");
        }
    }

    NativeTileTransportResult write(const std::string& request_id, const std::vector<unsigned char>& rgb, bool cache_hit, const std::string& requested_mode = "") const {
        const auto start = std::chrono::steady_clock::now();
        NativeTileTransportResult result;
        result.nbytes = rgb.size();
        const std::string effective_mode = normalize_mode(requested_mode.empty() ? mode_ : requested_mode);
        const bool prefer_shared = should_use_shared_memory(rgb.size(), effective_mode);
        const bool prefer_mmap = !prefer_shared && should_use_mmap(rgb.size(), effective_mode);
        if (prefer_shared) {
            std::string transport_id;
            std::string shm_name;
            if (g_shared_memory_registry.create(request_id, rgb, transport_id, shm_name)) {
                result.transport = "shared_memory";
                result.transport_id = transport_id;
                result.shm_name = shm_name;
                result.file_backed = false;
                result.elapsed_ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start).count();
                emit_trace("native_render_host_transport_written",
                           "{\"request_id\":\"" + json_escape(request_id) +
                           "\",\"transport\":\"shared_memory\",\"transport_id\":\"" + json_escape(result.transport_id) +
                           "\",\"shm_name\":\"" + json_escape(result.shm_name) +
                           "\",\"bytes\":" + std::to_string(static_cast<unsigned long long>(rgb.size())) +
                           ",\"elapsed_ms\":" + std::to_string(result.elapsed_ms) + "}");
                return result;
            }
            emit_trace("native_render_host_transport_fallback",
                       "{\"request_id\":\"" + json_escape(request_id) +
                       "\",\"from\":\"shared_memory\",\"to\":\"mmap_or_file\",\"reason\":\"shared_memory_create_failed_or_budget_exceeded\"}");
        }
        result.file_path = make_output_path(request_id, prefer_mmap);
        try {
            if (prefer_mmap) {
                write_mmap_file(result.file_path, rgb);
                result.transport = "mmap_file_rgb";
            } else {
                write_plain_file(result.file_path, rgb);
                result.transport = "file_rgb";
            }
        } catch (const std::exception& e) {
            if (prefer_mmap) {
                emit_trace("native_render_host_transport_fallback",
                           "{\"request_id\":\"" + json_escape(request_id) +
                           "\",\"from\":\"mmap_file_rgb\",\"to\":\"file_rgb\",\"error\":\"" + json_escape(e.what()) + "\"}");
                result.file_path = make_output_path(request_id, false);
                write_plain_file(result.file_path, rgb);
                result.transport = "file_rgb";
            } else {
                throw;
            }
        }
        result.transport_id = sanitize_filename(request_id) + (cache_hit ? "_cache" : "_render");
        result.elapsed_ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start).count();
        emit_trace("native_render_host_transport_written",
                   "{\"request_id\":\"" + json_escape(request_id) +
                   "\",\"transport\":\"" + json_escape(result.transport) +
                   "\",\"bytes\":" + std::to_string(static_cast<unsigned long long>(rgb.size())) +
                   ",\"elapsed_ms\":" + std::to_string(result.elapsed_ms) + "}");
        return result;
    }

private:
    std::string mode_ = "shared_memory";
    size_t mmap_min_bytes_ = 2ull * 1024ull * 1024ull;
    bool shared_memory_requested_ = true;
    size_t shared_memory_min_bytes_ = 4ull * 1024ull * 1024ull;

    static std::string normalize_mode(std::string mode) {
        std::transform(mode.begin(), mode.end(), mode.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        if (mode == "mmap" || mode == "memory_mapped" || mode == "memory-mapped" || mode == "mmap_file_rgb") return "mmap_file";
        if (mode == "file" || mode == "rgb") return "file_rgb";
        if (mode == "shared" || mode == "shm") return "shared_memory";
        if (mode == "file_rgb" || mode == "mmap_file" || mode == "auto" || mode == "shared_memory") return mode;
        return "file_rgb";
    }

    bool should_use_shared_memory(size_t nbytes, const std::string& effective_mode) const {
        if (!shared_memory_requested_ || nbytes == 0) return false;
        if (nbytes < shared_memory_min_bytes_) return false;
        return effective_mode == "shared_memory" || effective_mode == "auto";
    }

    bool should_use_mmap(size_t nbytes, const std::string& effective_mode) const {
        if (nbytes == 0) return false;
        if (effective_mode == "file_rgb") return false;
        if (effective_mode == "mmap_file") return nbytes >= mmap_min_bytes_;
        if (effective_mode == "auto") return nbytes >= mmap_min_bytes_;
        if (effective_mode == "shared_memory") return nbytes >= mmap_min_bytes_;
        return false;
    }

    static fs::path make_output_path(const std::string& request_id, bool mmap_file) {
        return fs::temp_directory_path() / ("spe_native_tile_" + std::to_string(static_cast<unsigned long long>(std::hash<std::thread::id>{}(std::this_thread::get_id()))) + "_" + sanitize_filename(request_id) + (mmap_file ? ".mmap.rgb" : ".rgb"));
    }

    static void write_plain_file(const fs::path& out, const std::vector<unsigned char>& rgb) {
        std::ofstream f(out, std::ios::binary | std::ios::trunc);
        if (!f) throw std::runtime_error("failed to open native tile output file");
        f.write(reinterpret_cast<const char*>(rgb.data()), static_cast<std::streamsize>(rgb.size()));
        if (!f) throw std::runtime_error("failed to write native tile output file");
    }

    static void write_mmap_file(const fs::path& out, const std::vector<unsigned char>& rgb) {
        if (rgb.empty()) {
            write_plain_file(out, rgb);
            return;
        }
#ifdef _WIN32
        HANDLE hFile = CreateFileW(out.wstring().c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_TEMPORARY | FILE_ATTRIBUTE_NOT_CONTENT_INDEXED, nullptr);
        if (hFile == INVALID_HANDLE_VALUE) throw std::runtime_error("CreateFileW failed for mmap transport");
        LARGE_INTEGER size;
        size.QuadPart = static_cast<LONGLONG>(rgb.size());
        if (!SetFilePointerEx(hFile, size, nullptr, FILE_BEGIN) || !SetEndOfFile(hFile)) {
            CloseHandle(hFile);
            throw std::runtime_error("failed to size mmap transport file");
        }
        HANDLE hMap = CreateFileMappingW(hFile, nullptr, PAGE_READWRITE, 0, 0, nullptr);
        if (!hMap) {
            CloseHandle(hFile);
            throw std::runtime_error("CreateFileMappingW failed for mmap transport");
        }
        void* view = MapViewOfFile(hMap, FILE_MAP_WRITE, 0, 0, rgb.size());
        if (!view) {
            CloseHandle(hMap);
            CloseHandle(hFile);
            throw std::runtime_error("MapViewOfFile failed for mmap transport");
        }
        std::memcpy(view, rgb.data(), rgb.size());
        FlushViewOfFile(view, rgb.size());
        UnmapViewOfFile(view);
        CloseHandle(hMap);
        CloseHandle(hFile);
#else
        int fd = ::open(out.u8string().c_str(), O_RDWR | O_CREAT | O_TRUNC, 0600);
        if (fd < 0) throw std::runtime_error("open failed for mmap transport");
        auto close_fd = [&]() { if (fd >= 0) { ::close(fd); fd = -1; } };
        if (::ftruncate(fd, static_cast<off_t>(rgb.size())) != 0) {
            close_fd();
            throw std::runtime_error("ftruncate failed for mmap transport");
        }
        void* view = ::mmap(nullptr, rgb.size(), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        if (view == MAP_FAILED) {
            close_fd();
            throw std::runtime_error("mmap failed for native tile transport");
        }
        std::memcpy(view, rgb.data(), rgb.size());
        ::msync(view, rgb.size(), MS_SYNC);
        ::munmap(view, rgb.size());
        close_fd();
#endif
    }
};

