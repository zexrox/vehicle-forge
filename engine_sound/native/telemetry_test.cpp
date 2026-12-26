// SPDX-License-Identifier: GPL-3.0-only
// Loads the telemetry plugin into a made-up host: life cycle, one row for a listed car, one for an unknown car, no writes.
#include <vise_game.hpp>
#include <Windows.h>
#include <bit>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

namespace {
using namespace vise::natives;
constexpr std::uint64_t model = 0x97b5bdf88ad8eaf1ULL;
constexpr vise::NativeHandle person{11, 12}, vehicle{21, 22};

struct Host {
    vise_tick_fn tick{};
    void* argument{};
    std::uint64_t hash = model;
    int added{}, removed{}, unexpected{};
};

vise_status_t VISE_CALL invoke(void* opaque, std::uint64_t native, vise_native_ctx_v1* call) {
    auto& host = *static_cast<Host*>(opaque);
    const auto one = [&](std::uint64_t value) { call->return_count = 1; call->returns[0] = value; };
    const auto handle = [&](vise::NativeHandle value) { call->return_count = 2; call->returns[0] = value.lo; call->returns[1] = value.hi; };
    if (native == PLAYER::GET_PLAYER_PED || native == PLAYER::PLAYER_PED_ID || native == VEHICLE::GET_PED_IN_VEHICLE_SEAT) handle(person);
    else if (native == PED::GET_VEHICLE_PED_IS_USING) handle(vehicle);
    else if (native == PED::IS_PED_IN_ANY_VEHICLE || native == ENTITY::DOES_ENTITY_EXIST || native == VEHICLE::GET_IS_VEHICLE_ENGINE_RUNNING) one(1);
    else if (native == ENTITY::GET_ENTITY_MODEL) one(host.hash);
    else if (native == MISC::GET_GAME_TIMER) one(5000);
    else if (native == ENTITY::GET_ENTITY_SPEED) one(std::bit_cast<std::uint32_t>(10.0f));
    else if (native == VEHICLE::GET_VEHICLE_ENVEFF_SCALE) one(std::bit_cast<std::uint32_t>(3000.0f));
    else {
        std::printf("unexpected native %016llx\n", native);
        ++host.unexpected;
        return VISE_ERR_UNAVAILABLE;
    }
    return VISE_OK;
}

std::vector<std::string> rows(const std::filesystem::path& folder) {
    std::vector<std::string> found;
    for (const auto& entry : std::filesystem::directory_iterator(folder)) {
        if (entry.path().extension() != ".csv") continue;
        std::ifstream stream(entry.path());
        for (std::string line; std::getline(stream, line);) found.push_back(line.substr(line.find(',') + 1));
    }
    return found;
}
}

int main(int count, char** arguments) {
    const auto library = count == 2 ? LoadLibraryA(arguments[1]) : nullptr;
    if (!library) return 2;
    const auto start = reinterpret_cast<vise_plugin_entry_fn>(GetProcAddress(library, "vise_plugin_init"));
    const auto stop = reinterpret_cast<vise_plugin_shutdown_fn>(GetProcAddress(library, "vise_plugin_shutdown"));
    if (!start || !stop) return 3;
    const auto folder = std::filesystem::temp_directory_path() / ("engine-telemetry-test-" + std::to_string(GetCurrentProcessId()));
    std::filesystem::create_directory(folder);
    std::ofstream(folder / "cars.txt") << "# comment\n97b5bdf88ad8eaf1 test_car\nbad line\n";
    SetEnvironmentVariableW(L"VEHICLE_FORGE_ENGINE_TELEMETRY", folder.c_str());

    Host host;
    vise_plugin_info_v1 info{};
    vise_host_api_v1 api{};
    api.size = sizeof(api);
    api.abi_major = VISE_ABI_MAJOR;
    api.abi_minor = VISE_ABI_MINOR;
    api.ctx = &host;
    api.log = [](void*, vise_log_level_t, vise_str_view_t) {};
    api.query_capability = [](void*, vise_str_view_t, std::int32_t* yes) { *yes = 1; return VISE_OK; };
    api.register_tick = [](void* opaque, vise_tick_fn tick, void* argument, vise_handle_t* token) {
        auto& self = *static_cast<Host*>(opaque);
        self.tick = tick;
        self.argument = argument;
        ++self.added;
        *token = {1, 1};
        return VISE_OK;
    };
    api.unregister_tick = [](void* opaque, vise_handle_t) { ++static_cast<Host*>(opaque)->removed; return VISE_OK; };
    api.invoke_native = invoke;

    const bool lifecycle = start(nullptr, &info) == VISE_ERR_ABI_MISMATCH && start(&api, &info) == VISE_OK && host.tick
        && start(&api, &info) == VISE_ERR_ALREADY_REGISTERED;
    if (lifecycle) {
        host.tick(host.argument, 0.016);
        host.hash = 1;
        Sleep(60);
        host.tick(host.argument, 0.016);
        stop(&api);
    }
    FreeLibrary(library);
    const auto found = rows(folder);
    std::filesystem::remove_all(folder);
    for (const auto& row : found) std::puts(row.c_str());
    // Pedal columns depend on the keyboard of the machine and are not compared.
    const bool content = found.size() == 2 && found[0].starts_with("5000,36.000,test_car,1,") && found[0].ends_with(",3000.0")
        && found[1] == "5000,0.000,-,0,0,0,0.0";
    std::printf("lifecycle %d, rows %d, unexpected natives %d\n", lifecycle, content, host.unexpected);
    return !(lifecycle && content && host.added == 1 && host.removed == 1 && !host.unexpected);
}
