"""Pure adaptive actuator tests."""
from pathlib import Path
import sys
import types
import unittest

package = types.ModuleType("custom_components.predictive_hvac")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/predictive_hvac")]
sys.modules.setdefault(package.__name__, package)

from custom_components.predictive_hvac.adaptive import (
    ADAPTIVE_DEFAULTS, adaptive_setpoint, directional_demand, fan_tier,
    quantized_setpoint, smooth_offset, supported_fan, valid_adaptive_options,
)

class AdaptiveTest(unittest.TestCase):
    def test_opt_in_and_limits(self):
        self.assertFalse(ADAPTIVE_DEFAULTS["adaptive_fan"])
        self.assertFalse(ADAPTIVE_DEFAULTS["adaptive_setpoint"])
        self.assertTrue(valid_adaptive_options(ADAPTIVE_DEFAULTS))
        for bad in ({"fan_medium_delta": .4}, {"fan_high_delta": 1.1},
                    {"setpoint_gain": float("nan")}, {"setpoint_max_trim": 7},
                    {"adaptive_interval_minutes": 1}):
            self.assertFalse(valid_adaptive_options(ADAPTIVE_DEFAULTS | bad))

    def test_demand_in_mode_direction(self):
        self.assertEqual(directional_demand(27, 25, "cool"), 2)
        self.assertEqual(directional_demand(23, 25, "heat"), 2)
        self.assertEqual(directional_demand(27, 25, "heat"), 0)
        self.assertEqual(directional_demand(23, 25, "cool"), 0)

    def test_fan_thresholds(self):
        t = (.4, 1, 2)
        for demand, tier in ((0, 0), (.399, 0), (.4, 1), (.99, 1),
                             (1, 2), (1.99, 2), (2, 3), (10, 3)):
            self.assertEqual(fan_tier(demand, t), tier)

    def test_fan_hysteresis(self):
        t = (.4, 1, 2)
        self.assertEqual(fan_tier(1.93, t, 3), 3)
        self.assertEqual(fan_tier(1.8, t, 3), 2)
        self.assertEqual(fan_tier(2.08, t, 2), 2)
        self.assertEqual(fan_tier(2.2, t, 2), 3)
        self.assertEqual(fan_tier(.1, t, 3), 0)

    def test_fan_uses_actual_capabilities(self):
        self.assertEqual(supported_fan(0, ["auto", "quiet", "low", "medium", "high"]), "quiet")
        self.assertEqual(supported_fan(0, ["auto", "low", "high"]), "low")
        self.assertEqual(supported_fan(2, ["LOW", "HIGH"]), "LOW")
        self.assertEqual(supported_fan(3, ["auto"]), "auto")
        self.assertEqual(supported_fan(3, ["custom"], "custom"), "custom")
        self.assertIsNone(supported_fan(3, ["other"]))

    def test_offset_compensation(self):
        self.assertEqual(adaptive_setpoint(25, 25, 3, .75, 4), 28)
        self.assertLess(adaptive_setpoint(27, 25, 0, .75, 4), 25)
        self.assertGreater(adaptive_setpoint(23, 25, 0, .75, 4), 25)
        self.assertEqual(adaptive_setpoint(25, 25, None, .75, 4), 25)
        self.assertEqual(adaptive_setpoint(35, 25, -5, .75, 4), 21)
        self.assertEqual(adaptive_setpoint(15, 25, 5, .75, 4), 29)

    def test_offset_smoothing(self):
        self.assertEqual(smooth_offset(None, 3, 0, 4), 3)
        self.assertEqual(smooth_offset(None, 9, 0, 4), 4)
        self.assertAlmostEqual(smooth_offset(1, 3, 600, 4), 2.26424, places=4)
        self.assertIsNone(smooth_offset(3, None, 600, 4))

    def test_native_step_and_limits(self):
        q = quantized_setpoint
        self.assertEqual(q(28, 25, 4, "°C", 16, 30, 1), 28)
        self.assertEqual(q(29.9, 25.5, 4, "°C", 16, 30, 1), 29)
        self.assertEqual(q(21, 25.5, 4, "°C", 16, 30, 1), 22)
        self.assertEqual(q(35, 29, 4, "°C", 16, 30, 1), 30)
        self.assertEqual(q(25.4, 25, 4, "°C", 16, 30, .5), 25.5)
        self.assertEqual(q(25, 25, 4, "°F", 60, 86, 1), 77)
        self.assertIsNone(q(25, 25, 4, "°C", None, 30, 1))
        self.assertIsNone(q(25, 25, 1, "°C", 10, 15, 1))

    def test_quantization_hysteresis(self):
        q = quantized_setpoint
        self.assertEqual(q(25.6, 25, 4, "°C", 16, 30, 1, 25), 25)
        self.assertEqual(q(25.7, 25, 4, "°C", 16, 30, 1, 25), 26)
        self.assertEqual(q(25.4, 25, 4, "°C", 16, 30, 1, 26), 26)
        self.assertEqual(q(25.3, 25, 4, "°C", 16, 30, 1, 26), 25)
