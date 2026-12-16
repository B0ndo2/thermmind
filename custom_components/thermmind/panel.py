from homeassistant.components.frontend import async_register_built_in_panel

async def async_register_panel(hass: HomeAssistant) -> None:
    panel_dir = Path(__file__).parent / "panel"
    js_file = panel_dir / "thermmind-panel.js"
    if not js_file.exists():
        _LOGGER.warning("ThermMind panel JS missing at %s", js_file)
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
                "js_url": "/thermmind-panel/thermmind-panel.js",
            }
        },
    )