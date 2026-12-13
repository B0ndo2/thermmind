from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, CONF_ROOM_NAME
from .coordinator import ThermalModelCoordinator
from homeassistant.helpers.device_registry import DeviceInfo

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


async def async_setup_entry(hass, entry, async_add_entities):
    for subentry_id, coord in hass.data[DOMAIN][entry.entry_id].items():
        ents = [ThermalSensor(coord, subentry_id, *spec) for spec in SENSORS]
        ents.append(RecommendedStartSensor(coord, subentry_id))
        async_add_entities(ents, config_subentry_id=subentry_id)


class ThermalSensor(CoordinatorEntity[ThermalModelCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coord, subentry_id, key, name, unit, dev_cls, state_cls):
        super().__init__(coord)
        self._subentry_id = subentry_id
        self._room_name = coord.room[CONF_ROOM_NAME]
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
            "action": d.get("action"), "t_in": d.get("t_in"),
            "t_out": d.get("t_out"), "target": d.get("target"),
            "target_time": d.get("target_time"),
            "recommended_start": d.get("recommended_start"),
            "a_pool": d.get("a_pool"), "b_heat": d.get("b_heat"),
            "b_cool": d.get("b_cool"), "n_updates": d.get("n_updates"),
        }

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._subentry_id)},
            name=self._room_name,
            manufacturer="ThermMind",
            model="Thermal Model",
        )



class RecommendedStartSensor(CoordinatorEntity[ThermalModelCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Recommended start"
    _attr_device_class = "timestamp"
    _attr_icon = "mdi:clock-start"

    def __init__(self, coord, subentry_id):
        super().__init__(coord)
        self._subentry_id = subentry_id
        self._room_name = coord.room[CONF_ROOM_NAME]
        self._attr_unique_id = f"{subentry_id}_recommended_start"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._subentry_id)},
            name=self._room_name,
            manufacturer="ThermMind",
            model="Thermal Model",
        )

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get("recommended_start")
