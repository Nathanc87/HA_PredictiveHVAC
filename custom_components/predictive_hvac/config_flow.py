"""Config and options flows for Predictive HVAC."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import DEFAULTS, DOMAIN

def number(minimum, maximum, step, unit=None):
    return selector.NumberSelector(selector.NumberSelectorConfig(
        min=minimum, max=maximum, step=step, unit_of_measurement=unit,
        mode=selector.NumberSelectorMode.BOX,
    ))

def limits_schema(values):
    return {
        vol.Required("comfort_min", default=values["comfort_min"]): number(16, 30, 0.5, "°C"),
        vol.Required("comfort_max", default=values["comfort_max"]): number(16, 30, 0.5, "°C"),
        vol.Required("horizon", default=values["horizon"]): number(1, 4, 1, "h"),
        vol.Required("prediction_margin", default=values["prediction_margin"]): number(0, 2, 0.05, "°C"),
    }

def validate_limits(data):
    return data["comfort_max"] - data["comfort_min"] >= 0.5

class PredictiveHVACConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            if not validate_limits(user_input):
                errors["base"] = "invalid_limits"
            elif any(self.hass.states.get(user_input[k]) is None for k in ("indoor", "weather", "climate")):
                errors["base"] = "entity_missing"
            else:
                await self.async_set_unique_id(user_input["climate"])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=user_input["name"], data=user_input)
        values = {**DEFAULTS, **(user_input or {})}
        schema = vol.Schema({
            vol.Required("name", default=values.get("name", "Predictive HVAC")): str,
            vol.Required("indoor", description={"suggested_value": values.get("indoor")}):
                selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="temperature")),
            vol.Required("weather", description={"suggested_value": values.get("weather")}):
                selector.EntitySelector(selector.EntitySelectorConfig(domain="weather")),
            vol.Required("climate", description={"suggested_value": values.get("climate")}):
                selector.EntitySelector(selector.EntitySelectorConfig(domain="climate")),
            **limits_schema(values),
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return PredictiveHVACOptionsFlow()

class PredictiveHVACOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            if validate_limits(user_input):
                return self.async_create_entry(title="", data=user_input)
            errors["base"] = "invalid_limits"
        values = {**DEFAULTS, **self.config_entry.data, **self.config_entry.options, **(user_input or {})}
        return self.async_show_form(step_id="init", data_schema=vol.Schema(limits_schema(values)), errors=errors)
