from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN, CONF_ROOM_NAME, CONF_TEMP_SENSOR, CONF_HEATING_CLIMATE,
    CONF_COOLING_CLIMATE, CONF_OUTDOOR_SENSOR, CONF_TARGET_TEMP,
    CONF_TARGET_TIME, CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL, DEFAULT_TARGET_TEMP, DEFAULT_TARGET_TIME,
    EMA_ALPHA, STORAGE_VERSION, STORAGE_KEY,
    CONF_FALLBACK_OUTDOOR, DEFAULT_FALLBACK_OUTDOOR,
)
from .model import RoomParams, RoomSample, learn, current_rates, plan

_LOGGER = logging.getLogger(__name__)


class ThermalModelCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, room: dict[str, Any],
                 hub_outdoor_sensor: str | None = None) -> None:
        self.room = room
        self._hub_outdoor_sensor = hub_outdoor_sensor
        self._store = Store(hass, STORAGE_VERSION,
                            f"{STORAGE_KEY}.{room[CONF_ROOM_NAME]}")
        self.params = RoomParams()
        # One anchor per action so an idle window is not discarded when the
        # furnace cycles. Each entry is the last sample at which learning
        # from that action was attempted.
        self._accum: dict[str, RoomSample] = {}
        super().__init__(
            hass, _LOGGER, name=f"{DOMAIN} {room[CONF_ROOM_NAME]}",
            update_interval=timedelta(
                seconds=room.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)),
        )

    async def async_initialize(self) -> None:
        stored = await self._store.async_load()
        if stored:
            self.params = RoomParams.from_dict(stored.get("params", {}))
            accum = stored.get("accum")
            if accum:
                for action, sample in accum.items():
                    self._accum[action] = RoomSample(**sample)
        await self.async_config_entry_first_refresh()

    async def async_shutdown(self) -> None:
        if hasattr(self, "_unsub"):
            self._unsub()
        await self._store.async_save({
            "params": self.params.to_dict(),
            "accum": {k: v.__dict__ for k, v in self._accum.items()},
        })
        await super().async_shutdown()

    async def _async_update_data(self) -> dict[str, Any]:
        t_in = self._read_float(self.room[CONF_TEMP_SENSOR])
        if t_in is None:
            return self._empty_data()

        outdoor_ent = self._effective_outdoor_sensor()
        t_out = self._read_float(outdoor_ent)
        t_out_available = t_out is not None
        if t_out is None:
            t_out = float(self.room.get(CONF_FALLBACK_OUTDOOR,
                                       DEFAULT_FALLBACK_OUTDOOR))

        action = self._read_action()
        now_dt = dt_util.utcnow()
        cur = RoomSample(now_dt.timestamp(), t_in, t_out, action)

        learned = False
        prev_same = self._accum.get(action)
        if prev_same is not None:
            learned = learn(self.params, prev_same, cur, EMA_ALPHA)
            # Advance the anchor only when the interval was accepted (or when
            # the anchor is older than 2 h so it doesn't grow unbounded).
            age_h = (cur.ts - prev_same.ts) / 3600.0
            if learned or age_h > 2.0:
                self._accum[action] = cur
        else:
            self._accum[action] = cur

        # When an action becomes active for the first time after another action,
        # seed its anchor with the current sample so the first interval starts
        # from the transition, not from an old unrelated sample.
        for other_action in ("idle", "heating", "cooling"):
            if other_action != action and other_action in self._accum:
                # Don't delete; just leave it as-is. It will be used again the
                # next time that action is active, and its age check will
                # decide whether it's still usable.
                pass

        rates = current_rates(self.params, t_in, t_out, action)
        target = float(self.room.get(CONF_TARGET_TEMP, DEFAULT_TARGET_TEMP))
        target_dt = self._target_datetime(dt_util.now())
        p = plan(self.params, t_in, t_out, action, target, target_dt, dt_util.now())

        return {
            "t_in": t_in,
            "t_out": t_out,
            "t_out_available": t_out_available,
            "temp_sensor": self.room[CONF_TEMP_SENSOR],
            "action": action,
            "target": target,
            "target_time": target_dt.isoformat(),
            **rates,
            **p,
            "a_pool": self.params.a_pool,
            "b_heat": self.params.b_heat,
            "b_cool": self.params.b_cool,
            "n_updates": self.params.n_updates,
            "learned_this_tick": learned,
        }

    def _empty_data(self) -> dict[str, Any]:
        return {
            "t_in": None, "t_out": None, "t_out_available": False,
            "temp_sensor": self.room[CONF_TEMP_SENSOR],
            "action": "idle",
            "target": float(self.room.get(CONF_TARGET_TEMP, DEFAULT_TARGET_TEMP)),
            "target_time": self._target_datetime(dt_util.now()).isoformat(),
            "heat_loss_rate": None, "heat_gain_rate": None,
            "cool_loss_rate": None, "cool_gain_rate": None,
            "net_rate": None, "predicted_temp_at_target": None,
            "minutes_to_reach": None, "recommended_start": None,
            "mins_to_target": 0,
            "a_pool": self.params.a_pool, "b_heat": self.params.b_heat,
            "b_cool": self.params.b_cool, "n_updates": self.params.n_updates,
            "learned_this_tick": False,
        }