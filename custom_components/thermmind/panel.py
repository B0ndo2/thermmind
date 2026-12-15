from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components import panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
PANEL_JS_URL = "/thermmind-panel/thermmind-panel.js"


async def async_register_panel(hass: HomeAssistant) -> None:
    js_path = Path(__file__).parent / "panel" / "thermmind-panel.js"
    if not js_path.exists():
        _LOGGER.warning("ThermMind panel JS missing at %s", js_path)
        return

    await hass.http.async_register_static_paths(
        [StaticPathConfig(PANEL_JS_URL, str(js_path), cache_headers=False)]
    )

    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="thermmind-panel",
        frontend_url_path="thermmind",
        module_url=PANEL_JS_URL,
        sidebar_title="ThermMind",
        sidebar_icon="mdi:home-thermometer",
        require_admin=False,
        config={},
        embed_iframe=False,
    )
    _LOGGER.info("ThermMind panel registered at /thermmind")