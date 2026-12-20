"""Shared option defaults and source/profile identities."""
from __future__ import annotations

import hashlib
import json

from .const import DEFAULTS
from .adaptive import ADAPTIVE_DEFAULTS

MAX_WEATHER_SOURCES = 10
SOURCE_KEYS = ("indoor", "weather_entities", "weather_strategy", "outdoor_sensor", "climate")
CONTROL_DEFAULTS = {
    "permission": "",
    "permission_type": "binary",
    "power_sensor": "",
    "power_on_w": 1000,
    "power_off_w": 100,
    "power_on_minutes": 5,
    "power_off_minutes": 5,
    "control_enabled": False,
    "solar_bypass": False,
    "minimum_off_minutes": 5,
    "permission_off_delay_minutes": 5,
    "minimum_mode_minutes": 30,
    "apply_target": True,
    "fan_mode": "",
    "swing_mode": "",
    **ADAPTIVE_DEFAULTS,
}
CONFIG_DEFAULTS = {**DEFAULTS, **CONTROL_DEFAULTS}


def weather_entities(settings):
    """Read both legacy single-source and new ordered multi-source settings."""
    raw = settings.get("weather_entities", settings.get("weather", ""))
    if isinstance(raw, str):
        raw = [raw] if raw else []
    if not isinstance(raw, (list, tuple)):
        return []
    # Retain ordering and ignore duplicate IDs, not unknown/unavailable states.
    return list(dict.fromkeys(entity for entity in raw if isinstance(entity, str) and entity))


def normalize_sources(settings):
    return {
        "indoor": settings.get("indoor", ""),
        "weather_entities": weather_entities(settings),
        "weather_strategy": settings.get("weather_strategy", "average"),
        "outdoor_sensor": settings.get("outdoor_sensor") or "",
        "climate": settings.get("climate", ""),
    }


def configured_settings(entry):
    values = {**CONFIG_DEFAULTS, **entry.data, **entry.options}
    return {**values, **normalize_sources(values)}


def bound_sources(settings):
    return {**normalize_sources(settings), "permission": settings.get("permission", ""),
            "power_sensor": settings.get("power_sensor", "")}


def source_entities(settings):
    """Flatten the weather list for HA's event subscriptions."""
    bound = bound_sources(settings)
    sources = {}
    for key in ("indoor", "outdoor_sensor", "climate", "permission", "power_sensor"):
        if bound[key]:
            sources[bound[key]] = key
    sources.update({entity: "weather" for entity in bound["weather_entities"]})
    return sources


def profile_key(settings):
    # Preserve the exact v0.3/v0.4 storage key for a legacy single weather
    # entity and no outdoor sensor. Changing the measurement profile retains
    # the original history; average source order has no effect.
    bound = normalize_sources(settings)
    weather = bound["weather_entities"]
    if len(weather) == 1 and not bound["outdoor_sensor"]:
        values = [bound["indoor"], weather[0], bound["climate"]]
    else:
        strategy = bound["weather_strategy"]
        values = [bound["indoor"], sorted(weather) if strategy == "average" else weather,
                  strategy, bound["outdoor_sensor"], bound["climate"]]
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()[:20]


def source_reconfigured(old, new):
    return bound_sources(old) != bound_sources(new)
