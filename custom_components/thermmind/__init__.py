from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .coordinator import ThermalModelCoordinator

PLATFORMS = ["sensor"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})
    coords: dict[str, ThermalModelCoordinator] = {}
    for subentry_id, subentry in entry.subentries.items():
        coord = ThermalModelCoordinator(hass, dict(subentry.data))
        await coord.async_initialize()
        await coord.async_start_listening()
        coords[subentry_id] = coord
    hass.data[DOMAIN][entry.entry_id] = coords
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for coord in hass.data[DOMAIN].pop(entry.entry_id, {}).values():
            await coord.async_shutdown()
    return unloaded

async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
