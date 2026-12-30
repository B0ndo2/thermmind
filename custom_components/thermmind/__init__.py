from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    DOMAIN,
    CONF_HEATING_CLIMATE,
    CONF_HUB_OUTDOOR_SENSOR,
)
from .coordinator import ThermalModelCoordinator

PLATFORMS = ["sensor", "button"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})

    hub_outdoor = entry.options.get(CONF_HUB_OUTDOOR_SENSOR)
    rooms: dict[str, dict] = {
        sid: dict(sub.data) for sid, sub in entry.subentries.items()
    }

    # inherit from the alphabetically-first room that declares a heater
    inherited_heater = next(
        (r[CONF_HEATING_CLIMATE]
         for r in sorted(rooms.values(), key=lambda r: r["room_name"].lower())
         if r.get(CONF_HEATING_CLIMATE)), None)

    coords: dict[str, ThermalModelCoordinator] = {}
    for subentry_id, room in rooms.items():
        if not room.get(CONF_HEATING_CLIMATE) and inherited_heater:
            room[CONF_HEATING_CLIMATE] = inherited_heater
        coord = ThermalModelCoordinator(hass, room, hub_outdoor_sensor=hub_outdoor,
                                        config_entry=entry, subentry_id=subentry_id)
        await coord.async_initialize()
        await coord.async_start_listening()
        coords[subentry_id] = coord

    hass.data[DOMAIN][entry.entry_id] = coords
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Register sidebar panel (non-fatal if missing)
    try:
        from .panel import async_register_panel
        if not hass.data.get(f"{DOMAIN}_panel_registered"):
            await async_register_panel(hass)
            hass.data[f"{DOMAIN}_panel_registered"] = True
    except Exception as err:
        import logging
        logging.getLogger(__name__).warning(
            "Failed to register ThermMind panel: %s", err
        )

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True

async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for coord in hass.data[DOMAIN].pop(entry.entry_id, {}).values():
            await coord.async_shutdown()
    return unloaded
