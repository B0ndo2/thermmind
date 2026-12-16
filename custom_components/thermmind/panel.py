from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.frontend import async_register_built_in_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

PANEL_URL = "/thermmind-panel"


async def async_register_panel(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_panel_registered"):
        return

    panel_dir = Path(__file__).parent / "panel"
    index_html = panel_dir / "index.html"
    js_file = panel_dir / "thermmind-panel.js"

    if not js_file.exists():
        _LOGGER.warning("ThermMind panel JS missing at %s", js_file)
        return

    if not index_html.exists():
        _LOGGER.warning("ThermMind panel index.html missing at %s", index_html)
        return

    await hass.http.async_register_static_paths(
        [StaticPathConfig(PANEL_URL, str(panel_dir), cache_headers=False)]
    )

    async_register_built_in_panel(
        hass,
        component_name="iframe",
        sidebar_title="ThermMind",
        sidebar_icon="mdi:home-thermometer",
        frontend_url_path="thermmind",
        require_admin=False,
        config={"url": f"{PANEL_URL}/index.html"},
    )
    hass.data[f"{DOMAIN}_panel_registered"] = True
    _LOGGER.info("ThermMind panel registered at /thermmind (iframe)")