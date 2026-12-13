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
)
from .model import RoomParams, RoomSample, learn, current_rates, plan

_LOGGER = logging.getLogger(__name__)


class ThermalModelCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, room: dict[str, Any]) -> None:
        self.room = room
        self._store = Store(hass, STORAGE_VERSION,
                            f"{STORAGE_KEY}.{room[CONF_ROOM_NAME]}")
        self.params = RoomParams()
        self._last: RoomSample | None = None
        super().__init__(
            hass, _LOGGER, name=f"{DOMAIN} {room[CONF_ROOM_NAME]}",
            update_interval=timedelta(
                seconds=room.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)),
        )

    async def async_initialize(self) -> None:
        stored = await self._store.async_load()
        if stored:
            self.params = RoomParams.from_dict(stored.get("params", {}))
            last = stored.get("last")
            if last:
                self._last = RoomSample(**last)
        await self.async_config_entry_first_refresh()

    async def async_start_listening(self) -> None:
        ents = [self.room[CONF_TEMP_SENSOR]]
        for key in (CONF_HEATING_CLIMATE, CONF_COOLING_CLIMATE, CONF_OUTDOOR_SENSOR):
            if self.room.get(key):
                ents.append(self.room[key])

        async def _on_change(_event) -> None:
            await self.async_request_refresh()

        self._unsub = async_track_state_change_event(self.hass, ents, _on_change)

    async def async_shutdown(self) -> None:
        if hasattr(self, "_unsub"):
            self._unsub()
        await self._store.async_save({
            "params": self.params.to_dict(),
            "last": self._last.__dict__ if self._last else None,
        })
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
            if s.attributes.get("hvac_action") in ("heating", "cooling"):
                return action
        return "idle"

    def _target_datetime(self, now: datetime) -> datetime:
        hh, mm = self.room.get(CONF_TARGET_TIME, DEFAULT_TARGET_TIME).split(":")
        dt = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
        if dt <= now:
            dt += timedelta(days=1)
        return dt

    async def _async_update_data(self) -> dict[str, Any]:
        t_in = self._read_float(self.room[CONF_TEMP_SENSOR])
        if t_in is None:
            if self.data:
                return self.data
            raise UpdateFailed(f"{self.room[CONF_ROOM_NAME]}: temp sensor unavailable")

        t_out = self._read_float(self.room.get(CONF_OUTDOOR_SENSOR))
        action = self._read_action()
        now_dt = dt_util.utcnow()
        cur = RoomSample(now_dt.timestamp(), t_in, t_out, action)

        if self._last is not None:
            learn(self.params, self._last, cur, EMA_ALPHA)
        self._last = cur

        rates = current_rates(self.params, t_in, t_out, action)
        target = float(self.room.get(CONF_TARGET_TEMP, DEFAULT_TARGET_TEMP))
        target_dt = self._target_datetime(dt_util.now())
        p = plan(self.params, t_in, t_out, action, target, target_dt, dt_util.now())

        return {
            "t_in": t_in, "t_out": t_out, "action": action,
            "target": target, "target_time": target_dt.isoformat(),
            **rates, **p,
            "a_pool": self.params.a_pool,
            "b_heat": self.params.b_heat,
            "b_cool": self.params.b_cool,
            "n_updates": self.params.n_updates,
        }
