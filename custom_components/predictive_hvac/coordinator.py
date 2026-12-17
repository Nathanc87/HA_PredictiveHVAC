"""Collect observations, cache daily forecasts and produce recommendations."""
from __future__ import annotations

import asyncio
from datetime import datetime
import logging
from pathlib import Path
from zoneinfo import ZoneInfo

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (DEFAULTS, DOMAIN, FORECAST_MAX_AGE, FORECAST_SECONDS, INTERVAL,
                    SAMPLE_SECONDS)
from .forecast import KEYS, daily_forecast
from .history import export_csv, import_csv, merge_samples
from .model import Sample, celsius, predict

_LOGGER = logging.getLogger(__name__)

class HVACCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, config_entry=entry, name=entry.title,
                         update_interval=INTERVAL,
                         request_refresh_debouncer=Debouncer(hass, _LOGGER, cooldown=30, immediate=True))
        self.entry = entry
        self.zone = ZoneInfo(hass.config.time_zone)
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.samples: list[Sample] = []
        self.lock = asyncio.Lock()
        self.forecast_items = []
        self.forecast_at = None
        self.last_attempt = None
        self.forecast_failed = False
        self.file_status = "No import/export performed"

    @property
    def settings(self):
        return {**DEFAULTS, **self.entry.data, **self.entry.options}

    async def async_load(self):
        data = await self.store.async_load()
        if data:
            self.samples = merge_samples([], [Sample(**s) for s in data.get("samples", [])],
                                         dt_util.utcnow().timestamp())

    async def async_save(self):
        await self.store.async_save({"samples": [s.to_dict() for s in self.samples]})

    async def _async_forecast(self, weather, now):
        ts = now.timestamp()
        if self.last_attempt is None or ts - self.last_attempt >= FORECAST_SECONDS:
            self.last_attempt = ts
            try:
                async with asyncio.timeout(15):
                    reply = await self.hass.services.async_call(
                        "weather", "get_forecasts",
                        {"entity_id": self.entry.data["weather"], "type": "daily"},
                        blocking=True, return_response=True,
                    )
                items = reply.get(self.entry.data["weather"], {}).get("forecast", [])
                if not isinstance(items, list) or not items:
                    raise HomeAssistantError("No daily forecast returned")
                self.forecast_items = items
                self.forecast_at = ts
                self.forecast_failed = False
            except (TimeoutError, HomeAssistantError, ValueError, TypeError, AttributeError) as err:
                self.forecast_failed = True
                _LOGGER.debug("Daily forecast unavailable: %s", err)
        age = None if self.forecast_at is None else ts - self.forecast_at
        unit = weather.attributes.get("temperature_unit") if weather else None
        unit = unit or self.hass.config.units.temperature_unit
        if age is None or age > FORECAST_MAX_AGE:
            return dict.fromkeys(KEYS), "unavailable", None if age is None else round(age / 60)
        values = daily_forecast(self.forecast_items, now, self.zone, unit)
        status = "cached" if self.forecast_failed else "daily"
        if not any(value is not None for value in values.values()):
            status = "unavailable"
        return values, status, round(age / 60)

    async def _async_update_data(self):
        now = dt_util.now().astimezone(self.zone)
        settings = self.settings
        weather = self.hass.states.get(settings["weather"])
        forecast, forecast_status, age = await self._async_forecast(weather, now)
        # A service call can take several seconds. Read the actual source
        # states afterward so a newly available temperature is not missed.
        now = dt_util.now().astimezone(self.zone)
        ts = now.timestamp()
        inside = self.hass.states.get(settings["indoor"])
        weather = self.hass.states.get(settings["weather"])
        climate = self.hass.states.get(settings["climate"])
        indoor = celsius(inside.state, inside.attributes.get("unit_of_measurement")) if inside else None
        outdoor = None
        if weather and weather.state not in ("unknown", "unavailable"):
            outdoor = celsius(weather.attributes.get("temperature"),
                              weather.attributes.get("temperature_unit") or self.hass.config.units.temperature_unit)
        mode = climate.state if climate else "unknown"
        action = climate.attributes.get("hvac_action") if climate else None
        stable_since = climate.last_changed.timestamp() if climate else None
        async with self.lock:
            # Do not let a missing startup reading delay the first valid one.
            if indoor is not None and (not self.samples or self.samples[-1].indoor is None
                                       or ts - self.samples[-1].ts >= SAMPLE_SECONDS - 3):
                sample = Sample(ts, indoor, outdoor, mode, action, stable_since=stable_since, **forecast)
                self.samples = merge_samples(self.samples, [sample], ts)
                await self.async_save()
            result = await self.hass.async_add_executor_job(
                predict, list(self.samples), indoor, outdoor, now, forecast, settings, mode, self.zone
            )
        result.update(forecast, forecast_status=forecast_status, forecast_age_minutes=age,
                      ac_mode=mode, ac_action=action, file_status=self.file_status,
                      last_sample=None if not self.samples else datetime.fromtimestamp(self.samples[-1].ts, self.zone).isoformat())
        return result

    async def async_import(self):
        """Import from a fixed local path, never a remote URL or arbitrary service path."""
        path = Path(self.hass.config.path("predictive_hvac_import.csv"))
        try:
            incoming, rejected = await self.hass.async_add_executor_job(import_csv, path, self.zone)
            async with self.lock:
                before = len(self.samples)
                self.samples = merge_samples(self.samples, incoming, dt_util.utcnow().timestamp())
                await self.async_save()
                count = len(self.samples)
            self.file_status = f"Import read {len(incoming)} valid rows, {rejected} rejected; {count} retained ({count-before:+d} net)"
        except (OSError, ValueError) as err:
            self.file_status = f"Import failed: {err}"
            await self.async_request_refresh()
            raise HomeAssistantError(self.file_status) from err
        await self.async_request_refresh()

    async def async_export(self):
        filename = f"predictive_hvac_export_{self.entry.entry_id}.csv"
        path = Path(self.hass.config.path(filename))
        try:
            async with self.lock:
                await self.hass.async_add_executor_job(export_csv, path, list(self.samples))
            self.file_status = f"Exported {len(self.samples)} rows to {filename}"
        except OSError as err:
            self.file_status = f"Export failed: {err}"
            await self.async_request_refresh()
            raise HomeAssistantError(self.file_status) from err
        await self.async_request_refresh()
