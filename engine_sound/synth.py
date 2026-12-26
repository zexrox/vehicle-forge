"""Python side of native/enginesynth.cpp. One Engine is one running engine, rendered in blocks of 10 ms."""
import ctypes as c
import os
from pathlib import Path
import sys

import numpy as np

from .parameters import AFTER_FIRING, AFTER_MODES, BEFORE_FIRING, BLOCK_MODES, DEFAULTS, MAX_CYLINDERS, MAX_MODES

ROOT = Path(__file__).resolve().parents[1]
RATE, BLOCK = 48000, 480
LIBRARY = "enginesynth.dll" if sys.platform == "win32" else "libenginesynth.so"


class Params(c.Structure):
    _fields_ = ([("cylinders", c.c_double)] + [(k, c.c_double) for k in BEFORE_FIRING]
                + [("fire_deg", c.c_double * MAX_CYLINDERS), ("bank", c.c_double * MAX_CYLINDERS)]
                + [(k, c.c_double) for k in AFTER_FIRING]
                + [(k, c.c_double * MAX_MODES) for k in ("mode_hz", "mode_q", "mode_gain")]
                + [(k, c.c_double) for k in AFTER_MODES] + [("red", c.c_double)])


class Input(c.Structure):
    _fields_ = [(k, c.c_double) for k in ("rpm0 rpm1 throttle fuel spark starter interior lx ly lz yaw hit "
                                          "ground wall wall_gain reverb").split()]


def library_path():
    """The library built by CMake. VEHICLE_FORGE_ENGINESYNTH names another one."""
    chosen = os.environ.get("VEHICLE_FORGE_ENGINESYNTH")
    places = [Path(chosen)] if chosen else [ROOT / "build/runtime" / part / LIBRARY for part in ("Release", "")]
    for path in places:
        if path.is_file():
            return path
    raise FileNotFoundError("Build the engine_synth target first, see docs/ENGINE_SOUND.md")


_library = None


def library():
    global _library
    if _library is None:
        lib = c.CDLL(str(library_path()))
        lib.ess_create.restype = c.c_void_p
        lib.ess_create.argtypes = [c.POINTER(Params), c.c_int]
        for name, extra in (("ess_destroy", []), ("ess_reset", []), ("ess_configure", [c.POINTER(Params)]),
                            ("ess_meters", [c.c_void_p]), ("ess_warm", [c.c_double, c.c_double]),
                            ("ess_render", [c.POINTER(Input), c.c_int, c.c_void_p, c.c_void_p])):
            function = getattr(lib, name)
            function.argtypes, function.restype = [c.c_void_p] + extra, None
        if (lib.ess_sizes(0), lib.ess_sizes(1)) != (c.sizeof(Params), c.sizeof(Input)):
            raise RuntimeError("The synthesis library belongs to another version, rebuild engine_synth")
        _library = lib
    return _library


def check_physics(values):
    unknown = set(values) - set(DEFAULTS)
    if unknown:
        raise ValueError("Unknown physical parameters: " + ", ".join(sorted(unknown)))
    for name, value in values.items():
        _, low, high = DEFAULTS[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise ValueError(f"{name}: expected {low:g} to {high:g}")


def native_params(engine, physics):
    check_physics(physics)
    p, gaps, angle = Params(), engine["firing_intervals_deg"], 0.0
    p.cylinders, p.red = engine["cylinders"], engine["redline_rpm"]
    for i in range(engine["cylinders"]):
        p.fire_deg[i], p.bank[i] = angle, engine["banks"][i]
        angle += gaps[i % len(gaps)]
    for name, (default, _, _) in DEFAULTS.items():
        setattr(p, name, float(physics.get(name, default)))
    for i in range(MAX_MODES):
        p.mode_hz[i], p.mode_q[i], p.mode_gain[i] = BLOCK_MODES[i] if i < len(BLOCK_MODES) else (1000, 10, 0)
    return p


class Engine:
    def __init__(self, sound):
        self.sound, self.lib, self.changes = sound, library(), {}
        params = native_params(sound["engine"], sound["physics"])
        self.handle = self.lib.ess_create(c.byref(params), c.sizeof(Params))
        if not self.handle:
            raise RuntimeError("The synthesis library refused the engine")
        self.reset()

    def __del__(self):
        if getattr(self, "handle", None):
            self.lib.ess_destroy(self.handle)
            self.handle = None

    def set(self, **changes):
        """Change physical parameters while the engine runs."""
        params = native_params(self.sound["engine"], {**self.sound["physics"], **self.changes, **changes})
        self.changes.update(changes)
        self.lib.ess_configure(self.handle, c.byref(params))

    def reset(self):
        self.lib.ess_reset(self.handle)
        self.rpm, self.quiet, self.overrun, self.state = 0.0, 9.0, 0.0, {}

    def warm(self, heat, load):
        """Start from a warm engine, so a measurement does not wait for the pipes to heat up."""
        self.lib.ess_warm(self.handle, heat, load)

    def step(self, rpm, throttle, on, *, cut=0.0, starter=False, knock=0.0, interior=False):
        """Render one block. cut: ignition cut of a gear change or the limiter, 0 to 1. Returns (480, 2) samples."""
        before, self.rpm = self.rpm, float(np.clip(rpm, 0, self.sound["engine"]["redline_rpm"] * 1.05))
        throttle = float(np.clip(throttle, 0, 1)) * (1 - 0.75 * cut)
        # The injection stops shortly after the throttle closes and returns before the idle.
        limit = self.sound["physics"].get("overrun_cut_rpm", DEFAULTS["overrun_cut_rpm"][0])
        self.overrun = self.overrun + BLOCK / RATE if on and throttle < 0.03 and self.rpm > limit else 0.0
        fuel = 1.0 if on and self.overrun < 0.12 else 0.0
        self.quiet = 0.0 if on or starter or self.rpm > 60 else self.quiet + BLOCK / RATE
        if self.quiet > 0.5:
            return np.zeros((BLOCK, 2))
        x, y, z, yaw = self.sound["listener"]
        q = Input(before, self.rpm, throttle if on or starter else 0.0, fuel, 1.0 - cut, float(starter), float(interior),
                  x, y, z, np.radians(-yaw), knock, 0.8, 0.0, 0.0, 0.0)
        out, meters = np.empty((BLOCK, 2), "f4"), (c.c_double * 9)()
        self.lib.ess_render(self.handle, c.byref(q), BLOCK, out.ctypes.data, None)
        self.lib.ess_meters(self.handle, meters)
        self.state = dict(load=meters[4], torque=meters[6], boost=meters[8])
        return out.astype(float)
