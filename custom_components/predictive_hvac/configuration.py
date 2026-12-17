"""Shared option defaults and source/profile identities."""
from __future__ import annotations

import hashlib
import json

from .const import DEFAULTS
from .adaptive import ADAPTIVE_DEFAULTS

SOURCE_KEYS = ("indoor", "weather", "climate")
CONTROL_DEFAULTS = {
    "permission": "",
    "control_enabled": False,
    "minimum_off_minutes": 5,
    "minimum_mode_minutes": 30,
    "apply_target": True,
    "fan_mode": "",
    "swing_mode": "",
    **ADAPTIVE_DEFAULTS,
}
CONFIG_DEFAULTS = {**DEFAULTS, **CONTROL_DEFAULTS}


def configured_settings(entry):
    return {**CONFIG_DEFAULTS, **entry.data, **entry.options}


def bound_sources(settings):
    return {key: settings.get(key, "") for key in (*SOURCE_KEYS, "permission")}


def profile_key(settings):
    # Gate changes must not reset the thermal model. A changed measurement,
    # weather or HVAC source gets its own learning history.
    values = [settings.get(key, "") for key in SOURCE_KEYS]
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()[:20]


def source_reconfigured(old, new):
    return bound_sources(old) != bound_sources(new)
