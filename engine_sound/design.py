"""Engine data -> sound file. The nearest template lends its exhaust and noise; cylinders, gas exchange, torque, idle and
loudness follow from the numbers and are then found by running the engine."""
import json
import math
from pathlib import Path
import re

import mmh3
import numpy as np

from .parameters import DEFAULTS
from .synth import BLOCK, RATE, Engine, check_physics

SCHEMA = "vehicle-forge.engine-sound/1"
TEMPLATES = Path(__file__).with_name("templates")
# LUFS: idle, pull at 60 % and 97 % of the red line, overrun at half speed, overrun just after a lift at the top.
LEVELS = dict(idle=-25.0, pull=-14.5, top=-13.0, overrun=-21.5, lift=-19.0)
# (cylinders, layout) -> firing order, crank intervals, exhaust bank of every power stroke
LAYOUTS = {
    (3, "inline"): ([1, 3, 2], [240], [0] * 3),
    (4, "inline"): ([1, 3, 4, 2], [180], [0] * 4),
    (5, "inline"): ([1, 2, 4, 5, 3], [144], [0] * 5),
    (6, "inline"): ([1, 5, 3, 6, 2, 4], [120], [0, 1] * 3),
    (4, "flat"): ([1, 3, 2, 4], [180], [0] * 4),
    (6, "flat"): ([1, 6, 2, 4, 3, 5], [120], [0, 1] * 3),
    (6, "v"): ([1, 4, 2, 5, 3, 6], [120], [0, 1] * 3),
    (8, "v"): ([1, 5, 4, 2, 6, 3, 7, 8], [90], [0, 1, 0, 0, 1, 0, 1, 1]),
    (8, "v-flat-plane"): ([1, 5, 3, 7, 4, 8, 2, 6], [90], [0, 1] * 4),
    (10, "v"): ([1, 6, 5, 10, 2, 7, 3, 8, 4, 9], [90, 54], [0, 1] * 5),
    (12, "v"): ([1, 7, 5, 11, 3, 9, 6, 12, 2, 8, 4, 10], [60], [0, 1] * 6),
}
# Where intake, engine and tail pipes sit: metres from the middle of the car, y forward
POSITIONS = {
    "front": dict(tail_x=0.55, tail_y=-2.35, intake_y=1.9, engine_y=1.4),
    "mid": dict(tail_x=0.45, tail_y=-2.2, intake_y=-0.7, engine_y=-1.0),
    "rear": dict(tail_x=0.35, tail_y=-2.2, intake_y=-1.7, engine_y=-1.9),
}
# muffler factor, muffler offset in dB, brightness, afterfire
EXHAUSTS = {"road": (1.5, 1.0, 0.8, 0.1), "sport": (1.0, 0.0, 1.0, 0.5), "race": (0.35, 0.0, 1.25, 1.0)}
NUMBERS = dict(displacement_l=(0.6, 9), redline_rpm=(4000, 10500), idle_rpm=(450, 1600), torque_nm=(50, 1600), boost_bar=(0.1, 2.8))
FIELDS = {"cylinders", "layout", "aspiration", "engine_position", "exhaust", *NUMBERS}
# Parts of a sound file that never come from the engine data: they are borrowed from the template or follow from the red line.
ASSUMED = ("transmission", "limiter", "start", "rpm_map")
SECTIONS = dict(
    transmission=dict(shift_ms=(20, 1000), cut=(0, 1), downshift_blip=(0, 1), blip_ms=(10, 1000), final_drive=(1, 10), wheel_radius_m=(0.15, 0.7)),
    limiter=dict(hz=(1, 60), depth=(0, 1), drop_rpm=(0, 1000)),
    start=dict(crank_rpm=(80, 600), flare_rpm=(500, 4000), flare_s=(0.1, 10), catch_s=(0.05, 1)))
LISTENER = ((-20, 20), (-30, 30), (0, 10), (-360, 360))         # metres right, forward and up from the middle of the car, degrees


def read_engine(data):
    """Check the engine block of a project or request. Returns the complete description and a list of what was estimated."""
    if not isinstance(data, dict):
        raise ValueError("Engine data must be an object")
    unknown = set(data) - FIELDS
    if unknown:
        raise ValueError("Unknown engine fields: " + ", ".join(sorted(unknown)))
    values = {}
    for name, (low, high) in NUMBERS.items():
        value = data.get(name)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise ValueError(f"engine.{name}: expected a number from {low:g} to {high:g}")
        values[name] = float(value)
    for name in ("cylinders", "displacement_l", "redline_rpm"):
        if data.get(name) is None:
            raise ValueError(f"engine.{name} is required")
    cylinders = data["cylinders"]
    layout = data.get("layout")
    if layout is None:
        layout = "inline" if cylinders in (3, 4, 5, 6) else "v"
    if type(cylinders) is not int or not isinstance(layout, str) or (cylinders, layout) not in LAYOUTS:
        raise ValueError("Unsupported engine layout; available: " + ", ".join(f"{kind} {count}" for count, kind in LAYOUTS))
    choices = dict(aspiration=("naturally_aspirated", "turbocharged"), engine_position=tuple(POSITIONS), exhaust=tuple(EXHAUSTS))
    for name, allowed in choices.items():
        values[name] = allowed[0] if data.get(name) is None else data[name]
        if values[name] not in allowed:
            raise ValueError(f"engine.{name}: expected one of " + ", ".join(allowed))
    turbo, litres, red = values["aspiration"] == "turbocharged", values["displacement_l"], values["redline_rpm"]
    if values.get("boost_bar") and not turbo:
        raise ValueError("engine.boost_bar needs a turbocharged engine")
    estimated = [name for name in ("layout", "aspiration", "engine_position", "exhaust", "torque_nm", "idle_rpm") if data.get(name) is None]
    if turbo and data.get("boost_bar") is None:
        estimated.append("boost_bar")
    values.setdefault("torque_nm", litres * (150 if turbo else 105))
    values.setdefault("idle_rpm", float(np.clip(1150 - 45 * cylinders + 0.03 * (red - 6500), 620, 1050)))
    if turbo:
        values.setdefault("boost_bar", float(np.clip(values["torque_nm"] / litres / 108 - 1, 0.3, 1.9)))
    return dict(values, cylinders=cylinders, layout=layout), estimated


def limited(name, value):
    return float(min(max(value, DEFAULTS[name][1]), DEFAULTS[name][2]))


def draft(model, data):
    """A complete sound that has not been run yet."""
    engine, estimated = read_engine(data)
    count, red, turbo = engine["cylinders"], engine["redline_rpm"], engine.get("boost_bar", 0.0)
    kind = "flat6" if engine["layout"] == "flat" else "v8_turbo" if count == 8 and engine["layout"] == "v" or turbo and count >= 6 else "v10"
    base = json.loads((TEMPLATES / f"{kind}.json").read_text("utf-8"))
    source, q = base["engine"], {**{name: value[0] for name, value in DEFAULTS.items()}, **base["physics"]}
    order, gaps, banks = LAYOUTS[count, engine["layout"]]
    # Fast engines have a wide bore and a short stroke.
    volume = engine["displacement_l"] / count * 1e-3
    ratio = float(np.interp(red, (5500, 7000, 9000), (0.90, 1.05, 1.24)))
    bore = (4 * volume * ratio / math.pi) ** (1 / 3)
    scale, stroke = bore / q["bore"], bore / ratio
    compression = np.interp(turbo, (0.1, 1.5), (10.8, 9.8)) if turbo else np.interp(red, (6000, 9000), (10.8, 13.0))
    flow = volume * red / (source["displacement_l"] / source["cylinders"] * 1e-3 * source["redline_rpm"])
    q.update(bore=bore, stroke=stroke, rod=1.65 * stroke, compression=float(compression))
    for name in ("d_in", "d_ex"):
        q[name] *= scale
    for name in ("header_d", "runner_d"):
        q[name] *= math.sqrt(flow)
    for name in ("mid_d", "tail_d"):
        q[name] *= math.sqrt(flow * count / source["cylinders"])
    q["throttle_d"] *= math.sqrt(flow * (1 if base["individual_throttles"] else count / source["cylinders"]))
    q["header_len"] *= source["redline_rpm"] / red
    q["inertia"] = float(np.clip(q["inertia"] * engine["displacement_l"] / source["displacement_l"], 0.06, 0.5))
    if len(set(banks)) == 1:
        q.update(cross=0.0, bank_diff=0.01)
    q["turbo"] = turbo
    if turbo:
        forced = json.loads((TEMPLATES / "v8_turbo.json").read_text("utf-8"))["physics"]
        q.update({name: forced[name] for name in ("turbo_lag", "turbine_db", "turbine_hz", "whoosh", "whistle", "dump")})
        q["turbo_hz"] = 9000 * math.sqrt(2 / (engine["displacement_l"] / (2 if count >= 6 else 1)))
        q.update(burn_eff=0.86, gain_intake=min(q["gain_intake"], 0.45))
    muffler, offset, bright, afterfire = EXHAUSTS[engine["exhaust"]]
    q["muf_absorb_db"] = min(q["muf_absorb_db"], 6.0) * muffler + offset
    q["presence"] *= bright
    q["pops"] = afterfire
    q.update(POSITIONS[engine["engine_position"]])
    idle = engine["idle_rpm"]
    return dict(
        schema=SCHEMA, model=model, model_hash="%016x" % mmh3.hash64(model.encode(), signed=False)[0], estimated=[*estimated, *ASSUMED],
        engine=dict(engine, firing_order=order, firing_intervals_deg=gaps, banks=banks),
        transmission=base["transmission"], limiter=base["limiter"], listener=[0.6, -7.0, 1.7, -3.0],
        start=dict(crank_rpm=round(float(np.interp(count, (3, 8, 12), (270, 220, 200)))), flare_rpm=round(idle + 550), flare_s=1.8, catch_s=0.21),
        # RPM the game reports -> RPM of this engine. The scale of a donor is unknown until it has been driven, see control.Rpm.
        rpm_map=[[300, 300], [950, round(idle)], [7200, round(red)]],
        physics={name: limited(name, value) for name, value in q.items()})


def loudness(samples):
    """Gated ITU-R BS.1770 loudness, LUFS."""
    window, hop = 19200, 4800
    if len(samples) < window:
        samples = np.pad(samples, ((0, window - len(samples)), (0, 0)))
    z = np.exp(-2j * np.pi * np.fft.rfftfreq(window))
    shelf = (1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z * z) / (1 - 1.69065929318241 * z + 0.73248077421585 * z * z)
    high = (1 - 2 * z + z * z) / (1 - 1.99004745483398 * z + 0.99007225036621 * z * z)
    weight = abs(shelf * high)[:, None] ** 2
    power = []
    for i in range(0, len(samples) - window + 1, hop):
        bins = abs(np.fft.rfft(samples[i:i + window], axis=0)) ** 2 * weight
        power.append((2 * bins.sum() - bins[0].sum() - bins[-1].sum()) / window ** 2)
    power = np.array(power) + 1e-12
    level = -0.691 + 10 * np.log10(power)
    keep = level > -70
    if not keep.any():
        return -70.0
    keep &= level > -10.691 + 10 * np.log10(power[keep].mean())
    return float(-0.691 + 10 * np.log10(power[keep].mean()))


def hold(engine, rpm, throttle, blocks=110, skip=50):
    engine.reset()
    engine.warm(0.9 if throttle else 0.5, max(throttle, 0.25))
    return np.concatenate([engine.step(rpm, throttle, True) for _ in range(blocks)][skip:])


def find_idle(engine, q):
    """The throttle leak at which the engine just carries its own friction."""
    spec = engine.sound["engine"]
    low, high = 0.0008, 0.08
    for _ in range(9):
        middle = math.sqrt(low * high)
        engine.set(idle_area=middle)
        engine.reset()
        torque = []
        for i in range(200):
            engine.step(spec["idle_rpm"], 0, True)
            if i > 130:
                torque.append(engine.state["torque"])
        low, high = (low, middle) if np.mean(torque) > 9 * spec["displacement_l"] else (middle, high)
    q["idle_area"] = middle


def find_torque(engine, q):
    """Boost or combustion efficiency for the stated torque."""
    name = "turbo" if q["turbo"] else "burn_eff"
    for _ in range(6):
        ratio = 1 / max(torque_ratio(engine), 1e-3)
        if abs(ratio - 1) < 0.03:
            break
        q[name] = limited(name, (1 + q["turbo"]) * ratio - 1 if q["turbo"] else q["burn_eff"] * ratio)
        engine.set(**{name: q[name]})


def even_out(engine, q, tries=44):
    """Pipe lengths borrowed from another engine can leave a hole in the rev range. Move them until loudness rises evenly."""
    names = ("header_len", "mid_len", "pipe_len", "muf_len", "tail_len")
    red, speeds, random = engine.sound["engine"]["redline_rpm"], np.linspace(0.3, 1, 8), np.random.default_rng(1)
    first = {name: q[name] for name in names}

    def cost(pipes):
        engine.set(**pipes)
        level = np.array([loudness(hold(engine, f * red, 1.0, 62, 22)) for f in speeds])
        slope, start = np.polyfit(speeds, level, 1)
        return abs(level - start - slope * speeds).max() + max(0, 2 - slope) + max(0, -np.diff(level).min() - 1.5)
    best, kept = cost(first), first
    for i in range(tries):
        if best < 2.5:
            break
        wide = i < tries // 2
        pipes = {name: limited(name, (first if wide else kept)[name] * math.exp(random.uniform(-1, 1) * (0.45 if wide else 0.15))) for name in names}
        value = cost(pipes)
        if value < best:
            best, kept = value, pipes
    q.update(kept)
    engine.set(**kept)


def find_loudness(engine, q):
    """Give every car the same loudness, so none drowns another."""
    spec = engine.sound["engine"]
    red, points = spec["redline_rpm"], dict(idle=(0, 0), pull=(0.6, 1), top=(0.97, 1), overrun=(0.5, 0), lift=(0.95, 0))
    for _ in range(8):
        now = {k: loudness(hold(engine, f * red or spec["idle_rpm"], t)) for k, (f, t) in points.items()}
        if max(abs(now[k] - LEVELS[k]) for k in LEVELS) < 0.7:
            break
        fall = (LEVELS["overrun"] - LEVELS["lift"]) - (now["overrun"] - now["lift"])
        change = dict(
            gain_all=q["gain_all"] * 10 ** ((LEVELS["pull"] - now["pull"]) / 20),
            rise_db=q["rise_db"] + 0.8 * ((LEVELS["top"] - LEVELS["pull"]) - (now["top"] - now["pull"])) / (0.37 * red / 1000),
            compress=q["compress"] * np.clip((LEVELS["pull"] - LEVELS["idle"]) / max(now["pull"] - now["idle"], 1), 0.6, 1.6) ** 0.8,
            overrun_db=q["overrun_db"] + (LEVELS["lift"] - LEVELS["top"]) - (now["lift"] - now["top"]) - 0.1 * fall,
            overrun_even=q["overrun_even"] + fall / 0.45)
        q.update({name: limited(name, value) for name, value in change.items()})
        engine.set(**{name: q[name] for name in change})
    return now


def torque_ratio(engine):
    """Gas torque at full throttle against the wanted value, 10 % above the stated torque: the difference is friction and pumps."""
    spec = engine.sound["engine"]
    hold(engine, (0.55 if spec["aspiration"] == "turbocharged" else 0.72) * spec["redline_rpm"], 1.0, 120)
    return engine.state["torque"] / (1.1 * spec["torque_nm"])


def inspect(sound):
    """Reasons why a sound must not be used. An empty list means that it passed."""
    engine, spec, reasons, last = Engine(sound), sound["engine"], [], None
    ratio = torque_ratio(engine)
    if not 0.87 < ratio < 1.15:
        reasons.append(f"the model reaches {ratio * spec['torque_nm']:.0f} Nm, not {spec['torque_nm']:.0f} Nm, with this displacement and red line")
    for part in (0.3, 0.5, 0.7, 0.85, 1.0):
        rpm = part * spec["redline_rpm"]
        samples = hold(engine, rpm, 1.0, 90, 25)
        level, peak = loudness(samples), abs(samples).max()
        if not np.isfinite(samples).all() or peak > 0.95:
            reasons.append(f"{rpm:.0f} rpm: peak {peak:.2f}")
        if last is not None and level < last - 5:
            reasons.append(f"{rpm:.0f} rpm: {last - level:.0f} dB quieter than below it")
        last = level
    idle, pull = loudness(hold(engine, spec["idle_rpm"], 0)), loudness(hold(engine, 0.6 * spec["redline_rpm"], 1.0))
    if pull - idle < 6 or abs(pull - LEVELS["pull"]) > 3:
        reasons.append(f"idle {idle:.0f} and pull {pull:.0f} LUFS")
    return reasons


def create(model, data):
    """Engine data -> checked sound. Raises ValueError when no usable sound comes out. Takes about a minute."""
    sound = draft(model, data)
    engine, q = Engine(sound), sound["physics"]
    find_idle(engine, q)
    find_torque(engine, q)
    even_out(engine, q)
    find_torque(engine, q)              # other pipe lengths, other torque
    find_idle(engine, q)
    levels = find_loudness(engine, q)
    sound["physics"] = {name: float(f"{value:.5g}") for name, value in q.items()}
    sound["levels_lufs"] = {name: round(value, 1) for name, value in levels.items()}
    check(sound)
    reasons = inspect(sound)            # the finished sound, with the rounded numbers of the file
    if reasons:
        raise ValueError("The sound did not pass its check: " + "; ".join(reasons))
    return sound


def in_range(value, low, high):
    return type(value) in (int, float) and low <= value <= high         # also false for nan and infinity


def check_numbers(name, values, ranges):
    if not isinstance(values, dict) or set(values) != set(ranges):
        raise ValueError(f"{name}: expected exactly the fields " + ", ".join(sorted(ranges)))
    for key, (low, high) in ranges.items():
        if not in_range(values[key], low, high):
            raise ValueError(f"{name}.{key}: expected a number from {low:g} to {high:g}")


def check(sound):
    """Raise ValueError unless every value is present, of the right type and inside its physical range."""
    if not isinstance(sound, dict) or sound.get("schema") != SCHEMA:
        raise ValueError("not an engine sound of this version")
    needed = {"schema", "model", "model_hash", "engine", "physics", "listener", "rpm_map", *SECTIONS}
    if needed - set(sound) or set(sound) - needed - {"estimated", "levels_lufs"}:
        raise ValueError("missing or unknown sections: " + ", ".join(sorted(needed ^ (set(sound) - {"estimated", "levels_lufs"}))))
    model, engine = sound["model"], sound["engine"]
    if not isinstance(model, str) or not re.fullmatch("[a-z][a-z0-9_]{1,47}", model):
        raise ValueError("model: expected a vehicle ID")
    if sound["model_hash"] != "%016x" % mmh3.hash64(model.encode(), signed=False)[0]:
        raise ValueError("model_hash: does not belong to the model")
    if not isinstance(engine, dict):
        raise ValueError("engine: expected an object")
    turbo = engine.get("aspiration") == "turbocharged"
    fields = (FIELDS if turbo else FIELDS - {"boost_bar"}) | {"firing_order", "firing_intervals_deg", "banks"}
    if set(engine) != fields or None in engine.values():
        raise ValueError("engine: expected exactly the fields " + ", ".join(sorted(fields)))
    read_engine({name: engine[name] for name in FIELDS & fields})
    if [engine[name] for name in ("firing_order", "firing_intervals_deg", "banks")] != list(LAYOUTS[engine["cylinders"], engine["layout"]]):
        raise ValueError("engine: firing order, intervals or banks do not belong to this layout")
    check_numbers("physics", sound["physics"], {name: (low, high) for name, (_, low, high) in DEFAULTS.items()})
    if (sound["physics"]["turbo"] > 0) != turbo:
        raise ValueError("physics.turbo: does not agree with engine.aspiration")
    transmission = sound["transmission"]
    if not isinstance(transmission, dict) or "gears" not in transmission:
        raise ValueError("transmission.gears: required")
    gears = transmission["gears"]
    if not isinstance(gears, list) or not 1 <= len(gears) <= 12 or not all(in_range(ratio, 0.2, 8) for ratio in gears):
        raise ValueError("transmission.gears: expected 1 to 12 ratios from 0.2 to 8")
    if any(after >= before for before, after in zip(gears, gears[1:])):
        raise ValueError("transmission.gears: every ratio must be smaller than the one before")
    check_numbers("transmission", {name: value for name, value in transmission.items() if name != "gears"}, SECTIONS["transmission"])
    check_numbers("limiter", sound["limiter"], SECTIONS["limiter"])
    check_numbers("start", sound["start"], SECTIONS["start"])
    listener, points = sound["listener"], sound["rpm_map"]
    if not isinstance(listener, list) or len(listener) != 4 or not all(in_range(v, *limits) for v, limits in zip(listener, LISTENER)):
        raise ValueError("listener: expected x, y, z in metres and an angle in degrees")
    if (not isinstance(points, list) or len(points) != 3
            or not all(isinstance(point, list) and len(point) == 2 and all(in_range(v, 0, 20000) for v in point) for point in points)
            or any(after[0] <= before[0] or after[1] <= before[1] for before, after in zip(points, points[1:]))):
        raise ValueError("rpm_map: expected three rising pairs of game RPM and engine RPM")


def load(path):
    """Read a sound file. Nothing reaches native code or the player unless every value passed its check."""
    path = Path(path)
    try:
        sound = json.loads(path.read_text("utf-8"))
        check(sound)
    except ValueError as error:                     # also broken JSON and broken UTF-8
        raise ValueError(f"{path.name}: {error}") from None
    return sound
