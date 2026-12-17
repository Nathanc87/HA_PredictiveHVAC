// Predictive HVAC — native, dependency-free Home Assistant sidebar panel.
const number = (v, digits = 1) => typeof v === "number" && Number.isFinite(v) ? v.toFixed(digits) : "—";
const validNumber = v => typeof v === "number" && Number.isFinite(v);
const temp = v => validNumber(v) ? number(v) + "°C" : "—";
const human = v => v == null || v === "unavailable" || v === "unknown" ? "—" :
  String(v).replace(/_/g, " ").replace(/^./, c => c.toUpperCase());
const count = v => validNumber(v) ? Math.round(v).toLocaleString() : "—";
const metric = (label, id, extra = "") => `<div class="metric ${extra}"><span class="label">${label}</span><strong id="${id}">—</strong></div>`;

const styles = `
  :host {
    display:block; height:100%; overflow:auto; color:var(--primary-text-color,#e6edf3);
    background:var(--lovelace-background,var(--primary-background-color,#101820));
    font-family:var(--paper-font-body1_-_font-family,Roboto,Arial,sans-serif);
    --ph-border:var(--divider-color,#33404b); --ph-card:var(--ha-card-background,var(--card-background-color,#17232d));
    --ph-muted:var(--secondary-text-color,#a7b7c3); --ph-accent:var(--primary-color,#19a7ce);
    --ph-heat:#eb9b52; --ph-cool:#54afeb; --ph-green:#53bd9d;
  }
  * { box-sizing:border-box; }
  [hidden] { display:none !important; }
  .toolbar {
    display:flex; align-items:center; gap:12px; height:56px; padding:0 22px;
    background:var(--app-header-background-color,var(--ph-card));
    color:var(--app-header-text-color,var(--primary-text-color)); border-bottom:1px solid var(--ph-border);
  }
  ha-menu-button { flex-shrink:0; }
  .toolbar h1 { margin:0; font-size:20px; font-weight:500; }
  .toolbar select { margin-left:auto; max-width:42%; font-size:14px; min-width:120px; }
  main { max-width:1440px; margin:0 auto; padding:28px 32px 36px; }
  .intro { display:flex; align-items:center; justify-content:space-between; gap:16px; margin-bottom:20px; }
  .intro h2 { margin:0; font-size:29px; font-weight:600; line-height:1.15; letter-spacing:-.9px; }
  .muted { color:var(--ph-muted); font-size:13px; line-height:1.5; }
  .intro p { margin:5px 0 0; font-size:14px; }
  .tabs { display:flex; flex-wrap:wrap; gap:20px; border-bottom:1px solid var(--ph-border); margin:0 0 22px; }
  button,select,input { font:inherit; color:inherit; }
  button { cursor:pointer; }
  button:disabled { cursor:wait; opacity:.55; }
  button:focus-visible,select:focus-visible,input:focus-visible,a:focus-visible { outline:2px solid var(--ph-accent); outline-offset:3px; }
  .tab { border:none; background:none; padding:8px 2px 13px; font-weight:500; font-size:14px; color:var(--ph-muted); border-bottom:3px solid transparent; }
  .tab[aria-selected=true] { border-color:var(--ph-accent); color:var(--primary-text-color); }
  .grid { display:grid; grid-template-columns:repeat(12,minmax(0,1fr)); gap:16px; }
  .span-12 { grid-column:span 12; } .span-8 { grid-column:span 8; } .span-7 { grid-column:span 7; }
  .span-6 { grid-column:span 6; } .span-5 { grid-column:span 5; } .span-4 { grid-column:span 4; }
  .card { background:var(--ph-card); border:1px solid var(--ph-border); border-radius:14px; padding:20px; min-width:0; }
  .card h3 { font-size:16px; font-weight:600; margin:0 0 16px; line-height:1.2; }
  .card h4 { margin:18px 0 8px; font-size:13px; color:var(--ph-muted); font-weight:500; }
  .card p { margin:9px 0; }
  .card-head { display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:14px; }
  .card-head h3 { margin:0; }
  .metricset { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:20px 14px; }
  .metricset.three { grid-template-columns:repeat(3,minmax(0,1fr)); }
  .metricset.four { grid-template-columns:repeat(4,minmax(0,1fr)); }
  .metric { display:flex; flex-direction:column; gap:6px; min-width:0; }
  .label { font-size:12px; font-weight:500; color:var(--ph-muted); line-height:1.3; }
  .metric strong { font-weight:600; font-size:20px; line-height:1.2; overflow-wrap:anywhere; }
  .metric.hero strong { font-size:36px; letter-spacing:-1.5px; font-variant-numeric:tabular-nums; }
  .mode { display:flex; align-items:center; gap:11px; margin:4px 0 10px; }
  .mode ha-icon { --mdc-icon-size:34px; }
  .mode strong { font-size:32px; font-weight:650; letter-spacing:-.5px; }
  .mode[data-mode=heat] { color:var(--ph-heat); } .mode[data-mode=cool] { color:var(--ph-cool); }
  .mode[data-mode=idle] { color:var(--ph-green); }
  .reason { font-size:14px; line-height:1.5; min-height:42px; color:var(--ph-muted); }
  .divider { border-top:1px solid var(--ph-border); margin:18px 0; }
  .scores { display:grid; grid-template-columns:1fr 1fr; gap:15px; }
  .score-meta { display:flex; align-items:center; justify-content:space-between; gap:5px; font-size:12px; color:var(--ph-muted); }
  .score-meta strong { color:var(--primary-text-color); font-weight:600; font-size:13px; }
  .track { height:6px; background:var(--ph-border); border-radius:5px; margin-top:8px; overflow:hidden; }
  .bar { height:100%; width:0; border-radius:5px; transition:width .2s; background:var(--ph-heat); }
  .bar.cool { background:var(--ph-cool); }
  canvas { display:block; width:100%; height:230px; }
  #history-chart { height:275px; }
  .legend { display:flex; align-items:center; gap:16px; flex-wrap:wrap; font-size:12px; color:var(--ph-muted); margin:10px 0 0; }
  .legend span { display:flex; align-items:center; gap:6px; }
  .swatch { display:inline-block; width:12px; height:3px; border-radius:2px; background:var(--ph-accent); }
  .swatch.outdoor { background:var(--ph-heat); }
  .swatch.band { height:9px; background:var(--ph-green); opacity:.35; }
  .swatch.predicted { background:var(--ph-cool); }
  .pill { display:inline-flex; align-items:center; gap:5px; font-size:12px; font-weight:500; color:var(--ph-muted); }
  .dot { display:inline-block; width:8px; height:8px; border-radius:50%; background:var(--ph-muted); }
  .dot.good { background:var(--ph-green); } .dot.warn { background:var(--ph-heat); }
  .btn { border:1px solid var(--ph-border); padding:10px 15px; min-height:40px; border-radius:8px; background:transparent; font-weight:500; font-size:14px; }
  .btn.primary { background:var(--ph-accent); color:var(--text-primary-color,#fff); border-color:var(--ph-accent); }
  .btn:hover:not(:disabled) { filter:brightness(1.15); }
  .buttons { display:flex; flex-wrap:wrap; gap:10px; margin-top:18px; }
  select,input[type=number] { border:1px solid var(--ph-border); background:var(--ph-card); border-radius:7px; padding:9px 10px; min-height:38px; }
  .chart-controls { display:flex; gap:12px; align-items:center; flex-wrap:wrap; }
  .check { display:flex; align-items:center; gap:5px; color:var(--ph-muted); font-size:12px; cursor:pointer; }
  .check input { accent-color:var(--ph-accent); }
  .settings-grid { display:grid; grid-template-columns:1fr 1fr; gap:20px 16px; }
  .field { display:flex; flex-direction:column; gap:7px; min-width:0; }
  .field input,.field select { width:100%; }
  .field label { font-size:13px; font-weight:500; }
  .status { font-size:13px; margin:12px 0 0; color:var(--ph-muted); overflow-wrap:anywhere; min-height:18px; }
  .status.error { color:var(--error-color,#e96f6f); }
  .source { padding:12px 0; border-bottom:1px solid var(--ph-border); }
  .source:last-child { border:0; padding-bottom:0; }
  .source code { display:block; margin-top:5px; font-size:12px; color:var(--ph-muted); overflow-wrap:anywhere; }
  .warning { padding:12px 14px; border-radius:10px; border:1px solid var(--ph-border); background:var(--ph-card); font-size:14px; margin-bottom:18px; }
  .empty { padding:40px 20px; text-align:center; }
  .empty strong { display:block; font-size:18px; margin-bottom:7px; }
  a { color:var(--ph-accent); text-decoration:none; }
  @media(max-width:1020px) { .span-8,.span-7,.span-5,.span-4 { grid-column:span 6; } .metricset.four { grid-template-columns:repeat(2,minmax(0,1fr)); } }
  @media(max-width:720px) {
    .toolbar { padding:0 12px; gap:8px; } .toolbar h1 { font-size:17px; }
    main { padding:18px 14px 28px; } .intro { align-items:flex-start; } .intro h2 { font-size:24px; }
    .grid { gap:12px; } .grid > .card { grid-column:span 12; }
    .card { padding:16px; } .metric.hero strong { font-size:32px; } .metric strong { font-size:18px; }
    canvas { height:210px; } #history-chart { height:240px; } .card-head { align-items:flex-start; flex-wrap:wrap; }
    .tabs { gap:17px; margin-bottom:16px; }
  }
  @media(max-width:370px) { .metricset.three,.settings-grid { grid-template-columns:1fr 1fr; } .toolbar select { min-width:75px; } }
`;

class PredictiveHVACPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this._hours = 24;
    this._tab = "overview";
    this._request = 0;
    this._entry = null;
  }
  get $() { return id => this.shadowRoot.getElementById(id); }
  set hass(hass) {
    this._hass = hass;
    if (!this.isConnected) return;
    if (!this._built) this._build();
    this.$("menu").hass = hass;
    if (!this._initialRequested) {
      this._initialRequested = true;
      this._load();
    }
    if (this._entry) {
      const state = hass.states[this._entry.mode_entity];
      if (state !== this._lastState) {
        this._lastState = state;
        this._renderLive();
      }
    }
  }
  set narrow(value) {
    this._narrow = Boolean(value);
    if (this._built) this.$("menu").narrow = this._narrow;
  }
  connectedCallback() {
    if (!this._built) this._build();
    if (this._hass && !this._initialRequested) {
      this._initialRequested = true;
      this._load();
    }
    if (!this._timer) this._timer = setInterval(() => {
      if (this._hass && !this._busy && !this._dirty && !document.hidden) this._load({quiet:true});
    }, 60000);
    if (!this._resize) {
      this._resize = new ResizeObserver(() => this._drawCharts());
      this._resize.observe(this);
    }
  }
  disconnectedCallback() {
    clearInterval(this._timer); this._timer = null;
    this._resize?.disconnect(); this._resize = null;
  }
  _build() {
    const root = this.shadowRoot;
    // Only static markup is interpolated here; HA values are added as text nodes.
    root.innerHTML = `<style>${styles}</style>
      <header class="toolbar"><ha-menu-button id="menu"></ha-menu-button><h1>Predictive HVAC</h1>
        <select id="entry-select" aria-label="HVAC system" hidden></select></header>
      <main>
        <div id="message" class="warning" role="status">Loading Predictive HVAC…</div>
        <div id="content" hidden>
          <div class="intro"><div><h2 id="system-name">Overview</h2><p class="muted">Solar automation controls AC power.</p></div>
            <div class="pill"><span id="live-dot" class="dot"></span><span id="live-status">Loading</span></div></div>
          <nav class="tabs" role="tablist" aria-label="Predictive HVAC sections">
            <button class="tab" id="tab-overview" role="tab" aria-selected="true" data-tab="overview">Overview</button>
            <button class="tab" id="tab-learning" role="tab" aria-selected="false" data-tab="learning">Learning</button>
            <button class="tab" id="tab-settings" role="tab" aria-selected="false" data-tab="settings">Settings</button>
          </nav>
          <section id="overview" role="tabpanel" aria-labelledby="tab-overview">
            <div class="grid">
              <div class="card span-4"><h3>Recommendation</h3>
                <div class="mode" id="mode-box"><ha-icon id="mode-icon" icon="mdi:hvac"></ha-icon><strong id="mode">—</strong></div>
                <p class="reason" id="reason">—</p><div class="scores">
                <div><div class="score-meta"><span>Heat score</span><strong id="heat-score">—</strong></div><div class="track"><div id="heat-bar" class="bar"></div></div></div>
                <div><div class="score-meta"><span>Cool score</span><strong id="cool-score">—</strong></div><div class="track"><div id="cool-bar" class="bar cool"></div></div></div>
                </div><div class="divider"></div>
                <div class="metricset">${metric("Solar operating mode","preferred-mode")}${metric("Actual AC mode","actual-mode")}</div>
              </div>
              <div class="card span-4"><h3>Current conditions</h3>
                <div class="metricset">${metric("Indoor temperature","indoor","hero")}${metric("Outdoor temperature","outdoor","hero")}</div>
                <div class="divider"></div><div class="metricset">${metric("Comfort band","comfort")}${metric("Target","target")}${metric("Indoor change","trend")}${metric("HVAC action","actual-action")}</div>
              </div>
              <div class="card span-4"><div class="card-head"><h3>Daily forecast</h3><span class="pill"><span id="forecast-dot" class="dot"></span><span id="forecast-status">—</span></span></div>
                <div class="metricset">${metric("Today's high","high-today")}${metric("Today's low","low-today")}${metric("Tomorrow's high","high-tomorrow")}${metric("Tomorrow's low","low-tomorrow")}</div>
                <div class="divider"></div><span class="muted" id="forecast-age">—</span>
              </div>
              <div class="card span-7"><div class="card-head"><h3>Indoor temperature prediction</h3><span class="muted">AC off</span></div>
                <canvas id="prediction-chart" role="img" aria-label="Indoor temperature predicted over the next four hours"></canvas>
                <div class="legend"><span><i class="swatch predicted"></i>Predicted indoor</span><span><i class="swatch band"></i>Comfort band</span></div>
                <div class="divider"></div><div class="metricset three">${metric("In 1 hour","predicted-1")}${metric("In 2 hours","predicted-2")}${metric("In 4 hours","predicted-4")}</div>
              </div>
              <div class="card span-5"><h3>Learning summary</h3><div class="metricset">
                ${metric("Model confidence","confidence")}${metric("Stored readings","samples")}
                ${metric("Comparable intervals","similar")}${metric("Passive temperature rate","passive-rate")}
                ${metric("Observed heating rate","heat-rate")}${metric("Observed cooling rate","cool-rate")}
                </div><div class="divider"></div><span class="muted" id="last-sample">—</span>
              </div>
              <div class="card span-12"><div class="card-head"><h3>Measured temperature history</h3>
                <div class="chart-controls"><label class="check"><input type="checkbox" id="show-outdoor"> Show outdoor</label>
                <select id="history-range" aria-label="History range"><option value="24">24 hours</option><option value="72">3 days</option><option value="168">7 days</option></select></div></div>
                <canvas id="history-chart" role="img" aria-label="Measured indoor and outdoor temperature history"></canvas>
                <div class="legend"><span><i class="swatch"></i>Indoor</span><span id="outdoor-legend" hidden><i class="swatch outdoor"></i>Outdoor</span><span><i class="swatch band"></i>Current comfort band</span></div>
                <p class="muted" id="history-summary">—</p>
              </div>
            </div>
          </section>
          <section id="learning" role="tabpanel" aria-labelledby="tab-learning" hidden>
            <div class="grid">
              <div class="card span-7"><h3>Learning data</h3><div class="metricset three">
                ${metric("Stored samples","learning-total")}${metric("Passive intervals","learning-passive")}${metric("Similar intervals","learning-similar")}
                ${metric("Heating intervals","learning-heating")}${metric("Cooling intervals","learning-cooling")}${metric("Model confidence","learning-confidence")}
                </div><div class="divider"></div><p class="muted" id="learning-period">—</p>
                <p class="muted">The passive model learns from consecutive valid readings when the AC is off. Heating and cooling rates require an explicit HVAC action.</p>
              </div>
              <div class="card span-5"><h3>CSV import and export</h3>
                <p class="muted">Copy your existing log to <code>/config/predictive_hvac_import.csv</code> before importing. Duplicate or expired readings are discarded.</p>
                <div class="buttons"><button class="btn primary" id="import-csv">Import CSV</button><button class="btn" id="export-csv">Export CSV</button></div>
                <p class="status" id="csv-status" role="status">—</p>
              </div>
            </div>
          </section>
          <section id="settings" role="tabpanel" aria-labelledby="tab-settings" hidden>
            <div class="grid">
              <div class="card span-7"><h3>Comfort and prediction</h3>
                <form id="settings-form"><div class="settings-grid">
                  <div class="field"><label for="comfort-min">Comfort minimum (°C)</label><input id="comfort-min" type="number" min="16" max="30" step="0.5" required></div>
                  <div class="field"><label for="comfort-max">Comfort maximum (°C)</label><input id="comfort-max" type="number" min="16" max="30" step="0.5" required></div>
                  <div class="field"><label for="horizon">Prediction horizon</label><select id="horizon"><option value="1">1 hour</option><option value="2">2 hours</option><option value="3">3 hours</option><option value="4">4 hours</option></select></div>
                  <div class="field"><label for="margin">Forecast margin (°C)</label><input id="margin" type="number" min="0" max="2" step="0.05" required></div>
                </div><p class="muted">The forecast margin applies to predictions only. A current reading outside the comfort band takes priority.</p>
                <div class="buttons"><button class="btn primary" id="save-settings" type="submit">Save settings</button><button type="button" class="btn" id="reset-settings">Revert changes</button></div>
                <p id="settings-status" class="status" role="status"></p></form>
              </div>
              <div class="card span-5"><h3>Connected entities</h3>
                <div class="source"><span class="label">Indoor temperature</span><code id="source-indoor">—</code></div>
                <div class="source"><span class="label">Weather</span><code id="source-weather">—</code></div>
                <div class="source"><span class="label">Climate</span><code id="source-climate">—</code></div>
                <div class="source"><span class="label">Recommended mode sensor</span><code id="source-mode">—</code></div>
                <div class="buttons"><a href="/config/integrations/integration/predictive_hvac">Open integration settings</a></div>
              </div>
            </div>
          </section>
        </div>
      </main>`;
    this._built = true;
    this.$("menu").hass = this._hass;
    this.$("menu").narrow = this._narrow;
    root.querySelectorAll("[data-tab]").forEach(button => button.addEventListener("click", () => this._selectTab(button.dataset.tab)));
    this.$("entry-select").addEventListener("change", event => {
      this._dirty = false; this._entry = null; this._lastState = null;
      this._message("Loading HVAC system…"); this._load({entryId:event.target.value});
    });
    this.$("history-range").addEventListener("change", event => {
      this._hours = Number(event.target.value);
      this._load({quiet:true, keepForm:true});
    });
    this.$("show-outdoor").addEventListener("change", () => this._drawCharts());
    this.$("settings-form").addEventListener("input", () => { this._dirty = true; this._status("settings-status", "Unsaved changes"); });
    this.$("settings-form").addEventListener("submit", event => {event.preventDefault(); this._saveSettings();});
    this.$("reset-settings").addEventListener("click", () => {this._dirty = false; this._fillSettings(); this._status("settings-status","");});
    this.$("import-csv").addEventListener("click", () => this._csv("import"));
    this.$("export-csv").addEventListener("click", () => this._csv("export"));
  }
  _message(message, visible = true) {
    this.$("message").textContent = message;
    this.$("message").hidden = !visible;
  }
  _text(id, value) { this.$(id).textContent = value ?? "—"; }
  _status(id, text, error = false) {
    this._text(id,text); this.$(id).classList.toggle("error",error);
  }
  _selectTab(tab) {
    this._tab = tab;
    for (const name of ["overview","learning","settings"]) {
      this.$(name).hidden = name !== tab;
      this.$("tab-" + name).setAttribute("aria-selected",String(name === tab));
    }
    requestAnimationFrame(() => this._drawCharts());
  }
  async _load({quiet = false, entryId = this._entry?.entry_id, keepForm = false} = {}) {
    if (!this._hass) return;
    const request = ++this._request;
    try {
      const result = await this._hass.callWS({
        type:"predictive_hvac/panel_snapshot", hours:this._hours, ...(entryId ? {entry_id:entryId} : {})
      });
      if (request !== this._request || !this.isConnected) return;
      this._timeZone = result.time_zone;
      const selector = this.$("entry-select");
      selector.replaceChildren(...result.entries.map(entry => {
        const option = document.createElement("option");
        option.value = entry.entry_id; option.textContent = entry.name; return option;
      }));
      selector.hidden = result.entries.length < 2;
      if (!result.selected) {
        this._entry = null; this.$("content").hidden = true;
        this._message("No active Predictive HVAC integration. Add it under Settings → Devices & services.");
        return;
      }
      this._entry = result.selected;
      this._lastState = this._hass.states[this._entry.mode_entity];
      selector.value = this._entry.entry_id;
      this.$("content").hidden = false; this._message("",false);
      this._text("system-name",this._entry.name);
      for (const key of ["indoor","weather","climate"]) this._text("source-" + key,this._entry.sources[key]);
      this._text("source-mode",this._entry.mode_entity);
      if (!this._dirty && !keepForm) this._fillSettings();
      this._renderLive();
    } catch (error) {
      if (request !== this._request || !this.isConnected) return;
      // Keep the last snapshot visible if only a refresh failed.
      if (!this._entry) this.$("content").hidden = true;
      this._message((quiet ? "Refresh failed: " : "Unable to load Predictive HVAC: ") + this._error(error));
    }
  }
  _error(error) { return error?.message || "Request failed"; }
  _current() {
    const state = this._hass?.states[this._entry?.mode_entity];
    if (state?.state === "unavailable") return {...this._entry.current, mode:"unknown", preferred_mode:"unknown", reason:"Recommendation sensor unavailable; showing last snapshot"};
    if (state && Object.prototype.hasOwnProperty.call(state.attributes,"preferred_mode")) return state.attributes;
    return this._entry?.current || {};
  }
  _renderLive() {
    if (!this._entry) return;
    const a = this._current();
    const state = this._hass?.states[this._entry.mode_entity];
    const available = state?.state !== "unavailable" && a.mode !== "unknown";
    this.$("live-dot").className = "dot " + (available ? "good" : "warn");
    this._text("live-status",available ? "Live data" : "Data unavailable");
    const mode = ["heat","cool","idle"].includes(a.mode) ? a.mode : "unknown";
    this.$("mode-box").dataset.mode = mode;
    this.$("mode-icon").setAttribute("icon",({heat:"mdi:fire",cool:"mdi:snowflake",idle:"mdi:check-circle-outline",unknown:"mdi:help-circle-outline"})[mode]);
    this._text("mode",human(mode)); this._text("reason",a.reason || "—");
    this._text("preferred-mode",human(a.preferred_mode)); this._text("actual-mode",human(a.ac_mode));
    this._text("actual-action",human(a.ac_action));
    for (const type of ["heat","cool"]) {
      const v = a[type+"_score"];
      this._text(type + "-score",validNumber(v) ? number(v) + " / 10" : "—");
      this.$(type+"-bar").style.width = validNumber(v) ? Math.max(0,Math.min(100,v*10))+"%" : "0";
    }
    for (const [id,key] of Object.entries({
      indoor:"indoor",outdoor:"outdoor",target:"target","high-today":"high_today","low-today":"low_today",
      "high-tomorrow":"high_tomorrow","low-tomorrow":"low_tomorrow","predicted-1":"predicted_1h",
      "predicted-2":"predicted_2h","predicted-4":"predicted_4h"
    })) this._text(id,temp(a[key]));
    this._text("comfort", validNumber(a.comfort_min) && validNumber(a.comfort_max) ? number(a.comfort_min)+"–"+number(a.comfort_max)+"°C" : "—");
    this._text("trend", validNumber(a.temperature_change) ? (a.temperature_change>0?"+":"")+number(a.temperature_change,2)+"°C / "+number(a.temperature_change_minutes,0)+"m" : "—");
    this._text("forecast-status",human(a.forecast_status));
    this.$("forecast-dot").className = "dot " + (a.forecast_status==="daily" ? "good":"warn");
    this._text("forecast-age",validNumber(a.forecast_age_minutes) ? "Forecast age: "+number(a.forecast_age_minutes,0)+" min" : "Forecast age unavailable");
    this._text("confidence",human(a.confidence)); this._text("learning-confidence",human(a.confidence));
    for (const [id,key] of Object.entries({
      samples:"learning_samples",similar:"similar_samples","learning-total":"learning_samples",
      "learning-passive":"passive_samples","learning-similar":"similar_samples",
      "learning-heating":"heating_samples","learning-cooling":"cooling_samples"
    })) this._text(id,count(a[key]));
    for (const [id,key] of Object.entries({"passive-rate":"passive_rate","heat-rate":"heat_rate","cool-rate":"cool_rate"}))
      this._text(id,validNumber(a[key]) ? (a[key]>0?"+":"")+number(a[key],2)+"°C/h" : "—");
    const latest = a.last_sample ? this._date(new Date(a.last_sample),true) : "—";
    this._text("last-sample","Last sample: "+latest);
    this._text("learning-period","First sample: "+(this._entry.first_sample ? this._date(new Date(this._entry.first_sample*1000),true) : "—")+
      " · Last sample: "+latest);
    if (!this._busy) this._status("csv-status",a.file_status || "No import/export performed");
    this._drawCharts();
  }
  _date(date, includeDay = false) {
    if (!Number.isFinite(date.getTime())) return "—";
    const base = {hour:"2-digit",minute:"2-digit",...(includeDay ? {day:"numeric",month:"short"} : {})};
    try { return date.toLocaleString(undefined,{...base,timeZone:this._timeZone}); }
    catch { return date.toLocaleString(undefined,base); }
  }
  _fillSettings() {
    if (!this._entry) return;
    const s = this._entry.settings;
    for (const [id,key] of Object.entries({"comfort-min":"comfort_min","comfort-max":"comfort_max",horizon:"horizon",margin:"prediction_margin"}))
      this.$(id).value = s[key];
  }
  async _saveSettings() {
    if (this._busy || !this._entry) return;
    const values = {comfort_min:Number(this.$("comfort-min").value),comfort_max:Number(this.$("comfort-max").value),
      horizon:Number(this.$("horizon").value),prediction_margin:Number(this.$("margin").value)};
    if (values.comfort_max-values.comfort_min<.5) {
      this._status("settings-status","Maximum must be at least 0.5°C above minimum.",true); return;
    }
    this._busy = true; this._setBusy(true);
    this._status("settings-status","Saving…");
    try {
      const settings = await this._hass.callWS({type:"predictive_hvac/panel_settings",entry_id:this._entry.entry_id,...values});
      this._entry.settings = settings; this._dirty = false; this._fillSettings();
      await this._load({quiet:true});
      this._status("settings-status","Settings saved.");
    } catch (error) { this._status("settings-status",this._error(error),true); }
    finally {this._busy = false;this._setBusy(false);}
  }
  _setBusy(value) {
    for (const id of ["save-settings","reset-settings","import-csv","export-csv","entry-select","comfort-min","comfort-max","horizon","margin"])
      this.$(id).disabled = value;
  }
  async _csv(action) {
    if (this._busy || !this._entry) return;
    this._busy = true; this._setBusy(true);
    this._status("csv-status",action==="import" ? "Importing…" : "Exporting…");
    try {
      const result = await this._hass.callWS({type:"predictive_hvac/panel_csv",entry_id:this._entry.entry_id,action});
      await this._load({quiet:true,keepForm:this._dirty});
      this._status("csv-status",result.status);
    } catch (error) { this._status("csv-status",this._error(error),true); }
    finally {this._busy = false; this._setBusy(false);}
  }
  _drawCharts() {
    if (!this._entry || this._tab !== "overview") return;
    const a = this._current();
    const band = [a.comfort_min,a.comfort_max];
    const predicted = [[0,a.indoor],[1,a.predicted_1h],[2,a.predicted_2h],[4,a.predicted_4h]];
    this._chart(this.$("prediction-chart"),{
      series:[{points:predicted,color:"--ph-cool",dots:true}], band, minX:0,maxX:4,
      ticks:[0,1,2,3,4], label:v=>v===0?"Now":"+"+v+"h", empty:"Prediction unavailable"
    });
    const history = this._entry.history || [];
    const outdoor = this.$("show-outdoor").checked;
    this.$("outdoor-legend").hidden = !outdoor;
    const series = [{points:history.map(row=>[row[0],row[1]]),color:"--ph-accent"}];
    if (outdoor) series.push({points:history.map(row=>[row[0],row[2]]),color:"--ph-heat"});
    const start = this._entry.history_start,end = this._entry.history_end;
    this._chart(this.$("history-chart"),{
      series, band,minX:start,maxX:end,
      ticks:Array.from({length:5},(_,i)=>start+(end-start)*i/4),
      label:v=>this._date(new Date(v*1000),this._hours>24),
      gap:26*60,empty:"No measured samples in this period"
    });
    this._text("history-summary",count(history.filter(row=>validNumber(row[1])).length)+" measured indoor samples in the selected period.");
  }
  _chart(canvas, options) {
    const w = canvas.clientWidth,h = canvas.clientHeight;
    if (!w || !h) return;
    const ratio = Math.min(window.devicePixelRatio||1,2);
    canvas.width = Math.round(w*ratio); canvas.height = Math.round(h*ratio);
    const ctx = canvas.getContext("2d");
    ctx.scale(ratio,ratio);
    const css = getComputedStyle(this);
    const col = key=>css.getPropertyValue(key).trim() || "#8796a0";
    const all = options.series.flatMap(s=>s.points.filter(p=>validNumber(p[1])).map(p=>p[1]));
    if (!all.length || !validNumber(options.minX) || options.maxX<=options.minX) {
      ctx.fillStyle=col("--ph-muted"); ctx.font="13px sans-serif"; ctx.textAlign="center";
      ctx.fillText(options.empty,w/2,h/2); return;
    }
    const bounds = [...all,...options.band.filter(validNumber)];
    const min = Math.floor(Math.min(...bounds)-.5),max = Math.ceil(Math.max(...bounds)+.5);
    const left = 42,right = 12,top = 12,bottom = 32,pw=w-left-right,ph=h-top-bottom;
    if (pw<=0||ph<=0) return;
    const x = v=>left+(v-options.minX)/(options.maxX-options.minX)*pw;
    const y = v=>top+(max-v)/(max-min)*ph;
    ctx.font="11px sans-serif"; ctx.lineWidth=1; ctx.strokeStyle=col("--ph-border");
    ctx.fillStyle=col("--ph-muted"); ctx.textBaseline="middle"; ctx.textAlign="right";
    for (let i=0;i<=4;i++) {
      const v=min+(max-min)*i/4,yy=y(v);
      ctx.beginPath(); ctx.moveTo(left,yy);ctx.lineTo(w-right,yy);ctx.stroke();
      ctx.fillText(number(v,1)+"°",left-7,yy);
    }
    if (options.band.every(validNumber)) {
      ctx.save();ctx.globalAlpha=.13;ctx.fillStyle=col("--ph-green");
      ctx.fillRect(left,y(options.band[1]),pw,y(options.band[0])-y(options.band[1]));ctx.restore();
    }
    ctx.fillStyle=col("--ph-muted");ctx.textBaseline="top";
    options.ticks.forEach((tick,i)=>{
      if (w<430 && options.ticks.length>3 && i%2===1) return;
      ctx.textAlign=i===0?"left":i===options.ticks.length-1?"right":"center";
      ctx.fillText(options.label(tick),x(tick),h-bottom+9);
    });
    ctx.save();ctx.beginPath();ctx.rect(left,top,pw,ph);ctx.clip();
    for (const series of options.series) {
      ctx.strokeStyle=col(series.color);ctx.fillStyle=col(series.color);ctx.lineWidth=2.1;ctx.lineJoin="round";ctx.lineCap="round";
      ctx.beginPath();let prev=null;
      for (const [px,py] of series.points) {
        if (!validNumber(px)||!validNumber(py)) {prev=null;continue;}
        if (prev===null||(options.gap&&px-prev>options.gap)) ctx.moveTo(x(px),y(py));
        else ctx.lineTo(x(px),y(py));
        prev=px;
      }
      ctx.stroke();
      if (series.dots || series.points.filter(p=>validNumber(p[1])).length===1) {
        for (const [px,py] of series.points) if (validNumber(px)&&validNumber(py)) {
          ctx.beginPath();ctx.arc(x(px),y(py),3,0,Math.PI*2);ctx.fill();
        }
      }
    }
    ctx.restore();
  }
}

if (!customElements.get("predictive-hvac-panel")) customElements.define("predictive-hvac-panel",PredictiveHVACPanel);
