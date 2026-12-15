from __future__ import annotations

from pathlib import Path

from homeassistant.components import panel_custom
from homeassistant.core import HomeAssistant

from .const import DOMAIN

PANEL_URL = "/thermmind/panel"
PANEL_COMPONENT = "custom_components/thermmind/panel"


async def async_register_panel(hass: HomeAssistant) -> None:
    panel_dir = Path(__file__).parent / "panel"
    hass.http.register_static_path(PANEL_URL, str(panel_dir), cache_headers=False)

    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="thermmind-panel",
        frontend_url_path="thermmind",
        module_url=f"{PANEL_URL}/thermmind-panel.js",
        sidebar_title="ThermMind",
        sidebar_icon="mdi:home-thermometer",
        require_admin=False,
        config={},
        embed_iframe=False,
    )