// Predictive HVAC — dependency-free Lovelace card.
class PredictiveHVACCard extends HTMLElement {
  setConfig(config) {
    if (!config.entity) throw new Error("Select the Predictive HVAC recommended mode sensor.");
    this.config = config;
    if (!this.shadowRoot) this.attachShadow({mode: "open"});
    if (this._hass) this.render();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this.config) return;
    const current = hass.states[this.config.entity];
    if (current === this._current && this.shadowRoot?.firstChild) return;
    this._current = current;
    this.render();
  }

  static getStubConfig(hass) {
    const entity = Object.keys(hass?.states || {}).find(
      id => id.startsWith("sensor.") && id.endsWith("_recommended_mode")
        && hass.states[id].attributes.preferred_mode !== undefined
    );
    return {entity: entity || "sensor.predictive_hvac_recommended_mode"};
  }

  static getConfigElement() {
    return document.createElement("predictive-hvac-card-editor");
  }

  getCardSize() { return 6; }

  render() {
    const root = this.shadowRoot;
    const state = this._hass.states[this.config.entity];
    const a = state?.attributes || {};
    const valid = state && !["unavailable", "unknown"].includes(state.state);
    const n = (v, digits = 1) => typeof v === "number" && Number.isFinite(v) ? v.toFixed(digits) : "—";
    const temp = v => typeof v === "number" && Number.isFinite(v) ? n(v) + " °C" : "—";
    const fmt = v => v == null || v === "unknown" || v === "unavailable" ? "—" : String(v);
    const mode = valid ? state.state : "unknown";
    const styles = document.createElement("style");
    styles.textContent = `
      :host { display:block; }
      ha-card { padding: 20px; --heat:#e69b51; --cool:#60b7ef; }
      .header { display:flex; align-items:center; justify-content:space-between; gap:12px; margin-bottom:18px; }
      h2 { font-size:18px; font-weight:600; margin:0; }
      .mode { font-size:14px; letter-spacing:0.06em; font-weight:700; text-transform:uppercase; }
      .mode.heat { color:var(--heat); } .mode.cool { color:var(--cool); }
      .hero { display:grid; grid-template-columns:1fr 1fr; gap:14px; padding-bottom:15px; }
      .big { font-size:32px; font-weight:600; letter-spacing:-1px; line-height:1.2; }
      .small { font-size:14px; color:var(--secondary-text-color); }
      .section { border-top:1px solid var(--divider-color); padding-top:14px; margin-top:4px; margin-bottom:12px; }
      .section h3 { font-size:13px; font-weight:600; margin:0 0 10px; color:var(--secondary-text-color); }
      .grid { display:grid; gap:10px; grid-template-columns:repeat(3,minmax(0,1fr)); }
      .grid.two { grid-template-columns:repeat(2,minmax(0,1fr)); }
      .metric { display:flex; flex-direction:column; gap:4px; min-width:0; }
      .value { font-size:17px; font-weight:550; overflow-wrap:anywhere; }
      .label { color:var(--secondary-text-color); font-size:12px; }
      .reason { line-height:1.45; font-size:14px; margin:10px 0 0; }
      .scores { display:flex; gap:12px; margin-top:14px; }
      .score { flex:1; display:flex; flex-direction:column; gap:6px; }
      .score-label { display:flex; justify-content:space-between; font-size:12px; }
      .track { height:5px; background:var(--divider-color); border-radius:5px; overflow:hidden; }
      .fill { height:100%; border-radius:5px; }
      .foot { display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; font-size:12px; color:var(--secondary-text-color); }
      @media(max-width:330px) { ha-card { padding:14px; } .big { font-size:26px; } .value { font-size:14px; } }
    `;
    const card = document.createElement("ha-card");
    const el = (tag, cls, value, parent) => {
      const node = document.createElement(tag);
      if (cls) node.className = cls;
      if (value !== undefined) node.textContent = String(value);
      if (parent) parent.append(node);
      return node;
    };
    const metric = (parent, label, value, big = false) => {
      const block = el("div", "metric", undefined, parent);
      el("span", "label", label, block);
      el("span", big ? "big" : "value", value, block);
      return block;
    };
    const section = title => {
      const block = el("div", "section", undefined, card);
      el("h3", "", title, block);
      return block;
    };
    const header = el("div", "header", undefined, card);
    el("h2", "", this.config.title || "Predictive HVAC", header);
    el("div", "mode " + (["heat", "cool"].includes(mode) ? mode : ""), mode, header);
    if (!state || state.state === "unavailable") {
      el("div", "reason", "Recommendation sensor unavailable. Check the card entity and integration.", card);
      root.replaceChildren(styles, card);
      return;
    }
    // All recommendation attributes use Celsius (even if HA converts individual temperature entities).
    const hero = el("div", "hero", undefined, card);
    metric(hero, "Indoor", temp(a.indoor), true);
    metric(hero, "Outdoor", temp(a.outdoor), true);
    const comfort = el("div", "grid two", undefined, card);
    metric(comfort, "Comfort range", n(a.comfort_min) + "–" + n(a.comfort_max) + " °C");
    metric(comfort, "Solar operating mode", fmt(a.preferred_mode).toUpperCase());
    el("p", "reason", fmt(a.reason), card);
    const scores = el("div", "scores", undefined, card);
    for (const [label, value, color] of [["Heat score", a.heat_score, "var(--heat)"], ["Cool score", a.cool_score, "var(--cool)"]]) {
      const box = el("div", "score", undefined, scores);
      const row = el("div", "score-label", undefined, box);
      el("span", "", label, row);
      el("span", "", n(value) + " / 10", row);
      const bar = el("div", "track", undefined, box);
      const fill = el("div", "fill", undefined, bar);
      fill.style.width = (typeof value === "number" ? Math.max(0, Math.min(100, value * 10)) : 0) + "%";
      fill.style.backgroundColor = color;
    }
    const forecast = section("Daily forecast");
    const f = el("div", "grid two", undefined, forecast);
    metric(f, "Today · high / low", temp(a.high_today) + " / " + temp(a.low_today));
    metric(f, "Tomorrow · high / low", temp(a.high_tomorrow) + " / " + temp(a.low_tomorrow));
    el("div", "small", "Forecast: " + fmt(a.forecast_status), forecast);
    const prediction = section("Predicted indoor temperature — AC off");
    const p = el("div", "grid", undefined, prediction);
    for (const h of [1, 2, 4]) metric(p, h + " hour" + (h > 1 ? "s" : ""), temp(a["predicted_" + h + "h"]));
    const learning = section("Learning");
    const l = el("div", "grid", undefined, learning);
    metric(l, "Model", fmt(a.confidence));
    metric(l, "Stored samples", fmt(a.learning_samples));
    metric(l, "Comparable off intervals", fmt(a.similar_samples));
    metric(l, "Passive rate", a.passive_rate == null ? "—" : n(a.passive_rate, 2) + " °C/h");
    metric(l, "Heating rate", a.heat_rate == null ? "—" : n(a.heat_rate, 2) + " °C/h");
    metric(l, "Cooling rate", a.cool_rate == null ? "—" : n(a.cool_rate, 2) + " °C/h");
    const bottom = section("Air conditioner");
    const b = el("div", "grid two", undefined, bottom);
    metric(b, "Actual mode", fmt(a.ac_mode));
    metric(b, "Actual action", fmt(a.ac_action));
    const footer = el("div", "foot", undefined, card);
    el("span", "", "Solar automation controls power", footer);
    el("span", "", a.temperature_change == null ? "Trend unavailable" :
      n(a.temperature_change, 2) + " °C / " + n(a.temperature_change_minutes, 0) + " min", footer);
    root.replaceChildren(styles, card);
  }
}

class PredictiveHVACCardEditor extends HTMLElement {
  setConfig(config) { this.config = config; this.render(); }
  set hass(hass) { this._hass = hass; this.render(); }
  render() {
    if (!this._hass || !this.config) return;
    if (!this.form) {
      this.form = document.createElement("ha-form");
      this.form.schema = [
        {name: "entity", required: true, selector: {entity: {domain: "sensor"}}},
        {name: "title", selector: {text: {}}}
      ];
      this.form.computeLabel = s => s.name === "entity" ? "Recommended mode sensor" : "Title";
      this.form.addEventListener("value-changed", e => {
        if (JSON.stringify(e.detail.value) === JSON.stringify(this.config)) return;
        this.config = {...this.config, ...e.detail.value};
        this.dispatchEvent(new CustomEvent("config-changed", {detail: {config: this.config}, bubbles: true, composed: true}));
      });
      this.append(this.form);
    }
    this.form.hass = this._hass;
    this.form.data = this.config;
  }
}
if (!customElements.get("predictive-hvac-card")) customElements.define("predictive-hvac-card", PredictiveHVACCard);
if (!customElements.get("predictive-hvac-card-editor")) customElements.define("predictive-hvac-card-editor", PredictiveHVACCardEditor);
window.customCards = window.customCards || [];
if (!window.customCards.some(card => card.type === "predictive-hvac-card")) window.customCards.push({
  type: "predictive-hvac-card", name: "Predictive HVAC", description: "Thermal forecasts, comfort and learning status."
});
