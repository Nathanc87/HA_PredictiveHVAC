"""Multi-provider aggregation, migration and temperature fallback."""
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import sys
import types
import unittest
from zoneinfo import ZoneInfo

package = types.ModuleType("custom_components.predictive_hvac")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/predictive_hvac")]
sys.modules.setdefault(package.__name__, package)

from custom_components.predictive_hvac.configuration import (
    bound_sources, configured_settings, profile_key, source_entities, source_reconfigured,
)
from custom_components.predictive_hvac.forecast import combine_forecasts, daily_forecast, outdoor_temperature
from custom_components.predictive_hvac.sources import source_changed

def provider(entity, status="daily", age=10, **values):
    return {"entity_id":entity,"status":status,"age_minutes":age,"values":values}

def state(value, **attrs):
    return types.SimpleNamespace(state=value, attributes=attrs)

class WeatherTest(unittest.TestCase):
    def test_legacy_configuration_and_profile_key(self):
        legacy = {"indoor":"sensor.room","weather":"weather.home","climate":"climate.ac"}
        expected = hashlib.sha256(json.dumps(["sensor.room","weather.home","climate.ac"],
                                  separators=(",",":")).encode()).hexdigest()[:20]
        entry=types.SimpleNamespace(data=legacy, options={})
        settings=configured_settings(entry)
        self.assertEqual(settings["weather_entities"],["weather.home"])
        self.assertEqual(settings["weather_strategy"],"average")
        self.assertEqual(settings["outdoor_sensor"],"")
        self.assertEqual(profile_key(settings),expected)
        self.assertFalse(source_reconfigured(legacy,settings))

    def test_weather_order_and_measurement_profile(self):
        one={"indoor":"sensor.room","weather_entities":["weather.one","weather.two"],"climate":"climate.ac"}
        reversed_order=one|{"weather_entities":["weather.two","weather.one"]}
        self.assertEqual(profile_key(one),profile_key(reversed_order))
        self.assertNotEqual(profile_key(one|{"weather_strategy":"priority"}),profile_key(reversed_order|{"weather_strategy":"priority"}))
        self.assertNotEqual(profile_key(one),profile_key(one|{"outdoor_sensor":"sensor.garden"}))
        self.assertTrue(source_reconfigured(one,one|{"outdoor_sensor":"sensor.garden"}))

    def test_new_options_override_legacy_weather(self):
        entry=types.SimpleNamespace(data={"weather":"weather.old"}, options={
            "weather_entities":["weather.two","weather.one","weather.two"],"outdoor_sensor":"sensor.outdoor"})
        self.assertEqual(configured_settings(entry)["weather_entities"],["weather.two","weather.one"])
        self.assertEqual(source_entities(configured_settings(entry)),{
            "weather.two":"weather","weather.one":"weather","sensor.outdoor":"outdoor_sensor"})
        self.assertTrue(source_changed("outdoor_sensor",state("26"),state("27")))

    def test_average_missing_fields_independently(self):
        forecast,status,age,contributors=combine_forecasts([
            provider("weather.a",high_today=30,low_today=None,low_tomorrow=0),
            provider("weather.b",age=15,high_today=32,low_today=15),
            provider("weather.c","unavailable",high_today=99)],"average")
        self.assertEqual(forecast,{"high_today":31,"low_today":15,"high_tomorrow":None,"low_tomorrow":0})
        self.assertEqual(status,"daily")
        self.assertEqual(age,15)
        self.assertEqual(contributors["low_today"],["weather.b"])

    def test_priority_fallback_per_field(self):
        sources=[provider("weather.a",high_today=31),provider("weather.b",high_today=33,low_today=15)]
        f,_,_,c=combine_forecasts(sources,"priority")
        self.assertEqual(f["high_today"],31)
        self.assertEqual(f["low_today"],15)
        self.assertEqual(c["high_today"],["weather.a"])

    def test_fresh_preferred_to_failed_cache(self):
        sources=[provider("weather.a","cached",age=60,high_today=39,low_today=15),
                 provider("weather.b",high_today=31)]
        for strategy in ("average","priority"):
            f,status,age,c=combine_forecasts(sources,strategy)
            self.assertEqual(f["high_today"],31)
            self.assertEqual(f["low_today"],15)
            self.assertEqual(status,"cached")
            self.assertEqual(age,60)
            self.assertEqual(c["high_today"],["weather.b"])

    def test_all_weather_unavailable(self):
        f,status,age,contributors=combine_forecasts([provider("weather.a","unavailable")],"average")
        self.assertTrue(all(v is None for v in f.values()))
        self.assertEqual(status,"unavailable")
        self.assertIsNone(age)
        self.assertFalse(any(contributors.values()))

    def test_normalize_provider_units_and_missing_low(self):
        zone=ZoneInfo("Australia/Perth");now=datetime(2026,12,17,12,tzinfo=zone)
        a=daily_forecast([{"datetime":"2026-12-17T00:00:00","temperature":86,"templow":None}],now,zone,"°F")
        b=daily_forecast([{"datetime":"2026-12-17T00:00:00","temperature":32,"templow":17}],now,zone,"°C")
        f,_,_,_=combine_forecasts([provider("weather.a",**a),provider("weather.b",**b)],"average")
        self.assertEqual(f["high_today"],31)
        self.assertEqual(f["low_today"],17)

    def test_local_temperature_wins_and_weather_fallback(self):
        states={"sensor.outside":state("86",unit_of_measurement="°F"),
                "weather.a":state("sunny",temperature=32,temperature_unit="°C"),
                "weather.b":state("sunny",temperature=86,temperature_unit="°F")}
        ids=["weather.a","weather.b"]
        self.assertEqual(outdoor_temperature(states,"sensor.outside",ids,"average","°C"),(30,["sensor.outside"]))
        states["sensor.outside"].state="unavailable"
        self.assertEqual(outdoor_temperature(states,"sensor.outside",ids,"average","°C"),(31,ids))
        self.assertEqual(outdoor_temperature(states,"sensor.outside",ids,"priority","°C"),(32,["weather.a"]))
        states["weather.a"].state="unavailable"
        self.assertEqual(outdoor_temperature(states,"sensor.outside",ids,"priority","°C"),(30,["weather.b"]))
        states["weather.b"].state="unknown"
        self.assertEqual(outdoor_temperature(states,"sensor.outside",ids,"average","°C"),(None,[]))
