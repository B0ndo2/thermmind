from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components import panel_custom
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

try:
    from homeassistant.components.http import StaticPathConfig
except ImportError:  # older HA fallback
    StaticPathConfig = None

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
PANEL_URL = "/thermmind-panel"
PANEL_JS = "thermmind-panel.js"


async def async_register_panel(hass: HomeAssistant) -> None:
    panel_dir = Path(__file__).parent / "panel"
    js_file = panel_dir / PANEL_JS

    if not js_file.exists():
        _LOGGER.warning(
            "ThermMind panel JS not found at %s; skipping panel registration",
            js_file,
        )
        return

    # Register static path (modern HA uses async_register_static_paths)
    try:
        if StaticPathConfig is not None:
            await hass.http.async_register_static_paths(
                [StaticPathConfig(PANEL_URL, str(panel_dir), cache_headers=False)]
            )
        else:
            hass.http.register_static_path(
                PANEL_URL, str(panel_dir), cache_headers=False
            )
    except Exception as err:
        _LOGGER.warning("Could not register ThermMind static path: %s", err)

    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="thermmind-panel",
        frontend_url_path="thermmind",
        module_url=f"{PANEL_URL}/{PANEL_JS}",
        sidebar_title="ThermMind",
        sidebar_icon="mdi:home-thermometer",
        require_admin=False,
        config={},
        embed_iframe=False,
    )
    _LOGGER.info("ThermMind panel registered at /thermmind")