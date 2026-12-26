"""Telemetry rows -> engine inputs, one block of 10 ms at a time.

The game reports speed, the RPM of the donor and whether the engine runs, about every 60 ms. It reports no gear and no load,
so gear changes are inferred from the RPM and everything between two rows is filled in here."""
from collections import deque
from dataclasses import dataclass
import math

import numpy as np

from .synth import BLOCK, RATE

DT = BLOCK / RATE


@dataclass(frozen=True)
class Row:
    ms: int             # game time
    speed: float        # km/h
    rpm: float          # as the game reports it, 0 while the engine is off
    on: bool
    throttle: float     # 0 to 1
    brake: bool


class Upshift:
    """An RPM drop under power at an unchanged speed."""

    def __init__(self):
        self.rows, self.last = deque(), -10000

    def step(self, row):
        if not row.on or row.throttle < 0.3 or row.brake or row.speed < 22:
            self.rows.clear()
            return False
        while self.rows and not 0 <= row.ms - self.rows[0].ms <= 170:
            self.rows.popleft()
        found = row.ms - self.last >= 380 and any(
            old.rpm >= 2800 and row.speed >= old.speed - 1 and 0.48 * old.rpm <= row.rpm < old.rpm - max(410, 0.063 * old.rpm)
            for old in self.rows)
        if found:
            self.last = row.ms
            self.rows.clear()
        self.rows.append(row)
        return found


class Gearbox:
    """Keeps the engine coupled to the road on the overrun.

    With locked wheels the game lets the RPM fall to idle at 200 km/h. A real car goes down through its gears."""

    def __init__(self, sound):
        self.gearbox, self.engine = sound["transmission"], sound["engine"]
        self.ratio, self.own = None, False                      # RPM per km/h of the gear in use

    def step(self, seconds, row, rpm):
        if seconds <= 0 or row.speed < 14:
            self.ratio, self.own = None, False
            return rpm
        now = rpm / row.speed
        if row.throttle > 0.3 or self.ratio is None:
            self.ratio, self.own = now, False
            return rpm
        if self.own and rpm >= 0.92 * row.speed * self.ratio:
            self.own = False
        if not self.own:
            if now >= 0.84 * self.ratio:
                self.ratio = max(now, self.ratio * (1 - 0.12 * seconds))
                return rpm
            self.own = True
        gears, red, idle = self.gearbox["gears"], self.engine["redline_rpm"], self.engine["idle_rpm"]
        unit = self.gearbox["final_drive"] / (3.6 * 2 * math.pi * self.gearbox["wheel_radius_m"]) * 60
        if row.speed * self.ratio < idle + (0.42 if row.brake else 0.20) * (red - idle):
            gear = min(range(len(gears)), key=lambda i: abs(math.log(gears[i] * unit / self.ratio)))
            step = gears[gear - 1] / gears[gear] if gear else 1.0
            if row.speed * self.ratio * step < 0.9 * red:
                self.ratio *= step
        return max(idle, row.speed * self.ratio)


class Starter:
    """Cranking, first combustion and run-down to idle.

    The game reports a running engine only after its start animation, 1.0 to 1.4 s after the throttle key. So the starter has
    to turn from the key press, and the report is the moment the engine catches."""

    def __init__(self, sound):
        self.start, self.idle = sound["start"], sound["engine"]["idle_rpm"]
        self.pressed, self.cranking, self.since = None, 0.0, None

    def off(self, row):
        pedal = row.throttle > 0.04 or row.brake
        self.pressed = None if not pedal else row.ms if self.pressed is None else self.pressed
        self.since = None
        if self.pressed is None or row.speed >= 8 or not 150 <= row.ms - self.pressed < 1550:
            self.cranking = 0.0
        elif not self.cranking:
            self.cranking = DT

    def catch(self):
        self.since, self.pressed = 0.0, None

    def step(self, rpm, throttle):
        """Returns rpm, throttle, combustion, starter motor."""
        turning = self.start["crank_rpm"] * (1 - math.exp(-self.cranking / 0.05))
        if self.since is None:
            if self.cranking:
                self.cranking += DT
                return turning, 0.0, False, True
            return rpm, throttle, None, False
        t, catch, flare = self.since, self.start["catch_s"], self.start["flare_rpm"]
        self.since += DT
        if t < catch:
            k = t / catch
            rpm = turning + (max(flare, rpm) - turning) * k * k * (3 - 2 * k)
        else:
            rpm = max(rpm, self.idle + (flare - self.idle) * math.exp(-3 * (t - catch) / self.start["flare_s"]))
            if t > 3 * self.start["flare_s"] or rpm > 1.15 * flare:
                self.since, self.cranking = None, 0.0
        return rpm, max(throttle, 0.4 * max(0, 1 - t / 0.9)), True, bool(self.cranking) and t < 0.1


class Throttle:
    """The logged pedal if there is one, otherwise what the car does: it may be driven with a control that is not logged."""

    def __init__(self):
        self.last_pedal, self.acceleration, self.rising, self.pulling = -1e9, 0.0, None, False

    def step(self, row, seconds, change):
        if seconds > 0:
            self.acceleration += (change / seconds - self.acceleration) * (1 - math.exp(-seconds / 0.22))
        else:
            self.acceleration, self.rising, self.pulling = 0.0, None, False
        if row.throttle > 0.04:
            self.last_pedal, self.pulling, self.rising = row.ms, False, None
            return row.throttle
        if row.brake or row.ms - self.last_pedal < 1200:
            self.pulling, self.rising = False, None
            return 0.0
        self.rising = (row.ms if self.rising is None else self.rising) if self.acceleration > 0.5 else None
        if self.rising is not None and row.ms - self.rising >= 180:
            self.pulling = True
        elif self.acceleration < -0.35:
            self.pulling = False
        return min(1.0, 0.55 + max(0.0, self.acceleration) / 6) if self.pulling else 0.0


class RpmScale:
    """Donor RPM to engine RPM. Idle is learned from a standing car, the upper end can only grow."""

    def __init__(self, sound):
        self.points, self.standing = [list(point) for point in sound["rpm_map"]], 0.0

    def step(self, row, seconds, moved):
        self.standing = self.standing + seconds if row.speed < 1 and moved < 15 and 400 <= row.rpm <= 1600 else 0.0
        if self.standing > 0.8:
            self.points[1][0] = row.rpm
        self.points[2][0] = max(self.points[2][0], row.rpm)
        return float(np.interp(row.rpm, *zip(*self.points)))


class Control:
    def __init__(self, sound):
        self.sound = sound
        self.scale = RpmScale(sound)        # what was learned about the donor survives a pause
        self.reset()

    def reset(self):
        self.upshift, self.gearbox, self.starter, self.pedal = Upshift(), Gearbox(self.sound), Starter(self.sound), Throttle()
        self.row = self.rpm = None
        self.target = self.slope = self.age = self.velocity = self.throttle = self.wanted = 0.0
        self.cut = self.blip = self.limiter = self.time = self.knock = 0.0

    def observe(self, row):
        old, sound = self.row, self.sound
        if old and row.ms == old.ms:
            return
        near = old is not None and row.on and old.on and 0 < row.ms - old.ms <= 170
        seconds = (row.ms - old.ms) / 1000 if near else 0.0
        if row.on:
            rpm = self.scale.step(row, seconds, abs(row.rpm - old.rpm) if near else 1e9)
            pedal = self.pedal.step(row, seconds, (row.speed - old.speed) / 3.6 if near else 0.0)
            rpm = self.gearbox.step(seconds, Row(row.ms, row.speed, row.rpm, True, pedal, row.brake), rpm)
            if old is not None and not old.on and row.speed < 8:
                self.starter.catch()
        else:
            rpm = pedal = 0.0
            self.starter.off(row)
        if self.upshift.step(Row(row.ms, row.speed, row.rpm, row.on, pedal, row.brake)):
            self.cut, self.knock = 0.65 * sound["transmission"]["shift_ms"] / 1000, 0.4
        elif (near and pedal < 0.3 and rpm - self.target > max(250, 0.06 * self.target) and 15 < row.speed <= old.speed + 0.5
              and self.blip <= 0):
            self.blip = sound["transmission"].get("blip_ms", 130) / 1000
        self.slope = (rpm - self.target) / seconds if near else 0.0
        self.row, self.target, self.age, self.wanted = row, rpm, 0.0, 0.0 if row.brake else pedal

    def block(self):
        """Arguments of Engine.step for the next 10 ms."""
        row, engine, gearbox = self.row, self.sound["engine"], self.sound["transmission"]
        idle, red = engine["idle_rpm"], engine["redline_rpm"]
        self.time += DT
        if row.on:
            lead = float(np.clip(self.slope * (min(self.age, 0.07) + 0.05), -0.04 * self.target, 0.04 * self.target))
            aim = self.target + lead
            if self.rpm is None or self.rpm < 500:
                self.rpm, self.velocity = aim, 0.0
            stiffness = 1 / 0.028                               # critically damped, so the pitch has no steps
            for _ in range(2):
                self.velocity += DT / 2 * (stiffness ** 2 * (aim - self.rpm) - 2 * stiffness * self.velocity)
                self.rpm += DT / 2 * self.velocity
            if self.rpm > red:
                self.rpm, self.velocity = float(red), 0.0
        else:
            self.rpm = (self.rpm or 0.0) * math.exp(-DT / 0.30)
        self.age += DT
        wanted = self.wanted
        if row.speed < 3:
            # A pressed key proves nothing on a standing car: only an engine whose RPM moves is revved.
            still = self.target < 1.08 * idle and abs(self.slope) < 400 or self.slope < -500
            wanted = 0.0 if still else min(1.0, 0.12 + max(0.0, self.slope) / 9000)
        self.throttle += (wanted - self.throttle) * (1 - math.exp(-DT / (0.09 if wanted > self.throttle else 0.05)))
        throttle, cut, knock, self.knock = self.throttle, 0.0, self.knock, 0.0
        if self.cut > 0:
            cut, self.cut = gearbox["cut"], self.cut - DT
        if self.blip > 0:
            throttle, self.blip = max(throttle, gearbox["downshift_blip"]), self.blip - DT
        rpm, throttle, burning, motor = self.starter.step(self.rpm, throttle)
        on = row.on if burning is None else burning
        if on and throttle < 0.03 and abs(rpm / idle - 1) < 0.08:       # a real idle is never quite steady
            t = self.time
            rpm += 0.006 * idle * (math.sin(2.1 * t) + 0.7 * math.sin(5.3 * t + 1) + 0.5 * math.sin(9.7 * t + 2))
        # At speed the same ceiling only means top gear.
        if on and self.wanted > 0.3 and row.speed < 40 and row.rpm >= self.scale.points[2][0] - 5:
            limiter = self.sound["limiter"]
            phase = self.limiter * limiter["hz"] % 1
            self.limiter += DT
            cut = max(cut, limiter["depth"] if phase < 0.5 else 0.0)
            rpm -= limiter["drop_rpm"] * (2 * phase if phase < 0.5 else 2 - 2 * phase)
        else:
            self.limiter = 0.0
        return dict(rpm=rpm, throttle=throttle, on=on, cut=cut, starter=motor, knock=knock)
