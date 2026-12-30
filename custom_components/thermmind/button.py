"""Button to reset a room's learned values."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory

from .const import CONF_ROOM_NAME, DOMAIN


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    for subentry_id, coord in hass.data[DOMAIN][entry.entry_id].items():
        async_add_entities([ResetLearningButton(coord, subentry_id)],
                           config_subentry_id=subentry_id)


class ResetLearningButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_name = "Reset learning"
    _attr_icon = "mdi:restore"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coord, subentry_id: str) -> None:
        self._coord = coord
        self._attr_unique_id = f"{subentry_id}_reset_learning"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, subentry_id)},
            name=coord.room[CONF_ROOM_NAME],
            manufacturer="ThermMind", model="Thermal Model")

    async def async_press(self) -> None:
        await self._coord.async_reset_learning()
