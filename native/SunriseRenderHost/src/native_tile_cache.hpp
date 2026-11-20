#pragma once

#include <iomanip>
#include <list>
#include <sstream>
#include <string>
#include <vector>

struct TileCacheEntry {
    std::vector<unsigned char> rgb;
    int width = 0;
    int height = 0;
    int stride = 0;
    size_t nbytes = 0;
    std::list<std::string>::iterator lru_it;
};

static std::string double_key(double v) {
    std::ostringstream o;
    o << std::fixed << std::setprecision(5) << v;
    return o.str();
}

