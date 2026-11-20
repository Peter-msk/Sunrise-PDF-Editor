#pragma once

#include <algorithm>
#include <cctype>
#include <condition_variable>
#include <cstdio>
#include <cstdint>
#include <iostream>
#include <mutex>
#include <regex>
#include <sstream>
#include <string>
#include <vector>

static std::mutex g_out_mutex;

static std::string json_escape(const std::string& s) {
    std::ostringstream o;
    for (unsigned char c : s) {
        switch (c) {
        case '\\': o << "\\\\"; break;
        case '"': o << "\\\""; break;
        case '\b': o << "\\b"; break;
        case '\f': o << "\\f"; break;
        case '\n': o << "\\n"; break;
        case '\r': o << "\\r"; break;
        case '\t': o << "\\t"; break;
        default:
            if (c < 0x20) {
                char buf[8];
                std::snprintf(buf, sizeof(buf), "\\u%04x", c);
                o << buf;
            } else {
                o << c;
            }
        }
    }
    return o.str();
}

static std::string unescape_json_string(const std::string& s) {
    std::string out;
    out.reserve(s.size());
    for (size_t i = 0; i < s.size(); ++i) {
        char c = s[i];
        if (c != '\\' || i + 1 >= s.size()) {
            out.push_back(c);
            continue;
        }
        char n = s[++i];
        switch (n) {
        case 'n': out.push_back('\n'); break;
        case 'r': out.push_back('\r'); break;
        case 't': out.push_back('\t'); break;
        case 'b': out.push_back('\b'); break;
        case 'f': out.push_back('\f'); break;
        case '\\': out.push_back('\\'); break;
        case '"': out.push_back('"'); break;
        default: out.push_back(n); break;
        }
    }
    return out;
}

static std::string get_string(const std::string& line, const std::string& key, const std::string& def = "") {
    std::regex r("\\\"" + key + "\\\"\\s*:\\s*\\\"((?:\\\\.|[^\\\"\\\\])*)\\\"");
    std::smatch m;
    if (std::regex_search(line, m, r) && m.size() > 1) return unescape_json_string(m[1].str());
    return def;
}

static int get_int(const std::string& line, const std::string& key, int def = 0) {
    std::regex r("\\\"" + key + "\\\"\\s*:\\s*(-?\\d+)");
    std::smatch m;
    if (std::regex_search(line, m, r) && m.size() > 1) {
        try { return std::stoi(m[1].str()); } catch (...) {}
    }
    return def;
}

static uint64_t get_uint64(const std::string& line, const std::string& key, uint64_t def = 0) {
    std::regex r("\\\"" + key + "\\\"\\s*:\\s*(\\d+)");
    std::smatch m;
    if (std::regex_search(line, m, r) && m.size() > 1) {
        try { return static_cast<uint64_t>(std::stoull(m[1].str())); } catch (...) {}
    }
    return def;
}

static double get_double(const std::string& line, const std::string& key, double def = 0.0) {
    std::regex r("\\\"" + key + "\\\"\\s*:\\s*(-?\\d+(?:\\.\\d+)?)");
    std::smatch m;
    if (std::regex_search(line, m, r) && m.size() > 1) {
        try { return std::stod(m[1].str()); } catch (...) {}
    }
    return def;
}

static bool get_bool(const std::string& line, const std::string& key, bool def = false) {
    std::regex r("\\\"" + key + "\\\"\\s*:\\s*(true|false|1|0)", std::regex::icase);
    std::smatch m;
    if (std::regex_search(line, m, r) && m.size() > 1) {
        std::string v = m[1].str();
        std::transform(v.begin(), v.end(), v.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        return v == "true" || v == "1";
    }
    std::string sv = get_string(line, key, "");
    if (!sv.empty()) {
        std::transform(sv.begin(), sv.end(), sv.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        return !(sv == "0" || sv == "false" || sv == "off" || sv == "disabled" || sv == "none" || sv == "no");
    }
    return def;
}

static std::vector<int> get_int_array4(const std::string& line, const std::string& key) {
    std::regex r("\\\"" + key + "\\\"\\s*:\\s*\\[\\s*(-?\\d+)\\s*,\\s*(-?\\d+)\\s*,\\s*(-?\\d+)\\s*,\\s*(-?\\d+)\\s*\\]");
    std::smatch m;
    if (std::regex_search(line, m, r) && m.size() == 5) {
        return { std::stoi(m[1].str()), std::stoi(m[2].str()), std::stoi(m[3].str()), std::stoi(m[4].str()) };
    }
    return {0, 0, 1, 1};
}

static void emit_json_line(const std::string& line) {
    std::lock_guard<std::mutex> lock(g_out_mutex);
    std::cout << line << std::endl;
}

static void emit_trace(const std::string& event, const std::string& payload = "{}") {
    emit_json_line("{\"type\":\"trace\",\"event\":\"" + json_escape(event) + "\",\"payload\":" + payload + "}");
}

static void emit_failed(const std::string& request_id, const std::string& doc_token, const std::string& error) {
    emit_json_line("{\"type\":\"failed\",\"request_id\":\"" + json_escape(request_id) +
                   "\",\"doc_token\":\"" + json_escape(doc_token) +
                   "\",\"error\":\"" + json_escape(error) + "\"}");
}

static void emit_cancelled(const std::string& request_id, const std::string& doc_token, const std::string& reason, uint64_t generation) {
    emit_json_line("{\"type\":\"cancelled\",\"request_id\":\"" + json_escape(request_id) +
                   "\",\"doc_token\":\"" + json_escape(doc_token) +
                   "\",\"reason\":\"" + json_escape(reason) +
                   "\",\"generation\":" + std::to_string(generation) + "}");
}

