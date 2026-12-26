// SPDX-License-Identifier: GPL-3.0-only
// Read-only telemetry for engine_sound/player.py. Every 45 ms or slower one row about the car of the local player:
// wall ms, game ms, km/h, model, engine running, throttle key, brake key, rpm. Nothing in the game is changed.
// The pause menu is not reported: the VISE headers document no call for it, and an undocumented one is not guessed at.
// The player infers it, see Menu in engine_sound/player.py.
// VEHICLE_FORGE_ENGINE_TELEMETRY names a folder with cars.txt, one "<16-digit model hash> <model>" per line.
#include <vise_game.hpp>
#include <Windows.h>
#include <share.h>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <map>
#include <mutex>
#include <optional>
#include <sstream>
#include <string>

namespace {
using Clock = std::chrono::steady_clock;
std::mutex guard;
const vise_host_api_v1* api{};
vise_handle_t token{};
Clock::time_point next;
std::FILE* log_file{};
std::map<std::uint64_t, std::string> cars;

vise_str_view_t view(const char* text) { return {text, std::strlen(text)}; }
bool key(int code) { return (GetAsyncKeyState(code) & 0x8000) != 0; }

std::optional<float> number(vise::Host host, std::uint64_t native, vise::NativeHandle vehicle) {
    vise::NativeCall call{};
    if (!call.push_handle(vehicle) || host.invoke_native(native, call) != VISE_OK || call.ctx.return_count < 1) return std::nullopt;
    const float value = call.return_f32();
    return std::isfinite(value) && value >= 0 ? std::optional(value) : std::nullopt;
}

bool open_log() {
    wchar_t folder[900]{};
    const DWORD length = GetEnvironmentVariableW(L"VEHICLE_FORGE_ENGINE_TELEMETRY", folder, 900);
    if (length < 3 || length >= 900) return false;
    const std::wstring root = folder;
    std::ifstream list(root + L"/cars.txt");
    for (std::string line; std::getline(list, line) && cars.size() < 256;) {
        std::istringstream fields(line);
        std::string hash, model;
        if (!(fields >> hash >> model) || hash.size() != 16 || hash.find_first_not_of("0123456789abcdef") != std::string::npos
            || model.size() > 48 || model.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_") != std::string::npos) continue;
        cars[std::stoull(hash, nullptr, 16)] = model;
    }
    if (cars.empty()) return false;
    const std::wstring name = root + L"/engine-telemetry-" + std::to_wstring(GetCurrentProcessId()) + L"-" + std::to_wstring(GetTickCount64()) + L".csv";
    log_file = _wfsopen(name.c_str(), L"wx", _SH_DENYWR);
    return log_file != nullptr;
}

void VISE_CALL tick(void*, double) {
    std::lock_guard lock(guard);
    if (!api || Clock::now() < next) return;
    const bool ready = log_file || open_log();
    next = Clock::now() + std::chrono::milliseconds(ready ? 45 : 2000);
    if (!ready) return;
    vise::Host host(api);
    vise::game::NativeInvoker invoke(api);
    const auto player = vise::game::Player::local(api);
    const auto car = player.current_vehicle(false);
    const unsigned game = invoke.try_call<unsigned>(vise::natives::MISC::GET_GAME_TIMER).value_or(0);
    const auto known = car.valid() && car.exists() ? cars.find(car.model_hash()) : cars.end();
    const char* model = "-";
    float speed = 0, rpm = 0;
    bool running = false, throttle = false, brake = false;
    if (known != cars.end()) {
        const auto driver = invoke.try_call<vise::NativeHandle>(vise::natives::VEHICLE::GET_PED_IN_VEHICLE_SEAT, car.handle(), -1);
        const auto engine = invoke.try_call<bool>(vise::natives::VEHICLE::GET_IS_VEHICLE_ENGINE_RUNNING, car.handle());
        const auto metres = number(host, vise::natives::ENTITY::GET_ENTITY_SPEED, car.handle());
        // In title 1.0.2.1 this native returns the average engine RPM of the vehicle.
        const auto turns = number(host, vise::natives::VEHICLE::GET_VEHICLE_ENVEFF_SCALE, car.handle());
        if (driver && driver->valid() && vise::game::handles_equal(player.ped_handle(), *driver) && engine && metres && turns) {
            model = known->second.c_str();
            speed = *metres * 3.6f;
            rpm = *turns;
            running = *engine;
            throttle = key('W');
            brake = key('S') || key(VK_SPACE);
        }
    }
    std::fprintf(log_file, "%llu,%u,%.3f,%s,%d,%d,%d,%.1f\n", GetTickCount64(), game, speed, model, running, throttle, brake, rpm);
    std::fflush(log_file);
}
}

VISE_PLUGIN_ENTRY(const vise_host_api_v1* host, vise_plugin_info_v1* info) {
    if (!vise_host_compatible(host)) return VISE_ERR_ABI_MISMATCH;
    if (!info || !host->register_tick || !host->unregister_tick) return VISE_ERR_INVALID_ARG;
    {
        std::lock_guard lock(guard);
        if (api) return VISE_ERR_ALREADY_REGISTERED;
        api = host;
        next = {};
    }
    *info = {sizeof(*info), VISE_ABI_MAJOR, VISE_ABI_MINOR, view("vehicle-forge-engine-telemetry"), view("1"), view("Read-only engine telemetry for add-on sound")};
    const auto result = host->register_tick(host->ctx, tick, nullptr, &token);
    if (result != VISE_OK) {
        std::lock_guard lock(guard);
        api = nullptr;
    }
    return result;
}

VISE_PLUGIN_SHUTDOWN(const vise_host_api_v1*) {
    const vise_host_api_v1* host;
    {
        std::lock_guard lock(guard);
        host = api;
        api = nullptr;
        if (log_file) std::fclose(log_file);
        log_file = nullptr;
        cars.clear();
    }
    if (host) host->unregister_tick(host->ctx, token);
}
