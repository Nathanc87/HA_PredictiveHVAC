"""Pure-model and legacy CSV regression tests; no Home Assistant install required."""
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

# Avoid executing HA's integration entry point for dependency-free unit tests.
package = types.ModuleType("custom_components.predictive_hvac")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/predictive_hvac")]
sys.modules[package.__name__] = package

from custom_components.predictive_hvac.const import DEFAULTS
from custom_components.predictive_hvac.forecast import daily_forecast
from custom_components.predictive_hvac.history import export_csv, import_csv, merge_samples
from custom_components.predictive_hvac.model import Sample, celsius, points_from, predict

ZONE = ZoneInfo("Australia/Perth")
NOW = datetime(2026, 12, 17, 10, tzinfo=ZONE)

class ModelTest(unittest.TestCase):
    def predict(self, indoor, outdoor, history=None, **kwargs):
        return predict(history or [], indoor, outdoor, NOW, kwargs.get("forecast", {}),
                       kwargs.get("settings", DEFAULTS), kwargs.get("mode", "off"), ZONE)

    def test_current_comfort_overrides_forecast(self):
        self.assertEqual(self.predict(22, 40)["mode"], "heat")
        self.assertEqual(self.predict(25, 5)["mode"], "cool")

    def test_predicts_hot_and_cold(self):
        hot = self.predict(23.5, 35, forecast={"high_today": 38})
        self.assertEqual(hot["mode"], "cool")
        self.assertGreater(hot["predicted_4h"], 24.25)
        self.assertEqual(self.predict(23.5, 12)["mode"], "heat")

    def test_idle_separate_from_direction(self):
        result = self.predict(23.5, 23.5)
        self.assertEqual(result["mode"], "idle")
        self.assertIn(result["preferred_mode"], ("heat", "cool"))

    def test_idle_direction_when_cold_outside(self):
        # A short horizon and generous forecast tolerance make this an idle case.
        result = self.predict(23.5, 22.6, settings={**DEFAULTS, "horizon": 1})
        self.assertEqual(result["mode"], "idle")
        self.assertEqual(result["preferred_mode"], "heat")

    def test_missing_data(self):
        result = self.predict(23.5, None)
        self.assertEqual(result["mode"], "idle")
        self.assertIsNone(result["predicted_4h"])
        self.assertEqual(result["confidence"], "indoor_only")
        self.assertEqual(self.predict(None, 30)["preferred_mode"], "unknown")

    def test_scores_bounded(self):
        result = self.predict(30, 48)
        self.assertLessEqual(result["cool_score"], 10)
        self.assertGreaterEqual(result["heat_score"], 0)

    def test_learning_uses_off_intervals_and_ignores_auto(self):
        base = NOW.timestamp() - 4 * 86400
        samples = [
            Sample(base, 23, 28, "off"),
            Sample(base + 900, 23.25, 28, "off"),
            Sample(base + 1800, 23.5, 28, "heat_cool"),
            Sample(base + 2700, 23.75, 28, "heat_cool"),
            Sample(base + 3600, 23.9, 28, "off"),
            Sample(base + 4500, 24, 28, "off", stable_since=base+4200),
            Sample(base + 9000, 24.2, 28, "off"),
        ]
        passive, heat, cool = points_from(samples, ZONE)
        self.assertEqual(len(passive), 1)
        self.assertEqual(passive[0].rate, 1.0)
        self.assertEqual(len(heat)+len(cool), 0)

    def test_learned_model_changes_prediction(self):
        history = []
        for days in range(5, 0, -1):
            start = NOW - timedelta(days=days, hours=1)
            for i in range(9):
                history.append(Sample(start.timestamp()+i*900, 23.5+i*0.2, 28.5+i*0.2, "off"))
        result = self.predict(23.5, 28.5, history)
        self.assertEqual(result["confidence"], "learned")
        self.assertGreater(result["passive_rate"], 0.5)
        self.assertGreater(result["predicted_1h"], self.predict(23.5, 28.5)["predicted_1h"])

    def test_change_recomputed_and_gap_rejected(self):
        samples = [Sample(NOW.timestamp()-900, 23, 24, "off"),
                   Sample(NOW.timestamp(), 23.2, 24, "off")]
        result = self.predict(23.2, 24, samples)
        self.assertEqual(result["temperature_change"], 0.2)
        self.assertEqual(result["temperature_change_minutes"], 15)
        samples[0] = Sample(NOW.timestamp()-3600, 23, 24, "off")
        self.assertIsNone(self.predict(23.2, 24, samples)["temperature_change"])

    def test_temperature_units(self):
        self.assertAlmostEqual(celsius(77, "°F"), 25)
        self.assertIsNone(celsius("unknown"))
        self.assertIsNone(celsius(float("nan")))

class ForecastTest(unittest.TestCase):
    def test_null_and_utc_dates(self):
        items = [
            {"datetime": "2026-12-18T00:00:00", "temperature": 20, "templow": 12},
            {"datetime": "2026-12-16T16:00:00+00:00", "temperature": 38, "templow": None},
        ]
        f = daily_forecast(items, NOW, ZONE, "°C")
        self.assertEqual(f["high_today"], 38)
        self.assertIsNone(f["low_today"])
        self.assertEqual(f["low_tomorrow"], 12)

    def test_missing_today_does_not_relabel_tomorrow(self):
        f = daily_forecast([{"datetime": "2026-12-18", "temperature": 20}], NOW, ZONE, "°C")
        self.assertIsNone(f["high_today"])
        self.assertEqual(f["high_tomorrow"], 20)

    def test_real_zero_preserved(self):
        f = daily_forecast([{"datetime": "2026-12-17", "temperature": 4, "templow": 0}], NOW, ZONE, "°C")
        self.assertEqual(f["low_today"], 0)

class CSVTest(unittest.TestCase):
    def test_import_and_export(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "input.csv"
            path.write_text("timestamp,indoor,outdoor,high,low,tomorrowhigh,tomorrowlow,change,state,action,mode\n"
                            "2026-12-17T08:00:00,23,26,35,0,30,12,22,off,None,HEAT,6,0\n"
                            "2026-12-17T08:15:00,23.2,27,35,-1,30,12,0,off,None,COOL,0,6\n"
                            "malformed,line\n")
            rows, bad = import_csv(path, ZONE)
            self.assertEqual(bad, 1)
            self.assertEqual(len(rows), 2)
            self.assertIsNone(rows[0].low_today)
            self.assertIsNone(rows[0].action)
            self.assertEqual(len(merge_samples(rows, rows, NOW.timestamp())), 2)
            self.assertEqual(len(points_from(rows, ZONE)[0]), 1)
            path = Path(folder) / "export.csv"
            export_csv(path, rows)
            imported, bad = import_csv(path, ZONE)
            self.assertEqual(bad, 0)
            self.assertEqual(rows, imported)

    def test_history_bounds(self):
        past = Sample(NOW.timestamp() - 121 * 86400, 20, 20, "off")
        present = Sample(NOW.timestamp(), 23, 23, "off")
        future = Sample(NOW.timestamp() + 3600, 25, 25, "off")
        self.assertEqual(merge_samples([], [past, present, future], NOW.timestamp()), [present])

if __name__ == "__main__":
    unittest.main()
