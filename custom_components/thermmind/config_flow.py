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
    SelectSelector, SelectSelectorConfig,
)

from .const import (
    DOMAIN, NAME,
    CONF_ROOM_NAME, CONF_TEMP_SENSOR, CONF_HEATING_CLIMATE,
    CONF_COOLING_CLIMATE, CONF_OUTDOOR_SENSOR, CONF_TARGET_TEMP,
    CONF_TARGET_TIME, CONF_AREA, CONF_UPDATE_INTERVAL,
    CONF_FALLBACK_OUTDOOR, CONF_HUB_OUTDOOR_SENSOR,
    DEFAULT_TARGET_TEMP, DEFAULT_TARGET_TIME, DEFAULT_AREA,
    DEFAULT_UPDATE_INTERVAL, DEFAULT_FALLBACK_OUTDOOR,
    CONF_PRIORITY_ROOMS, CONF_MAX_BOOST, CONF_MAX_SETPOINT,
    DEFAULT_MAX_BOOST, DEFAULT_MAX_SETPOINT,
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
        vol.Optional(CONF_HEATING_CLIMATE): CLIMATE,
        vol.Optional(CONF_COOLING_CLIMATE): CLIMATE,
        vol.Optional(CONF_OUTDOOR_SENSOR): OUTDOOR,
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
        return ThermMindOptionsFlow()


class RoomSubentryFlow(ConfigSubentryFlow):
    def _errors(self, data, skip_id=None) -> dict[str, str]:
        if self.hass.states.get(data[CONF_TEMP_SENSOR]) is None:
            return {"base": "entity_not_found"}
        if not data.get(CONF_HEATING_CLIMATE) and not any(
            sub.data.get(CONF_HEATING_CLIMATE)
            for sid, sub in self._get_entry().subentries.items() if sid != skip_id
        ):
            return {"base": "no_heating_thermostat"}
        return {}

    def _form(self, step_id, values, errors=None) -> SubentryFlowResult:
        return self.async_show_form(
            step_id=step_id, errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                _room_schema(values), values),
        )

    async def async_step_user(self, user_input=None) -> SubentryFlowResult:
        errors = None
        if user_input is not None:
            errors = self._errors(user_input)
            if not errors:
                return self.async_create_entry(
                    title=user_input[CONF_ROOM_NAME], data=user_input,
                    unique_id=user_input[CONF_ROOM_NAME].lower().replace(" ", "_"),
                )
        return self._form("user", user_input or {}, errors)

    async def async_step_reconfigure(self, user_input=None) -> SubentryFlowResult:
        existing = self._get_reconfigure_subentry()
        errors = None
        if user_input is not None:
            errors = self._errors(user_input, existing.subentry_id)
            if not errors:
                return self.async_update_and_abort(
                    self._get_entry(), existing, data=user_input,
                    title=user_input[CONF_ROOM_NAME],
                )
        return self._form("reconfigure", user_input or dict(existing.data), errors)


class ThermMindOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        schema = vol.Schema({
            vol.Optional(CONF_HUB_OUTDOOR_SENSOR):
                EntitySelector(EntitySelectorConfig(domain="sensor")),
            vol.Optional(CONF_PRIORITY_ROOMS): SelectSelector(SelectSelectorConfig(
                multiple=True,
                options=[{"value": sid, "label": sub.title}
                         for sid, sub in self.config_entry.subentries.items()])),
            vol.Optional(CONF_MAX_BOOST, default=DEFAULT_MAX_BOOST):
                NumberSelector(NumberSelectorConfig(min=0, max=5, step=0.5)),
            vol.Optional(CONF_MAX_SETPOINT, default=DEFAULT_MAX_SETPOINT):
                NumberSelector(NumberSelectorConfig(min=15, max=30, step=0.5)),
        })
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema, self.config_entry.options),
        )
