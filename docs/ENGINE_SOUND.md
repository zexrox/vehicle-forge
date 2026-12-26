# Engine sound from engine data

`engine_sound` gives an add-on its own engine sound without recordings. You describe the engine, the module calculates how it
sounds and writes one small JSON file. A player outside the game turns live telemetry into that sound. It is an experimental,
optional tool: the Studio, compiled packages and the vehicle runtime do not depend on it and do not change.

This is external playback. It does not author native game audio, so both criteria of "Custom vehicle audio" in the
[roadmap](../ROADMAP.md) stay open.

## Create a sound

Build the synthesis library once. The option is off by default, so runner builds are unaffected.

~~~powershell
cmake -S . -B build/runtime -A x64 -DENGINE_SOUND=ON -DVISE_INCLUDE_DIR=../vise-forge/sdk/include
cmake --build build/runtime --config Release
ctest --test-dir build/runtime -C Release --output-on-failure
~~~

Without `VISE_INCLUDE_DIR` only the synthesis is built and CMake says that the telemetry plugin is missing. That is enough for
`create` and `preview`.

Add the engine to `config` of the project file. Three fields are required; everything else is estimated, and the result names
what was estimated, `boost_bar` included. Gear ratios, limiter, start and RPM scale are always listed as estimated, because they
are not part of the engine data.

~~~json
"engine": {
  "cylinders": 8,
  "displacement_l": 5.0,
  "redline_rpm": 7400,
  "layout": "v",
  "torque_nm": 560,
  "exhaust": "sport"
}
~~~

| Field | Values |
| --- | --- |
| `cylinders`, `layout` | `inline` 3, 4, 5, 6; `flat` 4, 6; `v` 6, 8, 10, 12; `v-flat-plane` 8 |
| `displacement_l` | 0.6 to 9 |
| `redline_rpm` | 4000 to 10500 |
| `idle_rpm` | 450 to 1600 |
| `torque_nm` | 50 to 1600, the peak torque |
| `aspiration` | `naturally_aspirated` or `turbocharged` |
| `boost_bar` | 0.1 to 2.8, turbocharged engines only |
| `engine_position` | `front`, `mid`, `rear` |
| `exhaust` | `road`, `sport`, `race` |

~~~powershell
.venv/Scripts/python -m engine_sound create my_car.vehicle my_car.sound.json
.venv/Scripts/python -m engine_sound preview my_car.sound.json my_car.wav
~~~

`create` accepts a project JSON file or an exported `.vehicle` archive and takes up to a minute. It refuses a sound that clips,
has a hole in the rev range, or misses the stated torque by more than about 15 % once everything is tuned. `preview` writes a WAV with start, idle, revs, a pull with a gear
change, a lift and the overrun. No game is needed for either.

## Hear it in the game (experimental)

1. Install `vehicle_engine_telemetry.asi` from `build/runtime/Release` as a plugin of your runner.
2. List the cars: `python -m engine_sound cars <folder> my_car.sound.json`
3. Start the runner with the environment variable `VEHICLE_FORGE_ENGINE_TELEMETRY` set to that folder.
4. Start the player: `python -m engine_sound play <game process ID> <folder> my_car.sound.json`

The player ends with the game. To roll back, remove the plugin; no other file was changed.

A sound file is checked completely before anything uses it: a missing, unknown or out-of-range value is refused with its name.

### Pause menu

The VISE headers document no call that tells whether the pause menu is open, and the player does not guess with an undocumented
one. It is silent as long as the menu **may** be open:

- Silence starts at once with Escape, with a lost focus, when the game timer stops, and when speed and RPM of a moving car stop
  changing.
- Sound returns when the car is driven: it accelerates by at least 2 m/s² for 0.4 s, or its speed or RPM climbs while the throttle
  key is held, or the engine is started, or the player gets into the car.

So after a menu or Alt+Tab the engine stays silent until you accelerate. With a gamepad or a remapped key, which the telemetry
does not see, gentle acceleration is not enough. Two cases remain open: a menu opened by another key or a
gamepad while the car **stands** cannot be seen if the game timer goes on, and a car that rolls down a steep hill behind a menu
that does not stop the game can bring the sound back.

### Isolated game test

Use a separate copy of the runner with one add-on and no other sound tool. VISE Forge has 16 tick slots for all plugins together.

1. Copy `vehicle_engine_telemetry.asi` into the plugin folder of that copy and follow the steps above.
2. Before driving, open the newest `engine-telemetry-*.csv` in the folder. In the car, the fourth column must be the vehicle ID and
   the last one must follow the RPM. If not, stop: the plugin does not fit this setup.
3. Check in this order: engine start, idle, pull through the gears, lift, braking to a stop.
4. While driving, press Escape, release it and wait ten seconds in the menu; walk through the menu with W and S; close it. It must
   be silent until you accelerate. Repeat with Alt+Tab and with the menu opened by a gamepad.
5. Leave the car, then quit the game. Both must end the sound, and the player must print the number of dropouts.
6. Remove the plugin file, the log folder and the environment variable.

The donor engine remains audible underneath. This module does not mute it.

## How it works

~~~text
engine data -> design.py -> sound file -> player.py -> synth.py -> enginesynth.cpp -> Windows audio
                                             ^
game -> telemetry.cpp -> CSV -> control.py --+
~~~

- `native/enginesynth.cpp` calculates cylinder pressure, valve flow, and pressure waves in the intake and exhaust pipes, and
  what reaches a listener behind the car. Turbocharger, starter motor, limiter and exhaust pops are part of the model.
- `design.py` starts from one of three templates, which were tuned against measurements of recorded engines; the repository
  contains no recording. It scales the template to the engine, then runs the engine to find its idle, torque and
  loudness. All cars end at the same loudness.
- `control.py` fills in what the game does not report. Rows arrive about every 60 ms and contain speed, RPM, engine state and two
  keys, but no gear and no load. Gear changes, load and the throttle of an unlogged control are therefore **estimates**.
- `telemetry.cpp` only reads. It calls game timer, player, vehicle, speed, engine state and RPM natives of title 1.0.2.1.

## Evidence and limits

| Claim | Evidence |
| --- | --- |
| Synthesis, engine data, control layer, file checks | Offline, `tests/test_engine_sound.py`, in public CI on Windows and Linux |
| Silence in the pause menu | Offline, with made-up telemetry of a frozen game and of a game that goes on |
| Telemetry plugin life cycle and rows | Offline, **local only**: the `engine_telemetry` test with a synthetic host. Public CI cannot build it, because the native headers are external inputs |
| Generic telemetry plugin and this player in the game | **Not tested** |
| Linux | Synthesis and tests run in public CI. Playback needs Windows |

- The telemetry logs the keys W, S and Space. A gamepad or remapped key is not seen, and the load is estimated from acceleration.
- The RPM scale of a donor is learned while driving, so the first pull to the limiter can be pitched too low or too high.
- Only the car driven by the local player is heard, always from behind and without surroundings.
- The sound is a plausible engine of the described type. It is not a copy of a particular car.
