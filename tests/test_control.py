"""Permission precedence, compressor holds and profile isolation."""
from pathlib import Path
import sys
import types
import unittest

package = types.ModuleType("custom_components.predictive_hvac")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/predictive_hvac")]
sys.modules.setdefault(package.__name__, package)

from custom_components.predictive_hvac.control_logic import decide, target_in_native_unit
from custom_components.predictive_hvac.configuration import profile_key, source_reconfigured

class ControlTest(unittest.TestCase):
    def decide(self, **kwargs):
        default = dict(enabled=True, permission="on", current="off",
                       supported=["off", "heat", "cool", "heat_cool"], elapsed=1800,
                       recommended="cool", preferred="cool", prediction_ready=True,
                       min_off_minutes=5, min_mode_minutes=30)
        return decide(**(default | kwargs))

    def test_master_disabled_does_not_touch_ac(self):
        self.assertIsNone(self.decide(enabled=False, permission="off", current="cool").action)

    def test_permission_off_overrides_prediction_and_minimum_hold(self):
        self.assertEqual(self.decide(permission="off", current="heat", elapsed=0,
                                     prediction_ready=False).action, "off")
        self.assertIsNone(self.decide(permission="off", current="off").action)

    def test_unknown_permission_never_starts_or_stops(self):
        for state in ("off", "heat"):
            self.assertIsNone(self.decide(permission="unavailable", current=state).action)

    def test_on_permission_starts_even_when_idle(self):
        decision = self.decide(recommended="idle", preferred="heat")
        self.assertEqual((decision.action, decision.mode), ("start", "heat"))

    def test_min_off_and_missing_prediction(self):
        self.assertIsNone(self.decide(elapsed=299).action)
        self.assertEqual(self.decide(elapsed=300).action, "start")
        self.assertIsNone(self.decide(prediction_ready=False).action)

    def test_no_mode_reversal_until_hold_elapses(self):
        self.assertIsNone(self.decide(current="heat", elapsed=1799).action)
        self.assertEqual(self.decide(current="heat", elapsed=1800).mode, "cool")
        self.assertIsNone(self.decide(current="cool", recommended="idle", preferred="heat").action)

    def test_unsupported_and_unavailable_ac(self):
        self.assertIsNone(self.decide(supported=["off","heat"]).action)
        self.assertIsNone(self.decide(current="unavailable").action)
        self.assertIsNone(self.decide(current="heat", permission="off", supported=["heat","cool"]).action)

    def test_target_rounded_and_clamped(self):
        self.assertEqual(target_in_native_unit(24.5, "°C", 16, 30, 1),25)
        self.assertEqual(target_in_native_unit(23.5, "°C", 16, 30, .5),23.5)
        self.assertEqual(target_in_native_unit(24, "°F", 60, 86, 1),75)
        self.assertEqual(target_in_native_unit(40, "°C", 16, 30, 1),30)
        self.assertIsNone(target_in_native_unit(None,"°C",16,30,1))

    def test_profiles_isolate_changed_measurement_sources(self):
        original={"indoor":"sensor.a","weather":"weather.home","climate":"climate.ac","permission":"binary_sensor.a"}
        gate=original|{"permission":"binary_sensor.b"}
        climate=original|{"climate":"climate.other"}
        self.assertEqual(profile_key(original),profile_key(gate))
        self.assertNotEqual(profile_key(original),profile_key(climate))
        self.assertTrue(source_reconfigured(original,gate))
        self.assertFalse(source_reconfigured(original,original|{"control_enabled":True}))
