cat > custom_components/thermmind/config_flow.py <<'EOF'
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow,
    ConfigSubentryFlow, SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector, EntitySelectorConfig,
    NumberSelector, NumberSelectorConfig, NumberSelectorMode,
    TextSelector, TimeSelector,
)

from .const import (
    DOMAIN, NAME,
    CONF_ROOM_NAME, CONF_TEMP_SENSOR, CONF_HEATING_CLIMATE,
    CONF_COOLING_CLIMATE, CONF_OUTDOOR_SENSOR, CONF_TARGET_TEMP,
    CONF_TARGET_TIME, CONF_AREA, CONF_UPDATE_INTERVAL,
    CONF_FALLBACK_OUTDOOR, CONF_HUB_OUTDOOR_SENSOR,
    DEFAULT_TARGET_TEMP, DEFAULT_TARGET_TIME, DEFAULT_AREA,
    DEFAULT_UPDATE_INTERVAL, DEFAULT_FALLBACK_OUTDOOR,
)

TEMPSENSOR = EntitySelector(EntitySelectorConfig(domain="sensor", device_class="temperature"))
CLIMATE = EntitySelector(EntitySelectorConfig(domain="climate"))
OUTDOOR = EntitySelector(EntitySelectorConfig(domain="sensor", device_class="temperature"))


def _room_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    d = defaults or {}
    return vol.Schema({
        vol.Required(CONF_ROOM_NAME, default=d.get(CONF_ROOM_NAME, "")): TextSelector(),
        vol.Required(CONF_TEMP_SENSOR,
                     default=d.get(CONF_TEMP_SENSOR, vol.UNDEFINED)): TEMPSENSOR,
        vol.Optional(CONF_HEATING_CLIMATE,
                     default=d.get(CONF_HEATING_CLIMATE, vol.UNDEFINED)): CLIMATE,
        vol.Optional(CONF_COOLING_CLIMATE,
                     default=d.get(CONF_COOLING_CLIMATE, vol.UNDEFINED)): CLIMATE,
        vol.Optional(CONF_OUTDOOR_SENSOR,
                     default=d.get(CONF_OUTDOOR_SENSOR, vol.UNDEFINED)): OUTDOOR,
        vol.Optional(CONF_FALLBACK_OUTDOOR,
                     default=d.get(CONF_FALLBACK_OUTDOOR, DEFAULT_FALLBACK_OUTDOOR)):
            NumberSelector(NumberSelectorConfig(min=-40, max=40, step=0.5,
                                                mode=NumberSelectorMode.BOX)),
        vol.Optional(CONF_TARGET_TEMP,
                     default=d.get(CONF_TARGET_TEMP, DEFAULT_TARGET_TEMP)):
            NumberSelector(NumberSelectorConfig(min=5, max=35, step=0.5,
                                                mode=NumberSelectorMode.BOX)),
        vol.Optional(CONF_TARGET_TIME,
                     default=d.get(CONF_TARGET_TIME, DEFAULT_TARGET_TIME)): TimeSelector(),
        vol.Optional(CONF_AREA, default=d.get(CONF_AREA, DEFAULT_AREA)):
            NumberSelector(NumberSelectorConfig(min=1, max=500, step=1,
                                                mode=NumberSelectorMode.BOX)),
        vol.Optional(CONF_UPDATE_INTERVAL,
                     default=d.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)):
            NumberSelector(NumberSelectorConfig(min=15, max=600, step=5,
                                                mode=NumberSelectorMode.BOX)),
    })


class ThermMindConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title=NAME, data={})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({}))

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry):
        return {"room": RoomSubentryFlow}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ThermMindOptionsFlow(config_entry)


class RoomSubentryFlow(ConfigSubentryFlow):
    async def async_step_user(self, user_input=None) -> SubentryFlowResult:
        if user_input is not None:
            if self.hass.states.get(user_input[CONF_TEMP_SENSOR]) is None:
                return self.async_show_form(
                    step_id="user", data_schema=_room_schema(user_input),
                    errors={"base": "entity_not_found"},
                )
            entry = self._get_entry()
            others_have_heater = any(
                sub.data.get(CONF_HEATING_CLIMATE)
                for sub in entry.subentries.values()
            )
            if not user_input.get(CONF_HEATING_CLIMATE) and not others_have_heater:
                return self.async_show_form(
                    step_id="user", data_schema=_room_schema(user_input),
                    errors={"base": "no_heating_thermostat"},
                )
            return self.async_create_entry(
                title=user_input[CONF_ROOM_NAME], data=user_input,
                unique_id=user_input[CONF_ROOM_NAME].lower().replace(" ", "_"),
            )
        return self.async_show_form(step_id="user", data_schema=_room_schema())

    async def async_step_reconfigure(self, user_input=None) -> SubentryFlowResult:
        existing = self._get_reconfigure_subentry()
        if user_input is not None:
            return self.async_update_and_abort(
                self._get_entry(), existing, data=user_input,
            )
        return self.async_show_form(
            step_id="reconfigure", data_schema=_room_schema(dict(existing.data)),
        )


class ThermMindOptionsFlow(OptionsFlow):
    def __init__(self, config_entry: ConfigEntry) -> None:
        self.config_entry = config_entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Optional(
                    CONF_HUB_OUTDOOR_SENSOR,
                    default=self.config_entry.options.get(
                        CONF_HUB_OUTDOOR_SENSOR, vol.UNDEFINED),
                ): OUTDOOR,
            }),
        )
EOF
