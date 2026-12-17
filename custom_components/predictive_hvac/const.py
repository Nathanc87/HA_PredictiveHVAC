"""Constants for Predictive HVAC."""
from datetime import timedelta

DOMAIN = "predictive_hvac"
PLATFORMS = ["sensor", "number", "button", "switch"]
INTERVAL = timedelta(minutes=5)
SAMPLE_SECONDS = 15 * 60
FORECAST_SECONDS = 30 * 60
FORECAST_MAX_AGE = 2 * 60 * 60
HISTORY_DAYS = 120
MAX_SAMPLES = 12000
DEFAULTS = {
    "comfort_min": 23.0,
    "comfort_max": 24.0,
    "horizon": 4,
    "prediction_margin": 0.25,
}
CARD_URL = "/predictive_hvac/predictive-hvac-card.js"
VERSION = "0.5.0"
PANEL_URL = "/predictive_hvac/predictive-hvac-panel.js"
