// Controller-level smoke tests using the actual panel JS with a mocked HA connection.
// No browser or Home Assistant runtime required.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname,"../custom_components/predictive_hvac/www/predictive-hvac-panel.js"),"utf8");
function makePanel() {
  let Panel;
  const sandbox = {
    HTMLElement:class {attachShadow() {}},
    customElements:{get:()=>undefined,define:(_,ctor)=>{Panel=ctor;}},
    console, setInterval,clearInterval,requestAnimationFrame:f=>f(),
    document:{createElement:()=>({children:[],events:{},append(...nodes){this.children.push(...nodes);},setAttribute(){},addEventListener(name,fn){this.events[name]=fn;}})},
  };
  vm.createContext(sandbox);
  vm.runInContext(source,sandbox);
  const panel = new Panel();
  const elements = new Map();
  panel.shadowRoot = {
    getElementById:id=>{
      if(!elements.has(id)) elements.set(id,{value:"",textContent:"",hidden:false,style:{},dataset:{},
        classList:{toggle(){}},setAttribute(){},replaceChildren(...nodes){this.children=nodes;},disabled:false});
      return elements.get(id);
    }
  };
  panel.isConnected=true;
  panel._entry = {entry_id:"one",mode_entity:"sensor.mode",settings:{comfort_min:23,comfort_max:24,horizon:4,prediction_margin:.25},
    current:{mode:"cool",indoor:23.5},sources:{indoor:"sensor.indoor",weather:"weather.home",climate:"climate.ac"}};
  panel._drawCharts=()=>{};
  return panel;
}
test("settings save validates and submits whole band atomically",async()=>{
  const panel=makePanel(), requests=[];
  panel._hass={states:{},callWS:async msg=>{requests.push(msg);return {comfort_min:24,comfort_max:25,horizon:3,prediction_margin:.3};}};
  panel._load=async()=>{};
  panel.$("comfort-min").value="24";
  panel.$("comfort-max").value="25";
  panel.$("horizon").value="3";
  panel.$("margin").value="0.3";
  await panel._saveSettings();
  assert.equal(requests.length,1);
  assert.equal(requests[0].type,"predictive_hvac/panel_settings");
  assert.equal(requests[0].comfort_min,24);
  assert.equal(requests[0].comfort_max,25);
  assert.equal(panel.$("settings-status").textContent,"Settings saved.");
  assert.equal(panel.$("save-settings").disabled,false);
});
test("invalid comfort band is rejected before a request",async()=>{
  const panel=makePanel();
  panel._hass={callWS:()=>{throw Error("must not call WS");}};
  panel.$("comfort-min").value="24";
  panel.$("comfort-max").value="23";
  await panel._saveSettings();
  assert.match(panel.$("settings-status").textContent,/at least 0.5/);
});
test("CSV controls use only fixed actions through the authenticated backend",async()=>{
  const panel=makePanel(), requests=[];
  panel._hass={callWS:async msg=>{requests.push(msg);return {status:"Imported rows"};}};
  panel._load=async()=>{};
  await panel._csv("import");
  assert.equal(requests[0].action,"import");
  assert.equal(requests[0].entry_id,"one");
  assert.equal(panel.$("csv-status").textContent,"Imported rows");
});
test("snapshot refresh preserves dirty settings and updates live data",async()=>{
  const panel=makePanel(), requests=[];
  panel._dirty=true;panel._hours=72;
  const entry=panel._entry;
  panel._hass={states:{},callWS:async msg=>{requests.push(msg);return {entries:[entry],selected:entry,time_zone:"Australia/Perth"};}};
  panel._fillSettings=()=>{throw Error("must not overwrite unsaved form");};
  panel._renderLive=()=>{};
  await panel._load({quiet:true});
  assert.equal(requests[0].hours,72);
  assert.equal(panel.$("system-name").textContent,entry.name??"—");
  assert.equal(panel.$("content").hidden,false);
});
test("unavailable sensor cannot present a stale preferred operating mode",()=>{
  const panel=makePanel();
  panel._hass={states:{"sensor.mode":{state:"unavailable",attributes:{}}}};
  assert.equal(panel._current().preferred_mode,"unknown");
});

test("actual measurements and prior forecasts are plotted at their target timestamps",()=>{
  const panel=makePanel();
  const now=10_000;
  panel._entry.history_end=now;
  panel._entry.history_start=now-24*3600;
  panel._entry.history=[[now-3600,23,30,"off",24,25,26],[now-900,24,31,"cool",25,26,27]];
  panel._entry.current={indoor:24.3,observed_at:now,predicted_1h:25,predicted_2h:26,predicted_4h:27,comfort_min:23,comfort_max:24};
  panel._hass={states:{}};
  panel.$("comparison-horizon").value="1";
  panel._tab="overview";
  const charts=[];
  panel._chart=(_,options)=>charts.push(options);
  // Restore the real method from the class prototype, overridden in the mock.
  Object.getPrototypeOf(panel)._drawCharts.call(panel);
  assert.equal(charts.length,2);
  assert.equal(charts[0].minX,-4);
  assert.equal(charts[0].maxX,4);
  assert.equal(charts[0].series[0].points[0][0],-1);
  assert.equal(charts[0].series[0].points.at(-1)[1],24.3);
  assert.equal(charts[0].series[1].points[0][0],0);
  assert.equal(charts[0].series[1].points[0][1],24);
  assert.equal(charts[0].series[1].points.length,1);
  assert.equal(charts[0].series[2].points.at(-1)[0],4);
});

test("adaptive settings use configurable thresholds and correction limits",async()=>{
  const panel=makePanel(), requests=[];
  panel._hass={states:{},callWS:async msg=>{requests.push(msg);return {configuration:msg,reloading:false};}};
  panel._load=async()=>{};
  panel._fillConfiguration=()=>{};
  for(const [id,value] of Object.entries({"source-indoor":"sensor.room","source-weather":"weather.home","source-climate":"climate.ac","source-permission":"binary_sensor.allow","min-off":"5","min-mode":"30","fan-low-delta":".4","fan-medium-delta":"1","fan-high-delta":"2","setpoint-gain":".75","setpoint-trim":"4","adaptive-interval":"3"}))
    panel.$(id).value=value;
  panel._weatherIds=["weather.home"];
  for(const id of ["enable-control","apply-target","adaptive-fan","adaptive-setpoint"]) panel.$(id).checked=true;
  await panel._saveConfiguration();
  assert.equal(requests.length,1);
  assert.equal(requests[0].adaptive_fan,true);
  assert.equal(requests[0].adaptive_setpoint,true);
  assert.equal(requests[0].setpoint_gain,.75);
  assert.equal(requests[0].fan_high_delta,2);
  assert.equal(requests[0].adaptive_interval_minutes,3);
  panel.$("fan-high-delta").value="1.1";
  await panel._saveConfiguration();
  assert.equal(requests.length,1);
  assert.match(panel.$("configuration-status").textContent,/increase by at least/);
});

test("multiple weather selections persist in priority order with outdoor sensor",async()=>{
  const panel=makePanel(), requests=[];
  panel._hass={states:{"weather.one":{attributes:{friendly_name:"One"}},"weather.two":{attributes:{friendly_name:"Two"}},"weather.three":{attributes:{friendly_name:"Three"}},"sensor.outdoor":{attributes:{device_class:"temperature",friendly_name:"Garden"}}},callWS:async msg=>{requests.push(msg);return {configuration:msg,reloading:false};}};
  panel._load=async()=>{};
  panel._entry.configuration={indoor:"sensor.room",climate:"climate.ac",permission:"",weather_entities:["weather.one","weather.two"],weather_strategy:"priority",outdoor_sensor:"sensor.outdoor",minimum_off_minutes:5,minimum_mode_minutes:30};
  panel._fillConfiguration();
  assert.deepEqual(Array.from(panel._weatherIds),["weather.one","weather.two"]);
  assert.equal(panel.$("source-outdoor").value,"sensor.outdoor");
  assert.equal(panel.$("weather-strategy").value,"priority");
  const row=panel.$("selected-weather").children[1];
  row.children[1].events.click();
  assert.deepEqual(Array.from(panel._weatherIds),["weather.two","weather.one"]);
  await panel._saveConfiguration();
  assert.equal(requests.length,1);
  assert.deepEqual(Array.from(requests[0].weather_entities),["weather.two","weather.one"]);
  assert.equal(requests[0].outdoor_sensor,"sensor.outdoor");
  assert.equal(requests[0].weather_strategy,"priority");
});
test("weather selections cannot be empty or duplicate indoor/outdoor sensor",async()=>{
  const panel=makePanel();
  panel._hass={callWS:()=>{throw Error("must not send");}};
  panel._weatherIds=[];
  await panel._saveConfiguration();
  assert.match(panel.$("configuration-status").textContent,/weather sources/);
  panel._weatherIds=["weather.one"];
  panel.$("source-indoor").value="sensor.room";panel.$("source-outdoor").value="sensor.room";
  await panel._saveConfiguration();
  assert.match(panel.$("configuration-status").textContent,/must be different/);
});
