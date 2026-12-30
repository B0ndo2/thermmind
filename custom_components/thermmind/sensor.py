from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN, CONF_ROOM_NAME, CONF_HEATING_CLIMATE, CONF_TARGET_TEMP,
    CONF_PRIORITY_ROOMS, CONF_MAX_BOOST, CONF_MAX_SETPOINT,
    DEFAULT_TARGET_TEMP, DEFAULT_MAX_BOOST, DEFAULT_MAX_SETPOINT,
)
from .model import suggest_setpoint, OFFSET_MIN_SAMPLES
from .coordinator import ThermalModelCoordinator

from datetime import datetime
from homeassistant.util import dt as dt_util

SENSORS = [
    ("net_rate", "Net rate", "°C/h", None, SensorStateClass.MEASUREMENT),
    ("heat_loss_rate", "Heat loss rate", "°C/h", None, SensorStateClass.MEASUREMENT),
    ("heat_gain_rate", "Heat gain rate", "°C/h", None, SensorStateClass.MEASUREMENT),
    ("cool_loss_rate", "Cool loss rate", "°C/h", None, SensorStateClass.MEASUREMENT),
    ("cool_gain_rate", "Cool gain rate", "°C/h", None, SensorStateClass.MEASUREMENT),
    ("minutes_to_reach", "Minutes to reach", "min", None, SensorStateClass.MEASUREMENT),
    ("mins_to_target", "Minutes to target", "min", None, SensorStateClass.MEASUREMENT),
    ("predicted_temp_at_target", "Predicted temp at target", "°C", "temperature", SensorStateClass.MEASUREMENT),
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    for subentry_id, coord in hass.data[DOMAIN][entry.entry_id].items():
        ents = [ThermalSensor(coord, subentry_id, *spec) for spec in SENSORS]
        ents.append(RecommendedStartSensor(coord, subentry_id))
        async_add_entities(ents, config_subentry_id=subentry_id)
    async_add_entities([SuggestedSetpointSensor(
        entry, hass.data[DOMAIN][entry.entry_id])])


class _BaseRoomSensor(CoordinatorEntity[ThermalModelCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coord: ThermalModelCoordinator, subentry_id: str):
        super().__init__(coord)
        self._subentry_id = subentry_id
        self._room_name = coord.room[CONF_ROOM_NAME]

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._subentry_id)},
            name=self._room_name,
            manufacturer="ThermMind",
            model="Thermal Model",
        )


class ThermalSensor(_BaseRoomSensor):
    _attr_suggested_display_precision = 2

    def __init__(self, coord, subentry_id, key, name, unit, dev_cls, state_cls):
        super().__init__(coord, subentry_id)
        self._key = key
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = dev_cls
        self._attr_state_class = state_cls
        self._attr_unique_id = f"{subentry_id}_{key}"

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get(self._key)

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data
        if not d:
            return None
        return {
            "action": d.get("action"),
            "temp_sensor": d.get("temp_sensor"),
            "start_status": d.get("start_status"),
            "n_loss": d.get("n_loss"),
            "n_heat": d.get("n_heat"),
            "n_cool": d.get("n_cool"),
            "t_in": d.get("t_in"),
            "t_out": d.get("t_out"),
            "t_out_available": d.get("t_out_available"),
            "target": d.get("target"),
            "target_time": d.get("target_time"),
            "recommended_start": d.get("recommended_start"),
            "a_pool": d.get("a_pool"),
            "b_heat": d.get("b_heat"),
            "b_cool": d.get("b_cool"),
            "n_updates": d.get("n_updates"),
            "learned_this_tick": d.get("learned_this_tick"),
        }

class RecommendedStartSensor(_BaseRoomSensor):
    _attr_name = "Recommended start"
    _attr_device_class = "timestamp"
    _attr_icon = "mdi:clock-start"

    def __init__(self, coord, subentry_id):
        super().__init__(coord, subentry_id)
        self._attr_unique_id = f"{subentry_id}_recommended_start"

    @property
    def native_value(self) -> datetime | None:
        raw = (self.coordinator.data or {}).get("recommended_start")
        if raw is None:
            return None
        if isinstance(raw, datetime):
            return raw
        try:
            dt = datetime.fromisoformat(str(raw))
        except (TypeError, ValueError):
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        return dt


class SuggestedSetpointSensor(SensorEntity):
    """Suggest only: never changes the thermostat."""

    _attr_has_entity_name = True
    _attr_name = "Suggested setpoint"
    _attr_device_class = "temperature"
    _attr_native_unit_of_measurement = "°C"
    _attr_should_poll = False
    _attr_icon = "mdi:thermostat-auto"

    def __init__(self, entry: ConfigEntry, coords: dict) -> None:
        self._options = entry.options
        self._coords = coords
        self._attr_unique_id = f"{entry.entry_id}_suggested_setpoint"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name="ThermMind",
            manufacturer="ThermMind")

    async def async_added_to_hass(self) -> None:
        for coord in self._coords.values():
            self.async_on_remove(
                coord.async_add_listener(self.async_write_ha_state))

    def _rooms(self):
        """Priority rooms (all if none chosen) on one shared thermostat."""
        chosen = self._options.get(CONF_PRIORITY_ROOMS) or []
        picked = [c for sid, c in self._coords.items() if sid in chosen]
        picked = sorted(picked or self._coords.values(),
                        key=lambda c: c.room[CONF_ROOM_NAME].lower())
        thermostat = picked[0].room.get(CONF_HEATING_CLIMATE) if picked else None
        return thermostat, [
            (c.room[CONF_ROOM_NAME],
             float(c.room.get(CONF_TARGET_TEMP, DEFAULT_TARGET_TEMP)),
             c.params.offset, c.params.n_offset)
            for c in picked if c.room.get(CONF_HEATING_CLIMATE) == thermostat]

    def _suggest(self, rooms):
        return suggest_setpoint(
            rooms, self._options.get(CONF_MAX_BOOST, DEFAULT_MAX_BOOST),
            self._options.get(CONF_MAX_SETPOINT, DEFAULT_MAX_SETPOINT))

    @property
    def native_value(self):
        return self._suggest(self._rooms()[1])[0]

    @property
    def extra_state_attributes(self):
        thermostat, rooms = self._rooms()
        return {
            "thermostat": thermostat,
            "driving_room": self._suggest(rooms)[1],
            "rooms": {
                name: {"offset": round(off, 2), "samples": n,
                       "ready": n >= OFFSET_MIN_SAMPLES}
                for name, _, off, n in rooms},
        }
