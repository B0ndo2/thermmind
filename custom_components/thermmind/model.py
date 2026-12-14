python3 - <<'PY'
from pathlib import Path
Path("/config/custom_components/thermmind/model.py").write_text('''from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from typing import Optional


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
    dt_h = (cur.ts - prev.ts) / 3600.0
    if not (0.008 <= dt_h <= 0.25):
        return False
    if prev.action != cur.action:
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
    heat_gain = max(0.0, p.b_heat - heat_loss) if action == "heating" else 0.0
    cool_gain = max(0.0, p.b_cool - cool_loss) if action == "cooling" else 0.0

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


def plan(p: RoomParams, t_in: float, t_out: Optional[float], action: str,
         target: float, target_dt: datetime, now: datetime) -> dict:
    mins_to_target = max(0.0, (target_dt - now).total_seconds() / 60.0)
    rates = current_rates(p, t_in, t_out, action)
    predicted = t_in + rates["net_rate"] * (mins_to_target / 60.0)

    gap = target - t_in
    if gap <= 0:
        mins_to_reach = 0
    elif t_out is None:
        mins_to_reach = -1
    else:
        heat_loss = max(0.0, p.a_pool * (t_in - t_out))
        net_heat = p.b_heat - heat_loss
        if net_heat <= 0.05:
            mins_to_reach = 24 * 60
        else:
            mins_to_reach = int(round(gap / net_heat * 60))

    if mins_to_reach < 0:
        recommended_start = None
    else:
        recommended_start = target_dt - timedelta(minutes=mins_to_reach)

    return {
        "predicted_temp_at_target": round(predicted, 2),
        "minutes_to_reach": mins_to_reach,
        "recommended_start": recommended_start,
        "mins_to_target": round(mins_to_target),
    }
''')
PY
