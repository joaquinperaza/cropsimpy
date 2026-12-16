// Generate the service's trusted instructions and schemas from this checkout.
// No user files, provider credentials or requests enter this build step.
import { agent as agentRules, declaration } from "../../website/ide/cropy-agent.js";
import { createCropyMcp } from "../../website/ide/cropy-mcp.js";
import { chat, instructions } from "../../website/ide/gemini.js";

const conversion = `When simulating, adapt a matching scripts/*.py example before reading raw files.
Do not create substitute site, soil or weather inputs for an existing experiment. Never copy
files already present just to read them. Use the workspace's original data and ask when unsure.
For data conversion create_script, profile_csv first to inspect the real
delimiter, dates, units, and order. Never send a whole dataset. Ask for ambiguous units,
timezone or interval semantics before converting. Linked inputs are read-only and local.
For sorted hourly or daily weather CSV use copy_example with path scripts/weather_stream.py.
Write a SEPARATE small reusable .py script with the exact python_import returned by copy_example.
Do not modify sys.path. Read the helper's docstring with read_example as needed.
Call convert_csv(source, output, station=..., lat=..., lon=..., elev=..., date=..., rain=..., srad=...,
temp_unit=..., rain_unit=..., srad_unit=..., delimiter=..., decimal=..., date_format=..., formats=('wth','json'),
hour=..., temp=...) for hourly data, or tmax=..., tmin=... instead of hour/temp for daily data.
Use exact header names for data fields. Units: F/C/K, in/mm/cm increments, W/m2 (interval mean),
MJ/m2 or kJ/m2 (interval energy). Output directory must not already exist.
Map actual columns. Simply print(convert_csv(...)). It returns a dict with keys stations, days, rows, files (total). No other keys. Pass unit names, not factors.
For other schemas write streaming Python, iterating open(path) or reading bounded chunks.
Validate station, date ordering, duplicate/missing intervals, required values, units and totals.
Never silently skip bad records or invent optional fields. Use Weather.from_json for cropsimpy
weather JSON. Save the script then run_file, repair and rerun. Check errors before reporting.
If a decision requires the user, explain what is missing without pretending to have completed it.`;

function rules(agent) {
  return instructions(agent ? agentRules : chat).parts[0].text.replace("use Google Gemini", "use Qwen") +
    "\nOnly give runnable Python in fenced python blocks. Never paste annotated signatures, -> return types or the documentation's argument types as a call. Use actual values or quoted example paths." +
    (agent ? "\n" + conversion : '\nReturn a JSON object with string "text" and optional "edit" object ' +
      'containing string fields "path", "before", "after". Never include tool calls.');
}

const tools = await createCropyMcp({}).list();
const catalog = initial => Object.fromEntries(tools.map(tool => {
  const { name, description, parametersJsonSchema } = declaration(tool, initial);
  return [name, { type: "function", function: { name, description, parameters: parametersJsonSchema } }];
}));
process.stdout.write(JSON.stringify({
  chat: rules(false), agent: rules(true), initial: catalog(true), tools: catalog(false),
}) + "\n");
