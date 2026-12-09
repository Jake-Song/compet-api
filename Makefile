BUILD := $(CURDIR)/.build
UWS := $(BUILD)/uWebSockets
UWS_TAG := v20.51.0
UWS_COMMIT := 53e835c1fa71ea64303b48418fec46533318bf91
OHA_VERSION := v1.10.0
OHA_SHA256 := 8043b2b3d5bf449c34d4868f38c44267f6ecb4d9153f1d79be054d8dbb139e7c
CARGO ?= cargo

.PHONY: setup python rust cpp
.DELETE_ON_ERROR:

setup: python rust cpp $(BUILD)/oha

$(BUILD):
	mkdir -p "$@"

python: $(BUILD)/venv/.installed

$(BUILD)/venv/.installed: python/requirements.txt | $(BUILD)
	uv --cache-dir "$(BUILD)/uv-cache" venv --allow-existing "$(BUILD)/venv" --python python3
	uv --cache-dir "$(BUILD)/uv-cache" pip sync --python "$(BUILD)/venv/bin/python" "$<"
	touch "$@"

rust: | $(BUILD)
	CARGO_HOME="$(BUILD)/cargo" CARGO_TARGET_DIR="$(BUILD)/rust" $(CARGO) build --release --locked --manifest-path rust/Cargo.toml

$(UWS)/.ready: | $(BUILD)
	test -d "$(UWS)/.git" || git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$(UWS_TAG)" https://github.com/uNetworking/uWebSockets.git "$(UWS)"
	test "$$(git -C "$(UWS)" rev-parse HEAD)" = "$(UWS_COMMIT)"
	git -C "$(UWS)" submodule update --init --depth 1 uSockets
	touch "$@"

cpp: $(BUILD)/compet-api-cpp

$(BUILD)/compet-api-cpp: cpp/main.cpp $(UWS)/.ready
	$(MAKE) -C "$(UWS)/uSockets"
	$(CXX) -std=c++17 -O3 -DNDEBUG -DLIBUS_NO_SSL -DUWS_NO_ZLIB -I"$(UWS)/src" -I"$(UWS)/uSockets/src" "$<" "$(UWS)/uSockets/uSockets.a" -pthread -o "$@"

$(BUILD)/oha: | $(BUILD)
	curl --fail --silent --show-error --location "https://github.com/hatoo/oha/releases/download/$(OHA_VERSION)/oha-linux-amd64-pgo" --output "$@"
	printf '%s  %s\n' "$(OHA_SHA256)" "$@" | sha256sum --check
	chmod +x "$@"
