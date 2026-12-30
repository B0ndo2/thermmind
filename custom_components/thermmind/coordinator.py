from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN, CONF_ROOM_NAME, CONF_TEMP_SENSOR, CONF_HEATING_CLIMATE,
    CONF_COOLING_CLIMATE, CONF_OUTDOOR_SENSOR, CONF_TARGET_TEMP,
    CONF_TARGET_TIME, CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL, DEFAULT_TARGET_TEMP, DEFAULT_TARGET_TIME,
    STORAGE_VERSION, STORAGE_KEY,
    CONF_FALLBACK_OUTDOOR, DEFAULT_FALLBACK_OUTDOOR,
)
from .model import (
    RoomParams, RoomSample, RunLearner, current_rates, plan, update_offset, StartLatch,
    predict_with_thermostat, OFFSET_MIN_SAMPLES
)

_LOGGER = logging.getLogger(__name__)


class ThermalModelCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, room: dict[str, Any],
                 hub_outdoor_sensor: str | None = None, *,
                 config_entry: ConfigEntry, subentry_id: str) -> None:
        self.room = room
        self._hub_outdoor_sensor = hub_outdoor_sensor
        self._store = Store(hass, STORAGE_VERSION,
                            f"{STORAGE_KEY}.{subentry_id}")
        self.params = RoomParams()
        self._learner = RunLearner()
        self._unsub = None
        self._heat_since = self._heat_ended = None
        self._offset_ts = 0.0
        self._latch = StartLatch()
        super().__init__(
            hass, _LOGGER, config_entry=config_entry, name=f"{DOMAIN} {room[CONF_ROOM_NAME]}",
            update_interval=timedelta(
                seconds=room.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)),
        )

    async def async_initialize(self) -> None:
        stored = await self._store.async_load()
        if not stored:  # before 0.1.26 the file was named after the room
            stored = await Store(
                self.hass, STORAGE_VERSION,
                f"{STORAGE_KEY}.{self.room[CONF_ROOM_NAME]}").async_load()
        if stored:
            self.params = RoomParams.from_dict(stored.get("params", {}))
            if stored.get("method") != 2:
                # keep the old values as a starting point, but trust new runs more
                self.params.n_loss = self.params.n_heat = self.params.n_cool = 0
        await self.async_config_entry_first_refresh()

    async def async_start_listening(self) -> None:
        ents = [self.room[CONF_TEMP_SENSOR]]
        for key in (CONF_HEATING_CLIMATE, CONF_COOLING_CLIMATE):
            if self.room.get(key):
                ents.append(self.room[key])
        outdoor = self._effective_outdoor_sensor()
        if outdoor:
            ents.append(outdoor)

        async def _on_change(_event) -> None:
            await self.async_request_refresh()

        self._unsub = async_track_state_change_event(self.hass, ents, _on_change)

    async def _async_save(self) -> None:
        await self._store.async_save({"params": self.params.to_dict(), "method": 2})

    async def async_reset_learning(self) -> None:
        """Forget everything learned about this room."""
        self.params = RoomParams()
        self._learner.reset()
        await self._async_save()
        await self.async_refresh()

    async def async_shutdown(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        await self._async_save()
        await super().async_shutdown()

    def _read_float(self, entity_id):
        if not entity_id:
            return None
        s = self.hass.states.get(entity_id)
        if s is None or s.state in ("unknown", "unavailable"):
            return None
        try:
            return float(s.state)
        except (TypeError, ValueError):
            return None

    def _read_action(self) -> str:
        for key, action in ((CONF_HEATING_CLIMATE, "heating"),
                            (CONF_COOLING_CLIMATE, "cooling")):
            ent = self.room.get(key)
            if not ent:
                continue
            s = self.hass.states.get(ent)
            if s is None or s.state in ("unknown", "unavailable"):
                continue
            if s.attributes.get("hvac_action") == action:
                return action
        return "idle"

    def _sample_offset(self, t_in: float, action: str, ts: float) -> bool:
        """Sample late in heating cycles and while the heat is still holding."""
        if action == "heating":
            self._heat_since = self._heat_since or ts
            ready = ts - self._heat_since >= 300
        else:
            if self._heat_since:
                self._heat_since, self._heat_ended = None, ts
            ready = (action == "idle" and self._heat_ended is not None
                     and ts - self._heat_ended <= 1800)
        ent = self.room.get(CONF_HEATING_CLIMATE)
        state = self.hass.states.get(ent) if ent else None
        if not ready or ts - self._offset_ts < 600 or state is None:
            return False
        try:
            reading = float(state.attributes.get("current_temperature"))
        except (TypeError, ValueError):
            return False
        self._offset_ts = ts
        return update_offset(self.params, t_in - reading)

    def _read_setpoint(self) -> float | None:
        ent = self.room.get(CONF_HEATING_CLIMATE)
        state = self.hass.states.get(ent) if ent else None
        if state is None or state.state == "off":
            return None
        value = state.attributes.get("temperature")
        if value is None:  # heat/cool mode
            value = state.attributes.get("target_temp_low")
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _effective_outdoor_sensor(self) -> str | None:
        return self.room.get(CONF_OUTDOOR_SENSOR) or self._hub_outdoor_sensor

    def _target_datetime(self, now: datetime) -> datetime:
        hh, mm, *_ = self.room.get(CONF_TARGET_TIME, DEFAULT_TARGET_TIME).split(":")
        dt = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
        if dt <= now:
            dt += timedelta(days=1)
        return dt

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
            "n_loss": self.params.n_loss, "n_heat": self.params.n_heat,
            "n_cool": self.params.n_cool,
            "learned_this_tick": False,
        }

    async def _async_update_data(self) -> dict[str, Any]:
        t_in = self._read_float(self.room[CONF_TEMP_SENSOR])
        if t_in is None:
            self._learner.reset()  # do not learn across a sensor gap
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

        # Never train on the made-up fallback temperature
        sample = RoomSample(cur.ts, t_in, t_out if t_out_available else None,
                            action)
        learned = self._learner.add(self.params, sample)
        if self._sample_offset(t_in, action, cur.ts) or learned:
            await self._async_save()

        rates = current_rates(self.params, t_in, t_out, action)
        target = float(self.room.get(CONF_TARGET_TEMP, DEFAULT_TARGET_TEMP))
        target_dt = self._target_datetime(dt_util.now())
        now_local = dt_util.now()
        p = plan(self.params, t_in, t_out, action, target, target_dt, now_local)
        p["recommended_start"], p["start_status"] = self._latch.update(
            p, action, t_in, target, self._read_setpoint(), now_local)
        setpoint = self._read_setpoint()
        if setpoint is not None and action != "cooling":
            offset = (self.params.offset
                      if self.params.n_offset >= OFFSET_MIN_SAMPLES else 0.0)
            hours = max(0.0, (target_dt - now_local).total_seconds() / 3600)
            p["predicted_temp_at_target"] = round(predict_with_thermostat(
                self.params, t_in, t_out, setpoint, offset, hours), 2)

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
            "n_loss": self.params.n_loss, "n_heat": self.params.n_heat,
            "n_cool": self.params.n_cool,
            "learned_this_tick": learned,
        }