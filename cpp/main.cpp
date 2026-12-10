#include "App.h"

#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <string_view>

namespace {

std::string render_tile(std::int64_t tile) {
    constexpr std::int64_t scale = 1 << 20;
    constexpr std::uint32_t limit = 256;

    std::uint32_t total = 0;
    std::uint32_t escaped = 0;
    std::uint64_t checksum = 14695981039346656037ULL;

    for (std::int64_t row = 0; row < 64; ++row) {
        const auto cy = scale * 9 / 100 + row * 512;
        for (std::int64_t column = 0; column < 64; ++column) {
            const auto cx = -scale * 83 / 100 + tile * 32768 + column * 512;
            std::int64_t x = 0;
            std::int64_t y = 0;
            std::uint32_t count = 0;
            while (count < limit) {
                const auto xx = x * x;
                const auto yy = y * y;
                if (xx + yy > 4 * scale * scale) {
                    break;
                }
                y = 2 * x * y / scale + cy;
                x = (xx - yy) / scale + cx;
                ++count;
            }
            total += count;
            escaped += count < limit;
            checksum = (checksum ^ count) * 1099511628211ULL;
        }
    }
    return "{\"iterations\":" + std::to_string(total) +
           ",\"escaped\":" + std::to_string(escaped) +
           ",\"checksum\":\"" + std::to_string(checksum) + "\"}";
}

}  // namespace

int main(int argc, char **argv) {
    if (argc != 2) {
        std::cerr << "Usage: compet-api-cpp PORT\n";
        return 1;
    }

    const std::string_view argument = argv[1];
    unsigned short port;
    const auto end = argument.data() + argument.size();
    const auto [parsed, error] = std::from_chars(argument.data(), end, port);
    if (error != std::errc{} || parsed != end || port == 0) {
        std::cerr << "Invalid port\n";
        return 1;
    }

    uWS::App app;
    app.get("/json", [](auto *response, auto *) {
        response->writeHeader("Content-Type", "application/json")
            ->end(R"({"message":"hello"})");
    });
    app.get("/mandelbrot/:tile", [](auto *response, auto *request) {
        const auto tile = request->getParameter(0);
        if (tile.size() != 1 || tile.front() < '0' || tile.front() > '3') {
            response->writeStatus("400 Bad Request")->end();
            return;
        }
        response->writeHeader("Content-Type", "application/json")
            ->end(render_tile(tile.front() - '0'));
    });

    bool listening = false;
    app.listen("127.0.0.1", port, [&listening](auto *socket) {
        listening = socket != nullptr;
    });
    if (!listening) {
        std::cerr << "Could not listen on loopback port " << port << '\n';
        return 1;
    }

    app.run();
}
