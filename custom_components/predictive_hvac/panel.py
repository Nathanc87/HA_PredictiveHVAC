"""Admin-only backend for the Predictive HVAC sidebar."""
from __future__ import annotations

from math import isfinite

import voluptuous as vol
from homeassistant.components import panel_custom, websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import DOMAIN, DEFAULTS, PANEL_URL, VERSION
from .configuration import CONTROL_DEFAULTS, SOURCE_KEYS, configured_settings, source_reconfigured, normalize_sources
from .validation import validate_sources, validate_control


def register_commands(hass):
    for command in (ws_snapshot, ws_settings, ws_configuration, ws_csv):
        websocket_api.async_register_command(hass, command)


async def async_register_sidebar(hass):
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="predictive-hvac-panel",
        frontend_url_path="predictive-hvac",
        sidebar_title="Predictive HVAC",
        sidebar_icon="mdi:home-thermometer-outline",
        module_url=f"{PANEL_URL}?v={VERSION}",
        config={},
        require_admin=True,
    )


def _is_admin(connection, msg):
    if connection.user.is_admin:
        return True
    connection.send_error(msg["id"], "unauthorized", "Administrator access is required")
    return False


def _entries(hass):
    return [entry for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.state == ConfigEntryState.LOADED and getattr(entry, "runtime_data", None) is not None]


def _get_entry(hass, connection, msg):
    if not _is_admin(connection, msg):
        return None
    entry = next((entry for entry in _entries(hass) if entry.entry_id == msg["entry_id"]), None)
    if entry is None:
        connection.send_error(msg["id"], "not_found", "Predictive HVAC entry is not loaded")
    return entry


def _entry_description(hass, entry):
    sensor = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_mode")
    return {"entry_id": entry.entry_id, "name": entry.title, "mode_entity": sensor}


def _settings(coordinator):
    return {key: coordinator.settings[key] for key in DEFAULTS}


def _history(samples, now, hours):
    cutoff = now - hours * 3600
    return [[s.ts, s.indoor, s.outdoor, s.mode, s.predicted_1h, s.predicted_2h, s.predicted_4h]
            for s in samples if cutoff <= s.ts <= now + 60]


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel_snapshot",
    vol.Optional("entry_id"): str,
    vol.Optional("hours", default=24): vol.In((24, 72, 168)),
})
@websocket_api.async_response
async def ws_snapshot(hass, connection, msg):
    """List available entries and fetch bounded, local historical measurements."""
    if not _is_admin(connection, msg):
        return
    entries = _entries(hass)
    reply = {"entries": [_entry_description(hass, e) for e in entries],
             "time_zone": hass.config.time_zone, "version": VERSION}
    requested = msg.get("entry_id")
    entry = next((e for e in entries if e.entry_id == requested), None) if requested else next(iter(entries), None)
    if requested and entry is None:
        connection.send_error(msg["id"], "not_found", "Predictive HVAC entry is not loaded")
        return
    if entry is not None:
        c = entry.runtime_data
        now = dt_util.utcnow().timestamp()
        async with c.lock:
            reply["selected"] = {
                **_entry_description(hass, entry),
                "settings": _settings(c),
                "sources": {key: c.sources[key] for key in SOURCE_KEYS},
                "configuration": {key: configured_settings(entry)[key] for key in (*SOURCE_KEYS, *CONTROL_DEFAULTS)},
                "control": c.controller.snapshot(),
                "current": dict(c.data or {}) | c.controller.snapshot(),
                "history": _history(c.samples, now, msg["hours"]),
                "history_hours": msg["hours"],
                "history_end": now,
                "history_start": now - msg["hours"] * 3600,
                "first_sample": c.samples[0].ts if c.samples else None,
            }
    connection.send_result(msg["id"], reply)


def _number(low, high):
    return vol.All(vol.Coerce(float), vol.Range(min=low, max=high))


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel_settings",
    vol.Required("entry_id"): str,
    vol.Required("comfort_min"): _number(16, 30),
    vol.Required("comfort_max"): _number(16, 30),
    vol.Required("horizon"): vol.In((1, 2, 3, 4)),
    vol.Required("prediction_margin"): _number(0, 2),
})
@websocket_api.async_response
async def ws_settings(hass, connection, msg):
    """Validate and persist the entire comfort band atomically."""
    entry = _get_entry(hass, connection, msg)
    if entry is None:
        return
    values = {key: msg[key] for key in DEFAULTS}
    if any(not isfinite(value) for value in values.values()) or values["comfort_max"] - values["comfort_min"] < 0.5:
        connection.send_error(msg["id"], "invalid_limits", "Maximum must be at least 0.5 °C above minimum")
        return
    hass.config_entries.async_update_entry(entry, options={**entry.options, **values})
    await entry.runtime_data.async_request_refresh()
    connection.send_result(msg["id"], _settings(entry.runtime_data))


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel_configuration",
    vol.Required("entry_id"): str,
    vol.Required("indoor"): str,
    vol.Optional("weather"): str,  # v0.4 cached clients
    vol.Optional("weather_entities"): [str],
    vol.Optional("weather_strategy"): vol.In(("average", "priority")),
    vol.Optional("outdoor_sensor"): str,
    vol.Required("climate"): str,
    vol.Required("permission"): str,
    vol.Optional("permission_type"): vol.In(("binary", "power")),
    vol.Optional("power_sensor"): str,
    vol.Optional("power_on_w"): _number(-20000, 20000),
    vol.Optional("power_off_w"): _number(-20000, 20000),
    vol.Optional("power_on_minutes"): vol.All(vol.Coerce(int), vol.Range(min=0, max=60)),
    vol.Optional("power_off_minutes"): vol.All(vol.Coerce(int), vol.Range(min=0, max=60)),
    vol.Required("control_enabled"): bool,
    vol.Required("minimum_off_minutes"): vol.All(vol.Coerce(int), vol.Range(min=3, max=60)),
    vol.Optional("permission_off_delay_minutes"): vol.All(vol.Coerce(int), vol.Range(min=0, max=60)),
    vol.Required("minimum_mode_minutes"): vol.All(vol.Coerce(int), vol.Range(min=5, max=180)),
    vol.Required("apply_target"): bool,
    vol.Required("fan_mode"): str,
    vol.Required("swing_mode"): str,
    # Optional fields preserve compatibility with an older cached panel.
    vol.Optional("adaptive_fan"): bool,
    vol.Optional("fan_low_delta"): _number(0.1, 3),
    vol.Optional("fan_medium_delta"): _number(0.2, 5),
    vol.Optional("fan_high_delta"): _number(0.3, 8),
    vol.Optional("adaptive_setpoint"): bool,
    vol.Optional("setpoint_gain"): _number(0, 2),
    vol.Optional("setpoint_max_trim"): _number(1, 6),
    vol.Optional("adaptive_interval_minutes"): vol.All(vol.Coerce(int), vol.Range(min=2, max=30)),
})
@websocket_api.async_response
async def ws_configuration(hass, connection, msg):
    """Persist connections/control. A source change always disarms control."""
    entry = _get_entry(hass, connection, msg)
    if entry is None:
        return
    current = configured_settings(entry)
    values = {key: msg.get(key, current[key]) for key in (*SOURCE_KEYS, *CONTROL_DEFAULTS)}
    if "weather_entities" not in msg and "weather" in msg:
        if len(current["weather_entities"]) > 1:
            connection.send_error(msg["id"], "invalid_weather", "Refresh the sidebar before editing multiple weather sources")
            return
        values["weather_entities"] = [msg["weather"]]
    values.update(normalize_sources(values))
    changed = source_reconfigured(current, values)
    if changed:
        values["control_enabled"] = False
    merged = {**current, **values}
    error = validate_sources(hass, entry, merged) or validate_control(hass, merged)
    if error:
        connection.send_error(msg["id"], error[0], error[1])
        return
    hass.config_entries.async_update_entry(entry, options={**entry.options, **values})
    connection.send_result(msg["id"], {"configuration": values, "reloading": changed})


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel_csv",
    vol.Required("entry_id"): str,
    vol.Required("action"): vol.In(("import", "export")),
})
@websocket_api.async_response
async def ws_csv(hass, connection, msg):
    """Use the existing fixed-path local import/export controls."""
    entry = _get_entry(hass, connection, msg)
    if entry is None:
        return
    coordinator = entry.runtime_data
    try:
        if msg["action"] == "import":
            await coordinator.async_import()
        else:
            await coordinator.async_export()
    except (HomeAssistantError, OSError, ValueError) as err:
        connection.send_error(msg["id"], "csv_error", str(err))
        return
    connection.send_result(msg["id"], {"status": coordinator.file_status})
