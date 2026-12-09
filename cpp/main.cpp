#include "App.h"

#include <charconv>
#include <iostream>
#include <string_view>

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
