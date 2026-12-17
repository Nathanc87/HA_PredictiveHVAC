"""Real Home Assistant entities for predictions and learning diagnostics."""
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfTemperature, EntityCategory

from .entity import HVACEntity

TEMPS = {
    "indoor": "Indoor temperature", "outdoor": "Outdoor temperature",
    "high_today": "Forecast high today", "low_today": "Forecast low today",
    "high_tomorrow": "Forecast high tomorrow", "low_tomorrow": "Forecast low tomorrow",
    "target": "Comfort target", "predicted_1h": "Predicted indoor 1h",
    "actual_ac_temperature": "AC sensor temperature", "actual_ac_setpoint": "Actual AC setpoint",
    "desired_ac_setpoint": "Desired AC setpoint",
    "predicted_2h": "Predicted indoor 2h", "predicted_4h": "Predicted indoor 4h",
}
OTHERS = {
    "mode": ("Recommended mode", None, "mdi:hvac"),
    "preferred_mode": ("Solar operating mode", None, "mdi:sun-thermometer"),
    "heat_score": ("Heat score", None, "mdi:fire"),
    "cool_score": ("Cool score", None, "mdi:snowflake"),
    "reason": ("Recommendation reason", None, "mdi:comment-text-outline"),
    "confidence": ("Learning confidence", None, "mdi:brain"),
    "learning_samples": ("Learning samples", None, "mdi:database"),
    "passive_samples": ("Passive learning intervals", None, "mdi:database-outline"),
    "heating_samples": ("Heating learning intervals", None, "mdi:fire"),
    "cooling_samples": ("Cooling learning intervals", None, "mdi:snowflake"),
    "similar_samples": ("Similar learning intervals", None, "mdi:chart-scatter-plot"),
    "passive_rate": ("Passive temperature rate", "°C/h", "mdi:chart-line"),
    "heat_rate": ("Observed heating rate", "°C/h", "mdi:thermometer-chevron-up"),
    "cool_rate": ("Observed cooling rate", "°C/h", "mdi:thermometer-chevron-down"),
    "temperature_change": ("Indoor temperature change", "°C", "mdi:thermometer-lines"),
    "temperature_change_minutes": ("Temperature change interval", "min", "mdi:timer-outline"),
    "forecast_status": ("Forecast status", None, "mdi:weather-partly-cloudy"),
    "forecast_age_minutes": ("Forecast age", "min", "mdi:timer-outline"),
    "outdoor_source": ("Outdoor temperature source", None, "mdi:weather-partly-cloudy"),
    "ac_mode": ("Actual HVAC mode", None, "mdi:air-conditioner"),
    "ac_action": ("Actual HVAC action", None, "mdi:air-conditioner"),
    "control_status": ("Control status", None, "mdi:thermostat-auto"),
    "permission_state": ("Run permission", None, "mdi:shield-check-outline"),
    "effective_permission": ("Effective run permission", None, "mdi:shield-check"),
    "actual_fan_mode": ("Actual fan mode", None, "mdi:fan"),
    "desired_fan_mode": ("Desired fan mode", None, "mdi:fan-auto"),
    "ac_temperature_offset": ("AC sensor temperature offset", "°C", "mdi:thermometer-lines"),
    "file_status": ("CSV status", None, "mdi:file-delimited-outline"),
    "last_sample": ("Last learning sample", None, "mdi:clock-outline"),
}

async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([HVACSensor(c, key, name, UnitOfTemperature.CELSIUS, "mdi:thermometer")
                        for key, name in TEMPS.items()] +
                       [HVACSensor(c, key, *description) for key, description in OTHERS.items()])

class HVACSensor(HVACEntity, SensorEntity):
    def __init__(self, coordinator, key, name, unit, icon):
        super().__init__(coordinator, key)
        self.key = key
        self._attr_name = name
        self._attr_icon = icon
        self._attr_native_unit_of_measurement = unit
        if key in TEMPS:
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_suggested_display_precision = 1
        elif key.endswith("_rate") or key in ("heat_score", "cool_score", "temperature_change"):
            self._attr_state_class = SensorStateClass.MEASUREMENT
        if key in ("file_status", "last_sample", "forecast_age_minutes"):
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        if self.key in ("control_status", "permission_state", "actual_ac_temperature", "actual_ac_setpoint",
                        "desired_ac_setpoint", "actual_fan_mode", "desired_fan_mode", "ac_temperature_offset",
                        "effective_permission") and self.coordinator.controller:
            return self.coordinator.controller.snapshot().get(self.key)
        if self.key == "outdoor_source":
            sources = self.coordinator.data.get("outdoor_sources") or []
            if len(sources) == 1:
                return sources[0]
            return f"Average of {len(sources)} weather sources" if sources else None
        return self.coordinator.data.get(self.key)

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        if self.key == "mode":
            # One stable source for the custom card, while all these values also
            # exist as ordinary sensors for native dashboards and automations.
            keys = (*TEMPS, "mode", "preferred_mode", "reason", "confidence", "heat_score",
                    "cool_score", "comfort_min", "comfort_max", "prediction_horizon",
                    "passive_rate", "heat_rate", "cool_rate", "learning_samples", "passive_samples",
                    "heating_samples", "cooling_samples", "similar_samples", "temperature_change",
                    "temperature_change_minutes", "forecast_status", "forecast_age_minutes",
                    "weather_strategy", "weather_sources", "forecast_contributors", "outdoor_sources", "hourly_forecast",
                    "ac_mode", "ac_action", "file_status", "last_sample", "observed_at")
            return ({key: data.get(key) for key in keys} | {"temperature_unit": "°C"}
                    | (self.coordinator.controller.snapshot() if self.coordinator.controller else {}))
        if self.key == "outdoor_source":
            return {"sources": data.get("outdoor_sources", [])}
        if self.key == "forecast_status":
            return {"strategy": data.get("weather_strategy"), "sources": data.get("weather_sources", []),
                    "contributors": data.get("forecast_contributors", {})}
        return None
