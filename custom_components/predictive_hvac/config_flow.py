"""Config and options flows for Predictive HVAC."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import DEFAULTS, DOMAIN
from .configuration import configured_settings, source_reconfigured, normalize_sources
from .validation import validate_sources, validate_control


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


def _entity(key, values, domain, device_class=None):
    config = {"domain": domain}
    if device_class:
        config["device_class"] = device_class
    field = vol.Required(key, default=values[key]) if values.get(key) else vol.Required(key)
    return field, selector.EntitySelector(selector.EntitySelectorConfig(**config))


def source_schema(values):
    sources = normalize_sources(values)
    weather_field = (vol.Required("weather_entities", default=sources["weather_entities"])
                     if sources["weather_entities"] else vol.Required("weather_entities"))
    outdoor_field = (vol.Optional("outdoor_sensor", description={"suggested_value": sources["outdoor_sensor"]})
                     if sources["outdoor_sensor"] else vol.Optional("outdoor_sensor"))
    return {
        **dict([_entity("indoor", values, "sensor", "temperature"),
                _entity("climate", values, "climate")]),
        weather_field: selector.EntitySelector(selector.EntitySelectorConfig(domain="weather", multiple=True)),
        vol.Required("weather_strategy", default=sources["weather_strategy"]):
            selector.SelectSelector(selector.SelectSelectorConfig(options=[
                {"value": "average", "label": "Average available sources"},
                {"value": "priority", "label": "Priority order / fallback"},
            ], mode=selector.SelectSelectorMode.DROPDOWN)),
        outdoor_field: selector.EntitySelector(selector.EntitySelectorConfig(
            domain="sensor", device_class="temperature")),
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
            elif error := validate_sources(self.hass, None, user_input):
                errors["base"] = error[0]
            else:
                return self.async_create_entry(title=user_input["name"], data=user_input)
        values = {**DEFAULTS, **(user_input or {})}
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("name", default=values.get("name", "Predictive HVAC")): str,
            **source_schema(values), **limits_schema(values),
        }), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return PredictiveHVACOptionsFlow()


class PredictiveHVACOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        errors = {}
        current = configured_settings(self.config_entry)
        if user_input is not None:
            data = {**current, **user_input}
            # Empty optional selector means the permission is not configured.
            data["permission"] = user_input.get("permission") or ""
            data["power_sensor"] = user_input.get("power_sensor") or ""
            data["outdoor_sensor"] = user_input.get("outdoor_sensor") or ""
            if source_reconfigured(current, data):
                data["control_enabled"] = False
                # Older climate-specific fan/swing selections may be invalid
                # on the new device; update them in the sidebar after reload.
                if data["climate"] != current["climate"]:
                    data["fan_mode"] = ""
                    data["swing_mode"] = ""
            if not validate_limits(data):
                errors["base"] = "invalid_limits"
            elif error := validate_sources(self.hass, self.config_entry, data) or validate_control(self.hass, data):
                errors["base"] = error[0]
            else:
                return self.async_create_entry(title="", data={
                    **self.config_entry.options, **user_input, "permission": data["permission"],
                    "power_sensor": data["power_sensor"],
                    "outdoor_sensor": data["outdoor_sensor"],
                    "control_enabled": data["control_enabled"], "fan_mode": data["fan_mode"],
                    "swing_mode": data["swing_mode"],
                })
        values = {**current, **(user_input or {})}
        if user_input is not None:
            values["outdoor_sensor"] = user_input.get("outdoor_sensor") or ""
        permission_field = (vol.Optional("permission", description={"suggested_value": values["permission"]})
                            if values.get("permission") else vol.Optional("permission"))
        schema = {
            **source_schema(values), **limits_schema(values),
            permission_field: selector.EntitySelector(selector.EntitySelectorConfig(
                domain=["binary_sensor", "input_boolean", "switch"])),
            vol.Required("permission_type", default=values["permission_type"]):
                selector.SelectSelector(selector.SelectSelectorConfig(options=[
                    {"value": "binary", "label": "Binary permission"},
                    {"value": "power", "label": "Solar export power"},
                ])),
            vol.Optional("power_sensor", description={"suggested_value": values["power_sensor"]}):
                selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            vol.Required("power_on_w", default=values["power_on_w"]): number(-20000, 20000, 50, "W"),
            vol.Required("power_off_w", default=values["power_off_w"]): number(-20000, 20000, 50, "W"),
            vol.Required("power_on_minutes", default=values["power_on_minutes"]): number(0, 60, 1, "min"),
            vol.Required("power_off_minutes", default=values["power_off_minutes"]): number(0, 60, 1, "min"),
            vol.Required("control_enabled", default=values["control_enabled"]): selector.BooleanSelector(),
            vol.Required("apply_target", default=values["apply_target"]): selector.BooleanSelector(),
            vol.Required("minimum_off_minutes", default=values["minimum_off_minutes"]): number(3, 60, 1, "min"),
            vol.Required("permission_off_delay_minutes", default=values["permission_off_delay_minutes"]): number(0, 60, 1, "min"),
            vol.Required("minimum_mode_minutes", default=values["minimum_mode_minutes"]): number(5, 180, 1, "min"),
            vol.Required("adaptive_fan", default=values["adaptive_fan"]): selector.BooleanSelector(),
            vol.Required("fan_low_delta", default=values["fan_low_delta"]): number(0.1, 3, 0.1, "°C"),
            vol.Required("fan_medium_delta", default=values["fan_medium_delta"]): number(0.2, 5, 0.1, "°C"),
            vol.Required("fan_high_delta", default=values["fan_high_delta"]): number(0.3, 8, 0.1, "°C"),
            vol.Required("adaptive_setpoint", default=values["adaptive_setpoint"]): selector.BooleanSelector(),
            vol.Required("setpoint_gain", default=values["setpoint_gain"]): number(0, 2, 0.05),
            vol.Required("setpoint_max_trim", default=values["setpoint_max_trim"]): number(1, 6, 0.5, "°C"),
            vol.Required("adaptive_interval_minutes", default=values["adaptive_interval_minutes"]): number(2, 30, 1, "min"),
        }
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema), errors=errors)
