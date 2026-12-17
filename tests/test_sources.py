"""Regression tests for source availability and meaningful refresh triggers."""
from pathlib import Path
import sys
import types
import unittest

package = types.ModuleType("custom_components.predictive_hvac")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/predictive_hvac")]
sys.modules.setdefault(package.__name__, package)
from custom_components.predictive_hvac.sources import source_changed

def state(value, **attributes):
    return types.SimpleNamespace(state=value, attributes=attributes)

class SourceTest(unittest.TestCase):
    def test_late_indoor_sensor_and_recovery(self):
        valid = state("25.93", unit_of_measurement="°C")
        self.assertTrue(source_changed("indoor", None, valid))
        self.assertTrue(source_changed("indoor", state("unavailable", unit_of_measurement="°C"), valid))
        self.assertTrue(source_changed("indoor", valid, state("unknown", unit_of_measurement="°C")))

    def test_temperature_and_unit_changes(self):
        old = state("25.93", unit_of_measurement="°C")
        self.assertTrue(source_changed("indoor", old, state("26", unit_of_measurement="°C")))
        self.assertTrue(source_changed("indoor", old, state("25.93", unit_of_measurement="°F")))
        self.assertFalse(source_changed("indoor", old, state("25.93", unit_of_measurement="°C", battery=90)))

    def test_weather_temperature_changes(self):
        old = state("sunny", temperature=33.2, temperature_unit="°C")
        self.assertTrue(source_changed("weather", old, state("sunny", temperature=34, temperature_unit="°C")))
        self.assertFalse(source_changed("weather", old, state("sunny", temperature=33.2, temperature_unit="°C", humidity=80)))

    def test_climate_action_changes(self):
        self.assertTrue(source_changed("climate", state("cool", hvac_action="idle"), state("cool", hvac_action="cooling")))
        self.assertTrue(source_changed("climate", None, state("off")))
        self.assertFalse(source_changed("climate", state("off"), state("off", temperature=25)))
