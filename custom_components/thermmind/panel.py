from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components import panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

PANEL_DIR_URL = "/thermmind-panel"
MODULE_URL = f"{PANEL_DIR_URL}/thermmind-panel.js"


async def async_register_panel(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_panel_registered"):
        return

    panel_dir = Path(__file__).parent / "panel"
    js_file = panel_dir / "thermmind-panel.js"
    if not js_file.exists():
        _LOGGER.warning("ThermMind panel JS missing at %s", js_file)
        return

    await hass.http.async_register_static_paths(
        [StaticPathConfig(PANEL_DIR_URL, str(panel_dir), cache_headers=False)]
    )

    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="thermmind-panel",
        frontend_url_path="thermmind",
        module_url=MODULE_URL,
        sidebar_title="ThermMind",
        sidebar_icon="mdi:home-thermometer",
        require_admin=False,
        config={},
        embed_iframe=False,
    )
    hass.data[f"{DOMAIN}_panel_registered"] = True
    _LOGGER.info("ThermMind panel registered at /thermmind")