"""Exercise actual service-call policy without a running HA appliance."""
import importlib
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

package = types.ModuleType("custom_components.predictive_hvac")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/predictive_hvac")]
sys.modules.setdefault(package.__name__, package)

from custom_components.predictive_hvac.configuration import bound_sources, configured_settings

# Mock only HA-specific imports; no actual device is ever contacted.
now = datetime(2026, 12, 17, 2, 0, tzinfo=timezone.utc)
ha = types.ModuleType("homeassistant")
exceptions = types.ModuleType("homeassistant.exceptions")
exceptions.HomeAssistantError = type("HomeAssistantError", (Exception,), {})
util = types.ModuleType("homeassistant.util")
dt = types.ModuleType("homeassistant.util.dt")
dt.utcnow = lambda: now
util.dt = dt
with patch.dict(sys.modules, {
    "homeassistant": ha, "homeassistant.exceptions": exceptions,
    "homeassistant.util": util, "homeassistant.util.dt": dt,
}):
    module = importlib.import_module("custom_components.predictive_hvac.controller")
    ClimateController = module.ClimateController

class State:
    def __init__(self, state, **attrs):
        self.state = state
        self.attributes = attrs
        self.last_changed = now - timedelta(hours=1)

class ActuatorControllerTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.entry = types.SimpleNamespace(data={
            "indoor": "sensor.room", "weather": "weather.home", "climate": "climate.ac",
            "permission": "binary_sensor.permission", "control_enabled": True,
            "adaptive_fan": True, "adaptive_setpoint": True,
            "comfort_min": 24.5, "comfort_max": 25.5,
        }, options={})
        self.climate = State("cool", hvac_modes=["heat", "cool", "off"],
                             current_temperature=28, temperature=24, min_temp=16,
                             max_temp=30, target_temp_step=1,
                             fan_modes=["quiet","low","medium","high","auto"], fan_mode="high")
        self.states = {"climate.ac": self.climate,
                       "sensor.room": State("25", unit_of_measurement="°C"),
                       "binary_sensor.permission": State("on")}
        self.calls = []
        self.clock = 1000
        self.on_call = None
        async def call(domain, service, data, blocking):
            self.calls.append((service, data))
            if service == "set_hvac_mode":
                self.climate.state = data["hvac_mode"]
            if service == "set_temperature":
                self.climate.attributes["temperature"] = data["temperature"]
            if service == "set_fan_mode":
                self.climate.attributes["fan_mode"] = data["fan_mode"]
            if self.on_call:
                self.on_call()
        config = types.SimpleNamespace(units=types.SimpleNamespace(temperature_unit="°C"))
        hass = types.SimpleNamespace(states=self.states, config=config,
                                     services=types.SimpleNamespace(async_call=call))
        co = types.SimpleNamespace(hass=hass, entry=self.entry,
            sources=bound_sources(configured_settings(self.entry)),
            data={"indoor":25, "mode":"idle", "preferred_mode":"cool",
                  "observed_at":now.timestamp()}, last_update_success=True,
            async_update_listeners=lambda: None)
        self.controller = ClimateController(co)
        self.controller.active = True
        self.monotonic = patch.object(module, "monotonic", side_effect=lambda: self.clock)
        self.monotonic.start()
        self.addCleanup(self.monotonic.stop)

    async def test_compensates_and_reduces_fan(self):
        await self.controller.async_tick()
        self.assertEqual(self.calls, [
            ("set_temperature", {"entity_id":"climate.ac","temperature":28.0}),
            ("set_fan_mode", {"entity_id":"climate.ac","fan_mode":"quiet"})])
        self.assertEqual(self.controller.snapshot()["desired_ac_setpoint"], 28)
        self.assertEqual(self.controller.snapshot()["ac_temperature_offset"], 3)

    async def test_disabled_controller_sends_no_commands(self):
        self.entry.options["control_enabled"] = False
        await self.controller.async_tick()
        self.assertEqual(self.calls, [])

    async def test_permission_off_stops_only(self):
        self.states["binary_sensor.permission"].state = "off"
        await self.controller.async_tick()
        self.assertEqual(self.calls, [("set_hvac_mode", {"entity_id":"climate.ac","hvac_mode":"off"})])

    async def test_permission_unknown_pauses_all_commands(self):
        self.states["binary_sensor.permission"].state = "unavailable"
        await self.controller.async_tick()
        self.assertEqual(self.calls, [])

    async def test_permission_revoked_during_setpoint_prevents_fan_command(self):
        self.on_call = lambda: setattr(self.states["binary_sensor.permission"], "state", "off")
        await self.controller.async_tick()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][0], "set_temperature")
        await self.controller.async_tick()
        self.assertEqual(self.calls[-1][1]["hvac_mode"], "off")

    async def test_independent_adjustment_rate_limit(self):
        await self.controller.async_tick()
        self.calls.clear()
        self.states["sensor.room"].state = "28"
        self.climate.attributes["current_temperature"] = 28
        self.clock += 30
        await self.controller.async_tick()
        self.assertEqual(self.calls, [])
        self.clock += 150
        await self.controller.async_tick()
        self.assertEqual([name for name, _ in self.calls], ["set_temperature", "set_fan_mode"])
        self.assertEqual(self.calls[-1][1]["fan_mode"], "high")

    async def test_invalid_room_data_sends_no_adaptive_commands(self):
        self.states["sensor.room"].state = "unavailable"
        await self.controller.async_tick()
        self.assertEqual(self.calls, [])
