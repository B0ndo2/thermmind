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


def _huber_update(val: float, obs: float, alpha: float,
                  max_rel: float = 3.0, max_abs: float = 0.5) -> float:
    if abs(obs - val) > max_rel * abs(val) + max_abs:
        return val
    return (1.0 - alpha) * val + alpha * obs


def learn(p: RoomParams, prev: RoomSample, cur: RoomSample, alpha: float) -> bool:
    """
    Update model coefficients from one interval.

    The action used is `cur.action`. The caller is responsible for passing a
    `prev` sample whose action matches `cur.action` (the coordinator keeps one
    accumulator per action).
    """
    dt_h = (cur.ts - prev.ts) / 3600.0
    if dt_h < 0.008:
        return False
    if abs(cur.t_in - prev.t_in) < 0.05:
        return False
    if cur.t_out is None:
        return False

    changed = False
    dT_dt = (cur.t_in - prev.t_in) / dt_h
    drive = cur.t_in - cur.t_out

    if cur.action == "idle" and abs(drive) > 1.0:
        obs = -dT_dt / drive
        if 0.001 < obs < 0.15:
            p.a_pool = _huber_update(p.a_pool, obs, alpha)
            changed = True

    elif cur.action == "heating" and dT_dt > 0.05:
        loss = p.a_pool * max(0.0, drive)
        obs = dT_dt + loss
        if 0.3 < obs < 15.0:
            p.b_heat = _huber_update(p.b_heat, obs, alpha)
            changed = True

    elif cur.action == "cooling" and dT_dt < -0.05:
        gain = p.a_pool * max(0.0, -drive)
        obs = -dT_dt + gain
        if 0.3 < obs < 15.0:
            p.b_cool = _huber_update(p.b_cool, obs, alpha)
            changed = True

    if changed:
        p.n_updates += 1
    return changed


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
    gap = target - t_in
    if gap <= 0:
        mins_to_reach = 0
    elif t_out is None:
        mins_to_reach = -1
    else:
        heat_loss = max(0.0, p.a_pool * (t_in - t_out))
        net_heat = p.b_heat - heat_loss
        if net_heat <= 0.05:
            mins_to_reach = -1
        else:
            mins_to_reach = int(round(gap / net_heat * 60))

    # 3. Recommended start time:
    #    - None when the room is already at/above target (no heating needed)
    #    - None when it is too late to reach target before target_dt
    #    - Otherwise target_dt minus the lead time required
    if mins_to_reach <= 0:
        recommended_start = None
    elif mins_to_reach >= mins_to_target:
        recommended_start = None
    else:
        recommended_start = target_dt - timedelta(minutes=mins_to_reach)

    return {
        "predicted_temp_at_target": round(predicted, 2),
        "minutes_to_reach": mins_to_reach,
        "recommended_start": recommended_start,
        "mins_to_target": round(mins_to_target),
    }