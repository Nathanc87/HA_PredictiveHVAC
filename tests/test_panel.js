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
    document:{createElement:()=>({})},
  };
  vm.createContext(sandbox);
  vm.runInContext(source,sandbox);
  const panel = new Panel();
  const elements = new Map();
  panel.shadowRoot = {
    getElementById:id=>{
      if(!elements.has(id)) elements.set(id,{value:"",textContent:"",hidden:false,style:{},dataset:{},
        classList:{toggle(){}},setAttribute(){},replaceChildren(){},disabled:false});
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
