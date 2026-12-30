from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from typing import Optional
import math


@dataclass
class RoomParams:
    a_pool: float = 0.020
    b_heat: float = 3.0
    b_cool: float = 2.5
    n_updates: int = 0
    n_loss: int = 0
    n_heat: int = 0
    n_cool: int = 0
    offset: float = 0.0  # room temp minus thermostat reading
    n_offset: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "RoomParams":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class RoomSample:
    ts: float
    t_in: float
    t_out: Optional[float]
    action: str


def _update(p: RoomParams, attr: str, count: str, obs: float, alpha: float) -> bool:
    """Blend an observation into one coefficient; False if it is an outlier."""
    val, n = getattr(p, attr), getattr(p, count)
    if n >= 5 and not val / 3.0 <= obs <= val * 3.0:
        return False
    a = max(alpha, 1.0 / (n + 2))  # learn fast at first; default counts as one sample
    setattr(p, attr, (1.0 - a) * val + a * obs)
    setattr(p, count, n + 1)
    return True


class RunLearner:
    """Learn from whole heating, cooling and idle runs, not single sensor steps."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.first = self.last = None

    def add(self, p: RoomParams, cur: RoomSample) -> bool:
        """Add a sample; True if a finished run updated a coefficient."""
        if self.first is None:
            self.first = self.last = cur
            return False
        same = cur.action == self.first.action
        if same and cur.ts - self.first.ts < 12 * 3600:
            self.last = cur
            return False
        learned = _learn_run(p, self.first, self.last if not same else cur)
        self.first = self.last = cur
        return learned


def _learn_run(p: RoomParams, first: RoomSample, last: RoomSample) -> bool:
    hours = (last.ts - first.ts) / 3600.0
    if hours <= 0 or first.t_out is None or last.t_out is None:
        return False
    change = last.t_in - first.t_in
    drive = (first.t_in + last.t_in - first.t_out - last.t_out) / 2.0
    action, learned = first.action, False
    if action == "idle" and hours >= 1 and change <= -0.45 and drive > 1:
        obs = -change / hours / drive
        if 0.001 < obs < 0.15:
            learned = _update(p, "a_pool", "n_loss", obs, 0.2)
    elif action == "heating" and hours >= 1 / 3 and change >= 0.95:
        obs = change / hours + p.a_pool * max(0.0, drive)
        if 0.3 < obs < 15:
            learned = _update(p, "b_heat", "n_heat", obs, 0.2)
    elif action == "cooling" and hours >= 1 / 3 and change <= -0.95:
        obs = -change / hours + p.a_pool * max(0.0, -drive)
        if 0.3 < obs < 15:
            learned = _update(p, "b_cool", "n_cool", obs, 0.2)
    if learned:
        p.n_updates += 1
    return learned


def current_rates(p: RoomParams, t_in: float, t_out: Optional[float],
                  action: str) -> dict:
    drive = 0.0 if t_out is None else (t_in - t_out)
    heat_loss = max(0.0, p.a_pool * drive) if drive > 0 else 0.0
    cool_loss = max(0.0, p.a_pool * -drive) if drive < 0 else 0.0

    # Raw injected/removed power, independent of T_in/T_out.
    heat_gain = p.b_heat if action == "heating" else 0.0
    cool_gain = p.b_cool if action == "cooling" else 0.0

    if action == "heating":
        net = p.b_heat - heat_loss
    elif action == "cooling":
        net = -p.b_cool + cool_loss
    else:
        net = -heat_loss + cool_loss

    return {
        "heat_loss_rate": heat_loss,
        "heat_gain_rate": heat_gain,
        "cool_loss_rate": cool_loss,
        "cool_gain_rate": cool_gain,
        "net_rate": net,
    }


def _idle_temp(t0: float, t_out: float, a_pool: float, hours: float) -> float:
    """Temperature after `hours` with no heating/cooling."""
    if hours <= 0:
        return t0
    decay = math.exp(-a_pool * hours)
    return t_out + (t0 - t_out) * decay


def _heating_temp(t0: float, t_out: float, a_pool: float, b_heat: float,
                  target: float, hours: float) -> float:
    """Temperature after `hours` with heating active, clamped at target."""
    if hours <= 0:
        return t0
    if t0 >= target:
        return _idle_temp(t0, t_out, a_pool, hours)

    drive = max(0.0, t0 - t_out)
    heat_loss = a_pool * drive
    net_heat = b_heat - heat_loss

    if net_heat <= 0.05:
        return _idle_temp(t0, t_out, a_pool, hours)

    hours_to_target = (target - t0) / net_heat
    if hours_to_target >= hours:
        # Won't reach target within the window; use exponential warming
        return t_out + (t0 - t_out) * math.exp(-a_pool * hours) \
            + (b_heat / a_pool) * (1.0 - math.exp(-a_pool * hours))

    # Reaches target, then holds there (thermostat satisfies)
    return target


def _cooling_temp(t0: float, t_out: float, a_pool: float, b_cool: float,
                  target: float, hours: float) -> float:
    """Temperature after `hours` with cooling active, clamped at target."""
    if hours <= 0:
        return t0
    if t0 <= target:
        return _idle_temp(t0, t_out, a_pool, hours)
    if t_out >= t0:
        return _idle_temp(t0, t_out, a_pool, hours)

    net_cool = b_cool - a_pool * (t_out - t0)  # positive means cooling
    if net_cool <= 0.05:
        return _idle_temp(t0, t_out, a_pool, hours)

    hours_to_target = (t0 - target) / net_cool
    if hours_to_target >= hours:
        return t_out + (t0 - t_out) * math.exp(-a_pool * hours) \
            - (b_cool / a_pool) * (1.0 - math.exp(-a_pool * hours))

    return target


def plan(p: RoomParams, t_in: float, t_out: Optional[float], action: str,
         target: float, target_dt: datetime, now: datetime) -> dict:
    mins_to_target = max(0.0, (target_dt - now).total_seconds() / 60.0)
    hours_to_target = mins_to_target / 60.0
    t_out_use = t_out if t_out is not None else t_in

    # 1. Piecewise predicted temperature at target time
    if action == "heating":
        predicted = _heating_temp(t_in, t_out_use, p.a_pool, p.b_heat,
                                  target, hours_to_target)
    elif action == "cooling":
        predicted = _cooling_temp(t_in, t_out_use, p.a_pool, p.b_cool,
                                  target, hours_to_target)
    else:
        predicted = _idle_temp(t_in, t_out_use, p.a_pool, hours_to_target)

    # 2. Minutes to reach target if heating starts now
    t_eq = t_out_use + p.b_heat / p.a_pool  # hottest the heater can reach
    if target <= t_in:
        mins_to_reach = 0
    elif t_out is None or t_eq <= target:
        mins_to_reach = -1
    else:
        hours = math.log((t_eq - t_in) / (t_eq - target)) / p.a_pool
        mins_to_reach = int(round(hours * 60))

    # 3. When to start: the room idles until then, heats afterwards
    status, delay = start_delay_hours(t_in, t_out_use, p.a_pool, p.b_heat,
                                      target, hours_to_target)
    recommended_start = None
    if delay is not None:
        recommended_start = (now + timedelta(hours=delay)).replace(
            second=0, microsecond=0)

    return {
        "predicted_temp_at_target": round(predicted, 2),
        "minutes_to_reach": mins_to_reach,
        "recommended_start": recommended_start,
        "start_status": status,
        "mins_to_target": round(mins_to_target),
    }


def start_delay_hours(t_in: float, t_out: float, a: float, b: float,
                      target: float, hours: float):
    """Return (status, hours from now until heating should start)."""
    if t_in >= target:
        return "at_target", None  # no start time while the room is warm enough
    if _idle_temp(t_in, t_out, a, hours) >= target:
        return "not_needed", None
    t_eq = t_out + b / a
    if t_eq <= target:
        return "unreachable", None
    x = (a / b) * ((t_in - t_out) + (t_eq - target) * math.exp(a * hours))
    if x < 1:
        return "too_late", None
    return "ok", math.log(x) / a


OFFSET_MIN_SAMPLES = 12


def update_offset(p: RoomParams, obs: float) -> bool:
    """Learn how far the room sits from the thermostat reading."""
    if abs(obs) > 8.0:
        return False
    a = max(0.05, 1.0 / (p.n_offset + 1))
    p.offset = (1.0 - a) * p.offset + a * obs
    p.n_offset += 1
    return True


def suggest_setpoint(rooms, max_boost: float, max_setpoint: float):
    """rooms: (name, target, offset, n_offset). Returns (setpoint, driving room)."""
    best, driver = None, None
    for name, target, offset, n in rooms:
        if n < OFFSET_MIN_SAMPLES:
            continue
        cap = min(target + max_boost, max_setpoint)
        need = min(max(target - offset, target - max_boost), cap)
        need = min(math.ceil(need * 2 - 1e-9) / 2, cap)  # next half degree
        if best is None or need > best:
            best, driver = need, name
    return best, driver


def predict_with_thermostat(p: RoomParams, t_in, t_out, setpoint, offset, hours):
    """Room temperature at target time if the thermostat stays where it is."""
    hold = setpoint + offset
    if t_in >= hold:
        return max(hold, _idle_temp(t_in, t_out, p.a_pool, hours))
    return _heating_temp(t_in, t_out, p.a_pool, p.b_heat, hold, hours)


class StartLatch:
    """Calculate the start time only during a setback, until it arrives."""

    def __init__(self) -> None:
        self._reset()

    def _reset(self) -> None:
        self.until = None  # target time of a latched run; None = not latched
        self.start = None
        self.status = None
        self.end = None  # the one target time this setback is for

    def update(self, result, action, t_in, target, setpoint, now):
        """Return (recommended_start, start_status); `result` comes from plan()."""
        if setpoint is None:
            return None, "no_setpoint"
        if setpoint >= target - 0.25:
            self._reset()  # not set back: ready for the next setback
            return None, "no_setback"
        if self.end is None:
            self.end = now + timedelta(minutes=result["mins_to_target"] + 1)
        if now >= self.end:
            return None, "waiting_for_setback"
        if self.until is not None:
            return self.start, self.status
        if t_in >= target:
            self.start = self.status = None
            return None, "at_target"
        if action != "heating":
            self.start = result["recommended_start"]
            self.status = result["start_status"]
        elif self.status is None:
            return None, "heating"
        # while the furnace holds the setback temperature, keep the last estimate
        due = self.start is not None and self.start - now <= timedelta(minutes=2)
        if due or self.status == "too_late":
            if due:  # keep it just ahead of now so a time trigger still fires
                self.start = (max(self.start, now) + timedelta(minutes=1)).replace(
                    second=0, microsecond=0)
                self.status = "started"
            self.until = self.end
        return self.start, self.status
