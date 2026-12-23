from __future__ import annotations
import logging
from pathlib import Path
from homeassistant.components.frontend import async_register_built_in_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from .const import DOMAIN, VERSION

_LOGGER = logging.getLogger(__name__)

async def async_register_panel(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_panel_registered"):
        return
    panel_dir = Path(__file__).parent / "panel"
    if not (panel_dir / "thermmind-panel.js").exists():
        _LOGGER.warning("ThermMind panel JS missing")
        return
    await hass.http.async_register_static_paths(
        [StaticPathConfig("/thermmind-panel", str(panel_dir), cache_headers=False)]
    )
    async_register_built_in_panel(
        hass,
        component_name="custom",
        sidebar_title="ThermMind",
        sidebar_icon="mdi:home-thermometer",
        frontend_url_path="thermmind",
        require_admin=False,
        config={
            "_panel_custom": {
                "name": "thermmind-panel",
                "js_url": f"/thermmind-panel/thermmind-panel.js?v={VERSION}",
            }
        },
    )
    hass.data[f"{DOMAIN}_panel_registered"] = True
    _LOGGER.info("ThermMind panel registered")