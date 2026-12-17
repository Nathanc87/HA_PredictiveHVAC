"""Exercise the real coordinator forecast cache with mocked HA services."""
import importlib
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

package=types.ModuleType("custom_components.predictive_hvac")
package.__path__=[str(Path(__file__).resolve().parents[1]/"custom_components/predictive_hvac")]
sys.modules.setdefault(package.__name__,package)
mock_modules={name:types.ModuleType(name) for name in (
    "homeassistant","homeassistant.exceptions","homeassistant.helpers",
    "homeassistant.helpers.debounce","homeassistant.helpers.storage",
    "homeassistant.helpers.update_coordinator","homeassistant.util","homeassistant.util.dt",
)}
mock_modules["homeassistant.exceptions"].HomeAssistantError=type("HomeAssistantError",(Exception,),{})
mock_modules["homeassistant.helpers.debounce"].Debouncer=object
mock_modules["homeassistant.helpers.storage"].Store=object
mock_modules["homeassistant.helpers.update_coordinator"].DataUpdateCoordinator=object
mock_modules["homeassistant.util"].dt=mock_modules["homeassistant.util.dt"]
with patch.dict(sys.modules,mock_modules):
    module=importlib.import_module("custom_components.predictive_hvac.coordinator")
    HVACCoordinator=module.HVACCoordinator

class WeatherCacheTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.zone=ZoneInfo("Australia/Perth")
        self.now=datetime(2026,12,17,12,tzinfo=self.zone)
        self.co=object.__new__(HVACCoordinator)
        self.co.zone=self.zone
        self.co.forecast_cache={}
        self.co.sources={"weather_entities":["weather.a","weather.b"],"weather_strategy":"average"}
        self.fail=set()
        self.temp={"weather.a":30,"weather.b":34}
        self.calls=[]
        def state():
            return types.SimpleNamespace(state="sunny",attributes={"temperature_unit":"°C"})
        self.states={id:state() for id in self.temp}
        async def call(domain, action, data, **kwargs):
            id=data["entity_id"]
            self.calls.append(id)
            if id in self.fail:
                raise module.HomeAssistantError("no daily forecast")
            return {id:{"forecast":[{"datetime":"2026-12-17T00:00:00","temperature":self.temp[id],"templow":15}]}}
        self.co.hass=types.SimpleNamespace(states=self.states,services=types.SimpleNamespace(async_call=call),
            config=types.SimpleNamespace(units=types.SimpleNamespace(temperature_unit="°C")))

    async def test_failed_provider_never_blocks_available_forecast(self):
        self.fail.add("weather.a")
        f,status,_,_,details=await self.co._async_forecast(self.now)
        self.assertEqual(f["high_today"],34)
        self.assertEqual(status,"daily")
        self.assertEqual([p["status"] for p in details],["unavailable","daily"])

    async def test_independent_cache_throttle_and_recovery(self):
        f,_,_,_,_=await self.co._async_forecast(self.now)
        self.assertEqual(f["high_today"],32)
        await self.co._async_forecast(self.now+timedelta(minutes=5))
        self.assertEqual(len(self.calls),2)
        self.fail.add("weather.a")
        f,status,_,_,details=await self.co._async_forecast(self.now+timedelta(minutes=31))
        self.assertEqual(f["high_today"],34)
        self.assertEqual(status,"daily")
        self.assertEqual(details[0]["status"],"cached")
        self.fail.clear()
        f,_,_,_,_=await self.co._async_forecast(self.now+timedelta(minutes=62))
        self.assertEqual(f["high_today"],32)

    async def test_expired_cache_never_used(self):
        await self.co._async_forecast(self.now)
        self.fail.update(self.temp)
        f,status,_,_,_=await self.co._async_forecast(self.now+timedelta(minutes=121))
        self.assertIsNone(f["high_today"])
        self.assertEqual(status,"unavailable")

    async def test_provider_recovers_immediately_after_unavailable(self):
        await self.co._async_forecast(self.now)
        self.states["weather.a"].state="unavailable"
        _,_,_,_,details=await self.co._async_forecast(self.now+timedelta(minutes=1))
        self.assertEqual(details[0]["status"],"cached")
        self.states["weather.a"].state="sunny"
        self.temp["weather.a"]=36
        f,_,_,_,details=await self.co._async_forecast(self.now+timedelta(minutes=2))
        self.assertEqual(f["high_today"],35)
        self.assertEqual(details[0]["status"],"daily")
        self.assertEqual(self.calls.count("weather.a"),2)
        self.assertEqual(self.calls.count("weather.b"),1)
