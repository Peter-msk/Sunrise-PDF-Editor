#pragma once

#include <algorithm>
#include <condition_variable>
#include <cstdint>
#include <mutex>
#include <string>
#include <utility>
#include <vector>

#include "native_json.hpp"
#include "native_env.hpp"

struct RenderRequest {
    std::string line;
    std::string request_id;
    std::string doc_token;
    std::string snapshot_key;
    std::string base_key;
    std::string layer_hash;
    std::string request_kind;
    std::string render_profile;
    int request_priority = 0;
    int page_index = 0;
    int priority_score = 0;
    uint64_t sequence = 0;
    uint64_t cancel_epoch = 0;
};

static RenderRequest parse_render_request(std::string line) {
    RenderRequest r;
    r.line = std::move(line);
    r.request_id = get_string(r.line, "request_id");
    r.doc_token = get_string(r.line, "doc_token");
    r.snapshot_key = get_string(r.line, "snapshot_key");
    r.base_key = get_string(r.line, "base_key");
    r.layer_hash = get_string(r.line, "layer_hash");
    r.request_kind = lower_copy(get_string(r.line, "request_kind", "render"));
    r.render_profile = lower_copy(get_string(r.line, "render_profile", "interactive"));
    r.request_priority = get_int(r.line, "request_priority", 0);
    r.page_index = get_int(r.line, "page_index", 0);

    int score = r.request_priority;
    if (r.request_kind == "current_viewport" || r.request_kind.find("current_viewport") != std::string::npos) score += 1000;
    else if (r.request_kind.find("viewport") != std::string::npos) score += 900;
    else if (r.request_kind.find("preview") != std::string::npos) score += 700;
    else if (r.request_kind.find("high_res") != std::string::npos) score += 650;
    else if (r.request_kind.find("low_res") != std::string::npos) score += 600;

    if (r.render_profile == "interactive" || r.render_profile == "fast" || r.render_profile == "preview") score += 50;
    if (get_bool(r.line, "onmap_mode", false) || get_bool(r.line, "heavy_layer_mode", false)) score += 100;
    if (get_bool(r.line, "standard_pdf_guard", false)) score -= 500;
    r.priority_score = score;
    return r;
}

class SharedState {
public:
    SharedState()
        : priority_queue_enabled_(env_flag("SPE_NATIVE_PRIORITY_QUEUE", true)),
          drop_obsolete_queued_(env_flag("SPE_NATIVE_DROP_OBSOLETE_QUEUED", true)),
          cancel_active_on_submit_(env_flag("SPE_NATIVE_QUEUE_CANCEL_ACTIVE", true)),
          queue_max_depth_(static_cast<size_t>(std::max(1, env_int("SPE_NATIVE_RENDER_QUEUE_MAX_DEPTH", 4)))) {
        emit_trace("native_render_host_priority_queue_config",
                   "{\"enabled\":" + std::string(priority_queue_enabled_ ? "true" : "false") +
                   ",\"max_depth\":" + std::to_string(static_cast<unsigned long long>(queue_max_depth_)) +
                   ",\"drop_obsolete_queued\":" + std::string(drop_obsolete_queued_ ? "true" : "false") +
                   ",\"cancel_active_on_submit\":" + std::string(cancel_active_on_submit_ ? "true" : "false") + "}");
    }

    void submit_render(std::string line) {
        RenderRequest req = parse_render_request(std::move(line));
        std::lock_guard<std::mutex> lock(mu_);
        ++cancel_epoch_;
        req.cancel_epoch = cancel_epoch_;
        req.sequence = ++sequence_;

        if (!priority_queue_enabled_ || queue_max_depth_ <= 1) {
            if (!queue_.empty()) {
                ++dropped_obsolete_count_;
                emit_trace("native_render_host_request_dropped_obsolete",
                           "{\"request_id\":\"" + json_escape(queue_.back().request_id) +
                           "\",\"replacement_request_id\":\"" + json_escape(req.request_id) +
                           "\",\"reason\":\"latest_wins_disabled_queue\"}");
            }
            queue_.clear();
            queue_.push_back(std::move(req));
            cv_.notify_all();
            emit_trace("native_render_host_request_enqueued",
                       "{\"request_id\":\"" + json_escape(queue_.back().request_id) +
                       "\",\"priority\":" + std::to_string(queue_.back().priority_score) +
                       ",\"queue_depth\":" + std::to_string(static_cast<unsigned long long>(queue_.size())) +
                       ",\"cancel_epoch\":" + std::to_string(cancel_epoch_) + "}");
            return;
        }

        if (drop_obsolete_queued_) {
            std::vector<RenderRequest> kept;
            kept.reserve(queue_.size() + 1);
            for (auto& old : queue_) {
                bool drop = false;
                std::string reason;
                if (req.request_kind.find("current_viewport") != std::string::npos && old.request_kind.find("current_viewport") != std::string::npos) {
                    drop = true;
                    reason = "current_viewport_global_latest_wins";
                } else if (!req.doc_token.empty() && old.doc_token == req.doc_token &&
                           old.page_index == req.page_index && old.snapshot_key == req.snapshot_key &&
                           old.layer_hash == req.layer_hash && old.request_kind == req.request_kind) {
                    drop = true;
                    reason = "same_page_snapshot_latest_wins";
                }
                if (drop) {
                    ++dropped_obsolete_count_;
                    emit_trace("native_render_host_request_dropped_obsolete",
                               "{\"request_id\":\"" + json_escape(old.request_id) +
                               "\",\"replacement_request_id\":\"" + json_escape(req.request_id) +
                               "\",\"reason\":\"" + json_escape(reason) + "\"}");
                } else {
                    kept.push_back(std::move(old));
                }
            }
            queue_.swap(kept);
        }

        queue_.push_back(std::move(req));
        while (queue_.size() > queue_max_depth_) {
            size_t victim = select_worst_request_index_locked();
            RenderRequest old = std::move(queue_[victim]);
            queue_.erase(queue_.begin() + static_cast<std::ptrdiff_t>(victim));
            ++dropped_queue_full_count_;
            emit_trace("native_render_host_request_dropped_queue_full",
                       "{\"request_id\":\"" + json_escape(old.request_id) +
                       "\",\"priority\":" + std::to_string(old.priority_score) +
                       ",\"max_depth\":" + std::to_string(static_cast<unsigned long long>(queue_max_depth_)) + "}");
        }

        cv_.notify_all();
        const RenderRequest& latest = queue_.back();
        emit_trace("native_render_host_request_enqueued",
                   "{\"request_id\":\"" + json_escape(latest.request_id) +
                   "\",\"priority\":" + std::to_string(latest.priority_score) +
                   ",\"request_kind\":\"" + json_escape(latest.request_kind) +
                   "\",\"queue_depth\":" + std::to_string(static_cast<unsigned long long>(queue_.size())) +
                   ",\"cancel_epoch\":" + std::to_string(cancel_epoch_) + "}");
    }

    void request_clear() {
        std::lock_guard<std::mutex> lock(mu_);
        ++cancel_epoch_;
        queue_.clear();
        clear_requested_ = true;
        cv_.notify_all();
    }

    void request_stop() {
        std::lock_guard<std::mutex> lock(mu_);
        ++cancel_epoch_;
        stopping_ = true;
        queue_.clear();
        cv_.notify_all();
    }

    bool wait_next(std::string& line, uint64_t& generation, bool& clear_requested) {
        std::unique_lock<std::mutex> lock(mu_);
        cv_.wait(lock, [&] { return stopping_ || clear_requested_ || !queue_.empty(); });
        if (stopping_) return false;
        if (clear_requested_) {
            clear_requested_ = false;
            clear_requested = true;
            line.clear();
            generation = cancel_epoch_;
            return true;
        }
        clear_requested = false;
        size_t selected = select_best_request_index_locked();
        RenderRequest req = std::move(queue_[selected]);
        queue_.erase(queue_.begin() + static_cast<std::ptrdiff_t>(selected));
        active_cancel_epoch_ = cancel_epoch_;
        generation = active_cancel_epoch_;
        line = std::move(req.line);
        emit_trace("native_render_host_request_selected",
                   "{\"request_id\":\"" + json_escape(req.request_id) +
                   "\",\"priority\":" + std::to_string(req.priority_score) +
                   ",\"request_kind\":\"" + json_escape(req.request_kind) +
                   "\",\"queue_depth\":" + std::to_string(static_cast<unsigned long long>(queue_.size())) +
                   ",\"cancel_epoch\":" + std::to_string(active_cancel_epoch_) + "}");
        return true;
    }

    bool is_stale(uint64_t generation) const {
        std::lock_guard<std::mutex> lock(mu_);
        if (stopping_ || clear_requested_) return true;
        if (!cancel_active_on_submit_) return false;
        return generation != cancel_epoch_;
    }

    uint64_t generation() const {
        std::lock_guard<std::mutex> lock(mu_);
        return cancel_epoch_;
    }

private:
    size_t select_best_request_index_locked() const {
        size_t best = 0;
        for (size_t i = 1; i < queue_.size(); ++i) {
            const auto& a = queue_[i];
            const auto& b = queue_[best];
            if (a.priority_score > b.priority_score ||
                (a.priority_score == b.priority_score && a.sequence > b.sequence)) {
                best = i;
            }
        }
        return best;
    }

    size_t select_worst_request_index_locked() const {
        size_t worst = 0;
        for (size_t i = 1; i < queue_.size(); ++i) {
            const auto& a = queue_[i];
            const auto& b = queue_[worst];
            if (a.priority_score < b.priority_score ||
                (a.priority_score == b.priority_score && a.sequence < b.sequence)) {
                worst = i;
            }
        }
        return worst;
    }

    mutable std::mutex mu_;
    std::condition_variable cv_;
    std::vector<RenderRequest> queue_;
    bool clear_requested_ = false;
    bool stopping_ = false;
    bool priority_queue_enabled_ = true;
    bool drop_obsolete_queued_ = true;
    bool cancel_active_on_submit_ = true;
    size_t queue_max_depth_ = 4;
    uint64_t cancel_epoch_ = 0;
    uint64_t active_cancel_epoch_ = 0;
    uint64_t sequence_ = 0;
    uint64_t dropped_obsolete_count_ = 0;
    uint64_t dropped_queue_full_count_ = 0;
};

