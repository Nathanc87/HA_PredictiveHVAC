"""Collect observations, cache daily forecasts and produce recommendations."""
from __future__ import annotations

import asyncio
from datetime import datetime
from dataclasses import replace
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
from .forecast import KEYS, daily_forecast, combine_forecasts, outdoor_temperature, hourly_forecast, combine_hourly
from .configuration import bound_sources, configured_settings, profile_key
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
        self.sources = bound_sources(configured_settings(entry))
        self.profile = profile_key(self.sources)
        self.profiles = {}
        self.samples: list[Sample] = []
        self.controller = None
        self.reload_pending = False
        self.lock = asyncio.Lock()
        # Separate cache/timeout/failure state for each configured provider.
        self.forecast_cache = {}
        self.file_status = "Automatic CSV backup: /config/predictive_hvac_integration.csv"

    @property
    def settings(self):
        return {**configured_settings(self.entry), **self.sources}

    async def async_load(self):
        data = await self.store.async_load()
        if data:
            profiles = data.get("profiles")
            if profiles is None:
                # v0.2.x stored one sample list, associated with the originally
                # configured source entities. Preserve it on upgrade.
                profiles = {profile_key(self.entry.data): data.get("samples", [])}
            now = dt_util.utcnow().timestamp()
            self.profiles = {key: merge_samples([], [Sample(**s) for s in rows], now)
                             for key, rows in profiles.items()}
            self.samples = self.profiles.get(self.profile, [])
        await self._async_backup_csv()

    async def _async_backup_csv(self):
        """Atomically mirror learning samples to a human-readable CSV."""
        path = Path(self.hass.config.path("predictive_hvac_integration.csv"))
        try:
            await self.hass.async_add_executor_job(export_csv, path, list(self.samples))
        except OSError:
            _LOGGER.exception("Unable to update Predictive HVAC CSV backup at %s", path)
            self.file_status = "Automatic CSV backup failed; see Home Assistant logs"

    async def async_save(self):
        self.profiles[self.profile] = self.samples
        now = dt_util.utcnow().timestamp()
        self.profiles = {key: merge_samples([], rows, now) for key, rows in self.profiles.items()}
        await self.store.async_save({"profiles": {
            key: [s.to_dict() for s in rows] for key, rows in self.profiles.items() if rows
        }})
        await self._async_backup_csv()

    async def _async_provider_forecast(self, entity_id, now):
        ts = now.timestamp()
        provider = {"entity_id": entity_id, "values": dict.fromkeys(KEYS),
                    "status": "unavailable", "age_minutes": None,
                    "hourly": [], "hourly_status": "unavailable"}
        weather = self.hass.states.get(entity_id)
        available = weather is not None and weather.state not in ("unknown", "unavailable")
        unit = (weather.attributes.get("temperature_unit") if weather else None) or self.hass.config.units.temperature_unit
        for kind in ("daily", "hourly"):
            cache = self.forecast_cache.setdefault((entity_id, kind), {
                "items": [], "at": None, "attempt": None, "failed": False, "unit": None,
            })
            if not available:
                cache["failed"] = True
                cache["attempt"] = None
            elif cache["attempt"] is None or ts - cache["attempt"] >= FORECAST_SECONDS:
                cache["attempt"] = ts
                try:
                    async with asyncio.timeout(15):
                        reply = await self.hass.services.async_call(
                            "weather", "get_forecasts",
                            {"entity_id": entity_id, "type": kind},
                            blocking=True, return_response=True,
                        )
                    items = reply.get(entity_id, {}).get("forecast", [])
                    if not isinstance(items, list) or not items:
                        raise HomeAssistantError("No forecast returned")
                    cache.update(items=items, at=ts, failed=False, unit=unit)
                except (TimeoutError, HomeAssistantError, ValueError, TypeError, AttributeError) as err:
                    cache["failed"] = True
                    _LOGGER.debug("%s forecast unavailable for %s: %s", kind, entity_id, err)
            age = None if cache["at"] is None else max(0, ts - cache["at"])
            if age is None or age > FORECAST_MAX_AGE:
                continue
            if kind == "daily":
                values = daily_forecast(cache["items"], now, self.zone, cache["unit"])
                provider["values"] = values
                if any(v is not None for v in values.values()):
                    provider["status"] = "cached" if cache["failed"] else "daily"
                    provider["age_minutes"] = round(age / 60)
            else:
                points = hourly_forecast(cache["items"], now, cache["unit"])
                provider["hourly"] = points
                if points:
                    provider["hourly_status"] = "cached" if cache["failed"] else "hourly"
        return provider

    async def _async_forecast(self, now):
        providers = await asyncio.gather(*(
            self._async_provider_forecast(entity_id, now)
            for entity_id in self.sources["weather_entities"]
        ))
        forecast, status, age, contributors = combine_forecasts(providers, self.sources["weather_strategy"])
        hourly = combine_hourly(providers, self.sources["weather_strategy"], now)
        return forecast, status, age, contributors, providers, hourly

    async def _async_update_data(self):
        if self.reload_pending and self.data is not None:
            return self.data
        now = dt_util.now().astimezone(self.zone)
        settings = self.settings
        forecast, forecast_status, age, contributors, providers, hourly = await self._async_forecast(now)
        # A service call can take several seconds. Read the actual source
        # states afterward so a newly available temperature is not missed.
        now = dt_util.now().astimezone(self.zone)
        ts = now.timestamp()
        inside = self.hass.states.get(settings["indoor"])
        climate = self.hass.states.get(settings["climate"])
        indoor = celsius(inside.state, inside.attributes.get("unit_of_measurement")) if inside else None
        outdoor, outdoor_sources = outdoor_temperature(
            self.hass.states, settings["outdoor_sensor"], settings["weather_entities"],
            settings["weather_strategy"], self.hass.config.units.temperature_unit,
        )
        mode = climate.state if climate else "unknown"
        action = climate.attributes.get("hvac_action") if climate else None
        stable_since = climate.last_changed.timestamp() if climate else None
        async with self.lock:
            # Do not let a missing startup reading delay the first valid one.
            sampled = indoor is not None and (not self.samples or self.samples[-1].indoor is None
                                               or ts - self.samples[-1].ts >= SAMPLE_SECONDS - 3)
            if sampled:
                sample = Sample(ts, indoor, outdoor, mode, action, stable_since=stable_since, **forecast)
                self.samples = merge_samples(self.samples, [sample], ts)
            result = await self.hass.async_add_executor_job(
                predict, list(self.samples), indoor, outdoor, now, {**forecast, 'hourly': hourly}, settings, mode, self.zone
            )
            if sampled:
                # Save the forecast as issued at this timestamp. Never
                # reconstruct past forecasts from future measurements.
                self.samples[-1] = replace(self.samples[-1], **{
                    key: result[key] for key in ("predicted_1h", "predicted_2h", "predicted_4h")
                })
                await self.async_save()
        control = self.controller.snapshot() if self.controller else {
            "control_enabled": settings["control_enabled"], "permission_state": "unknown",
            "control_status": "Control not initialized",
        }
        result.update(control, observed_at=ts, forecast_status=forecast_status, forecast_age_minutes=age,
                      weather_strategy=settings["weather_strategy"], weather_sources=providers,
                      forecast_contributors=contributors, outdoor_sources=outdoor_sources, hourly_forecast=hourly,
                      **forecast, ac_mode=mode, ac_action=action, file_status=self.file_status,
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
