# Predictive HVAC

A Home Assistant custom integration that predicts whether a reverse-cycle air
conditioner should heat or cool using measured indoor/outdoor temperature,
daily weather forecasts and a locally learned model of the building.

**It never turns the HVAC on or off.** Your solar/export automation remains
the authority for those decisions. The integration samples and learns even
while the HVAC is off, in manual operation, or no automation uses its output.

## Install (HACS)

1. Open HACS, then the three-dot menu → **Custom repositories**.
2. Add `https://github.com/Nathanc87/HA_PredictiveHVAC` as an **Integration**.
3. Download Predictive HVAC from the default branch and restart Home Assistant.
4. Settings → Devices & services → Add integration → **Predictive HVAC**.
5. Select the indoor temperature sensor, weather entity and HVAC climate entity.
   Select comfort minimum/maximum (defaults 23–24 °C), forecast horizon (default
   4 hours) and forecast margin (default 0.25 °C).

For a manual installation, copy the complete `custom_components/predictive_hvac`
directory into your Home Assistant `/config/custom_components/` and restart.

The integration uses Home Assistant's daily weather forecast action. Hourly
forecast support is **not** required. Missing forecast extrema remain unknown.
No additional Python packages or API keys are required. Target HA: 2025.6+;
this integration has not yet been validated on a running HA instance.

## Use with solar automations

Two sensors intentionally have different meanings:

| Entity (default name) | States | Purpose |
|---|---|---|
| `sensor.predictive_hvac_recommended_mode` | heat, cool, idle, unknown | Is heating/cooling needed now or within the prediction horizon? |
| `sensor.predictive_hvac_solar_operating_mode` | heat, cool, unknown | Direction to select when a separate solar automation permits the AC to start, including when comfort is currently satisfied. |
| `sensor.predictive_hvac_comfort_target` | Temperature | Midpoint of the adjustable comfort band, in HA's display temperature unit. |

Keep your existing start/stop thresholds and delays. Reference the operating
mode sensor in the solar-start action, and guard against unavailable/unknown
data before sending the mode. Never interpret `idle` as a solar stop request.
See [complete example automation](examples/solar-automation.yaml), with generic
entity IDs to replace. The example chooses a mode at solar start and leaves it
alone until the next solar cycle; it does not reverse modes while running.
There is no automatic switching by the integration, avoiding conflicts and
rapid mode changes. Set fan/swing using your existing actions if desired.
If the HVAC only accepts whole-degree setpoints, round the comfort target or
use a fixed supported setpoint in your automation.

## Sidebar panel

**Predictive HVAC** appears automatically in the Home Assistant sidebar after
the integration is installed or updated to v0.2.0 and Home Assistant is restarted.
No YAML, Lovelace resource, or separate frontend installation is required for
the sidebar. It is shown to administrators because it includes settings and
local CSV import/export controls.

- **Overview**: current temperatures, comfort range, recommended and actual AC
  mode, daily extrema, 1/2/4-hour no-HVAC projection, learning summary, and
  measured indoor/outdoor history (24 hours, 3 days or 7 days). The history graph
  uses the integration's own retained measurements, including imported data.
  Missing values and gaps are left blank; the shaded area is the *current*
  comfort band, not a record of historical comfort settings.
- **Learning**: sample counts, comparable passive intervals, actual-action
  learning counts, date range, CSV import/export and status.
- **Settings**: adjust and save the full comfort band, forecast horizon and
  margin together, and see the connected source entities. Source mappings
  remain fixed to the configured integration to avoid mixing learning data.
- With multiple configured HVAC entries, choose the system in the sidebar
  panel's header.

The page does not operate the air conditioner. Your existing solar automation
remains responsible for power control. If the sidebar entry does not appear
after restarting, ensure you are signed in as an administrator and refresh
the frontend.

## Lovelace dashboard (optional)

Every measurement is a real Home Assistant sensor entity. Settings are number
entities that can be adjusted in the normal Entities card or in the integration
options.

For the bundled visual card:
1. Settings → Dashboards → three dots → Resources (enable Advanced Mode in
   your profile if Resources is not visible).
2. Add URL `/predictive_hvac/predictive-hvac-card.js?v=0.1.0`, type **JavaScript module**.
3. Edit dashboard → Add card → Predictive HVAC, and select the recommendation
   sensor (normally `sensor.predictive_hvac_recommended_mode`).
   Alternatively paste:

```yaml
type: custom:predictive-hvac-card
entity: sensor.predictive_hvac_recommended_mode
```

See [full dashboard stack](examples/dashboard.yaml) for settings, history and
CSV controls; [standard Entities card](examples/entities-card.yaml) needs no
custom resource. HA may append suffixes or use a custom integration name in
entity IDs; choose the actual created entities if they differ from examples.
The custom card displays Celsius. Native temperature sensor entities are
converted by HA according to its unit settings.

## Learning and historical data

- Read current states every five minutes or when a relevant source changes (debounced).
  Refresh again after HA startup and retain a valid indoor sample approximately every
  fifteen minutes. Daily forecast refresh is attempted every 30 minutes; a
  last-good forecast is usable for at most two hours. Forecast rows are matched
  by local calendar date, not their position. Unknown lows are not replaced
  by zero or tomorrow's minimum.
- Store up to 120 days / 12,000 samples per configured HVAC entity in private
  Home Assistant storage. Learning and model persistence are independent of
  solar automations.
- Learn passive temperature change from successive 10–25 minute readings when
  the AC is off. Reject temperature jumps above 4 °C/h, missing values, large
  gaps and known climate-mode transitions. Compare observations with similar
  indoor/outdoor temperature differences and time of day, weight recent data
  more heavily, and blend with a conservative baseline until enough comparable
  intervals have been collected.
- Estimate the indoor temperature in 1, 2 and 4 hours **if the AC is off**.
  Daily high/low only softly adjusts estimated outdoor movement, not a precise
  hourly forecast. A current indoor reading outside the comfort band takes
  priority over forecast-based recommendations.
- Heat/cool scores run from 0 to 10 and represent the magnitude of current or
  predicted excursion below/above the band (4 points per degree, capped at 10),
  not a percentage or probability. The margin applies to forecast-only
  recommendations, not current comfort violations.
- Model status is `baseline`, `blended`, `learned`, `indoor_only` or
  `unavailable`. Learned means at least 24 similar observations spanning three
  separate dates at the present conditions; it is not a calibrated probability.
  Projections remain approximate even with extensive data; sunlight, occupancy,
  doors and other loads may change indoor conditions.
- Observed heating/cooling rates are calculated only when both endpoints report
  an explicit matching HVAC action, with enough samples across three dates.
  If your split system has no `hvac_action`, these rates stay unknown; its
  ambiguous `heat_cool` operation is never treated as a labeled heat/cool event.
- Indoor temperature change compares the latest two valid consecutive logging
  samples, and includes their actual interval in minutes.

### Import an existing learning CSV

1. Back up the original CSV.
2. Copy it into your HA configuration directory as
   `/config/predictive_hvac_import.csv` (case sensitive).
3. Open the Predictive HVAC device and press **Import legacy CSV**.
4. Check CSV status and learning samples. The import uses the legacy column
   order below, including logs with an older shorter header. Timestamps without
   a time zone are interpreted using HA's local time zone. All temperatures in
   the file must be Celsius.

```csv
timestamp,indoor_temperature,outdoor_temperature,forecast_high_today,forecast_low_today,forecast_high_tomorrow,forecast_low_tomorrow,temperature_change,ac_state,ac_action,predictive_mode,heat_score,cool_score
2026-01-01T09:00:00,23.2,26,30,18,31,20,0,off,,idle,0,0
2026-01-01T09:15:00,23.4,26.5,30,18,31,20,0.2,off,,idle,0,0
```

The importer ignores old prediction scores and temperature-change fields,
recomputes changes from timestamps, discards malformed rows, treats legacy
forecast 0/-1 sentinels as missing, deduplicates exact timestamps, and retains
only the configured rolling history. Imported data stays on the HA host.
Use **Export learning CSV** to write an integration-specific CSV file under
`/config/`; CSV status reports the exact filename. The integration's local
storage is distinct from any previous notify-based logging automation. Keep
the old YAML logging in place until you have confirmed import and new sampling.

## Releases

Version 0.2.1 refreshes on selected source changes and after HA startup, so a
late-restoring temperature sensor does not leave the recommendation unknown.

Version 0.2.0 adds an automatically registered sidebar panel, local history graph,
atomic settings editor and learning controls.

Version 0.1.0 was the initial test release: configuration, daily weather, passive
learning, local history, dashboard, and mode recommendation. It does not yet
validate forecasts against future measurements or learn explicit compressor
performance when action data is missing. The solar thresholds and manual/auto
permission remain external by design. Use observe-only first; check the
recommendations before changing your existing automation.

Development tests: `python -m unittest discover -s tests -v` and
`node --test tests/test_panel.js`. JavaScript syntax: use `node --check` on both files in the integration’s `www` directory.
