// Prepare a small reference locally, once per task. Only public SDK metadata and
// availability of bundled assets are used. No user file is opened for retrieval.
import { lookupReference, sdkExamples, sdkTerms } from "./cropy-reference.js";

const experiment = `Working with cropsimpy objects:
from cropsimpy.core.simulation import simulate
from cropsimpy.management import Experiment
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather
FileX is a loader for a complete Experiment. Reuse the experiment and modify its Python objects in memory. A bare Treatment leaves fields, controls and initial conditions unset. No DSSAT files need to be generated.
n is a treatment number. t = experiment.treatment(n) selects levels. Level 0 means absent.
control = experiment.simulation_control(t.sm)
planting = experiment.planting(t.mp)
initial = experiment.initial_condition(t.ic)
Independent run: result = simulate(experiment, n, weather=weather, soil=soil, cultivar=cultivar, ecotype=ecotype, species=species, outputs={"Summary.OUT"})
result.summary["HWAM"] is dry yield in kg/ha. Omit outputs for daily series. display(rows, title="Results") accepts a list of dictionaries in the IDE.`;

const scenarios = `Independent scenarios use simulate. Keep the same site, initial state and non-varied management. With START=S use a common start BEFORE all sowings, within the weather series. Explicitly state any assumed earlier initial conditions.
from datetime import date, timedelta
control.general.sdate = min(control.general.sdate, min(dates) - timedelta(days=1))
initial.icdat = control.general.sdate
For each datetime.date d: planting.pdate = d. Move date-dependent operations with sowing. For t.mf > 0:
apps = experiment.fertilizer(t.mf).applications
For a single recorded dose at planting: apps[0].fdate, apps[0].famn = d, rate
For multiple doses account for the starter, scale from original rates so all famn sum to requested kg N/ha, including 0. Check summary PDAT (YYYYDDD), NICM (total N applied, kg/ha), MDAT (maturity), HWAM. For a matrix use a row per date with one column per dose. Print compact results as well as display().`;

const sequence = `Continuous rotations: from cropsimpy.core.session import Session
Use one fresh Session("Q") per independent sequence. In one saved script call session.run(experiment, n, weather=weather, soil=soil, cultivar=cultivar, ecotype=ecotype, species=species) for each crop in order. It returns a list. The same session carries water, nitrogen and organic matter through the fallow. Separate simulate calls reset soil. Use a single continuous weather series and common soil, adjust all dates, hold subsequent management constant. Check harvest before the next sowing, SWTD against SWTDi, NIAD against NIADi, and compare HWAM. State assumptions. In this build soybean harvest residues are incomplete.`;

const windows = `Independent weather scenarios: use a separate unmodified baseline per crop. From its Summary.OUT:
from cropsimpy.core.dates import from_yrdoy
from datetime import timedelta
from copy import deepcopy
p,a,h = (from_yrdoy(int(summary[k])) for k in ("PDAT","ADAT","HDAT"))
Check positive date codes first. from_yrdoy returns a datetime.date. Print p, a, h directly. Only WeatherDay has day.date. p=sowing, a=anthesis/silking, h=harvest. D=(h-p).days+1. Use this crop cycle, NEVER len(weather.days) or weather-file endpoints. For k equal parts use edges = [i*D//k for i in range(k+1)] and for lo, hi in zip(edges, edges[1:]) so each day belongs to one part. For weekly windows use lo in range(0,D,7), hi=min(lo+7,D). Each scenario starts from original weather:
w = deepcopy(weather)
for day in w.days:
    if lo <= (day.date-p).days < hi and day.srad is not None:
        day.srad *= 1 - percent/100
Pass weather=w to simulate. Leave all other days unchanged. Loss % = 100*(baseline HWAM - scenario HWAM)/baseline HWAM if baseline > 0. Print control yields, dates and a compact summary. Use plt.subplots and plt.show() for plots.`;

const nitrogen = `For an N response study, select ONE treatment n with t.mf > 0. Never use treatment numbers as doses: they may vary irrigation with identical N. Keep n, water regime, dates, soil and all other inputs FIXED. Change only the requested factors. Use the same rates per cultivar, including a zero control unless specified otherwise. State any chosen rates.
apps = experiment.fertilizer(t.mf).applications
original = [app.famn for app in apps]
total = sum(original)
The model rounds each application to whole kg N/ha. For each cultivar and whole-number rate use cumulative rounding, preserving the target sum:
applied = 0
for i, app in enumerate(apps):
    target = round(rate*sum(original[:i+1])/total) if total else rate
    app.famn = target - applied
    applied = target
Run simulate with the SAME n. Verify actual N and maturity:
s = result.summary
assert abs(s["NICM"] - rate) < 0.5 and s["MDAT"] > s["PDAT"]
Print actual NICM and HWAM for every combination. Report gain against the same cultivar at zero N. Confirm distinct NICM values. If a check fails, fix the application schedule and keep the assertion strict.`;

const varieties = `For each real cultivar ID, load cultivar = Cultivar.from_cul(cul_path, id) and ecotype = Ecotype.from_eco(eco_path, cultivar.eco). Set level = experiment.cultivar(t.cu) then level.ingeno, level.cname = cultivar.id, cultivar.name. Hold site, treatment and management constant. Include a zero-N comparison when testing fertilizer response. Use summary["HWAM"] (kg dry grain/ha) and summary["NICM"] (kg N applied/ha). Print actual values. A .CUL is a fixed-width catalog, never a CSV.`;

// Follow short corrections and extensions back to the task they refer to.
// Only user text selects topics. Do not include past text in the SDK guide.
function taskTopics(question, history) {
  let text = question;
  let latest = question;
  for (let i = history.length - 2; i >= 0; i -= 2) {
    if (/\b(solo|solamente|[uú]nicamente|only|instead of|en vez de)\b/i.test(latest)) break;
    const follow = /\b(mismo|misma|igual|correg[ií]|corrig[eí]|usaste|anterior|same|instead|fix|also|again|previous|repite|repet[ií])(?!\p{L})/iu;
    if (!follow.test(latest) && !/\bahora\b.*\b(ciclo|largo|clima|duraci[oó]n)\b/i.test(latest)) break;
    latest = history[i].text;
    text += "\n" + latest;
  }
  return text;
}

function isSequence(text, crops, has) {
  if (has("rotation", "simulate_sequence", "session.run") ||
      /\b(antecesor(?:es)?|predecessors?|previous crops?|cultivos? (?:previos?|anteriores?))\b/i.test(text)) return true;
  if (crops.size < 2) return false;
  // "weeks after sowing" and "after flowering" refer to time within the same crop.
  if (/\bfollowed by\b/i.test(text)) return true;
  for (const [, word] of text.matchAll(/\b([a-záéíóúñ]+)\s+siguiente\b/gi)) {
    if ([...sdkTerms(word)].some(term => crops.has(term) || term === "crop")) return true;
  }
  for (const [, word] of text.matchAll(/\b(?:after|following|preceding|tras|despu[eé]s(?: de)?|luego(?: de)?)\s+(?:(?:the|el|la|un|una)\s+)?([a-záéíóúñ]+)/gi)) {
    if ([...sdkTerms(word)].some(term => crops.has(term))) return true;
  }
  return false;
}

const assetPaths = sample => [...new Set(sample.setup.match(/data\/[\w.-]+/g) ?? [])];

const limit = 4000;
export async function sdkContext({ question, agent, history = [] }, runtime, workspace) {
  if (!runtime.reference) return "";
  const examples = await sdkExamples(runtime);
  const topic = taskTopics(question, history);
  const terms = sdkTerms(topic);
  const has = (...words) => words.some(word => terms.has(word));
  const setups = new Map();
  for (const e of examples) if (e.setup && !setups.has(e.crop)) setups.set(e.crop, e);
  const crops = new Set([...setups.keys()].filter(crop => has(crop)));
  const rotation = isSequence(topic, crops, has);
  const timing = has("radiation") || (has("third") && has("cycle", "planting", "weather"));
  const cultivar = has("cultivar", "genotype");
  const grid = has("grid", "scenario", "fertilizer", "nitrogen", "dose") || (has("planting") && !timing);
  const simulation = rotation || timing || grid || crops.size || has("simulate", "treatment", "experiment", "yield");
  // For an open choice, prefer a complete example with named varieties and
  // a recorded N schedule. Never silently change the crop specified by the user.
  const openCrop = /\b(?:(?:any|whatever|whichever) crop|(?:choose|pick) (?:a |the )?crop|cualquier cultivo|eleg[ií] (?:un |el )?cultivo|cultivo que (?:quieras|elijas|tengas))\b/i;
  if (!crops.size && cultivar && simulation && openCrop.test(question)) {
    const options = [...setups.values()].filter(e => e.cultivars?.length >= 3);
    const score = e => (agent && workspace && assetPaths(e).every(p => workspace.isFile(p)) ? 4 : 0) +
      (grid && /Recorded fertilizer total [1-9]/.test(e.baseline) ? 2 : 0) + (/MF=[1-9]/.test(e.baseline) ? 1 : 0);
    const selected = options.sort((a, b) => score(b) - score(a))[0];
    if (selected) crops.add(selected.crop);
  }
  const notes = [];
  function add(text) {
    if (text && notes.join("\n").length + text.length + 1 <= limit) notes.push(text);
  }
  if (agent && workspace) {
    if (topic === question) add("Available new Python path: " + workspace.freePath("analysis.py"));
    else add("Follow-up. For edit_active, read and update the original active script in place. Preserve existing scenarios when extending the analysis.");
  }
  // Exact symbols take precedence. A short follow-up can reuse the preceding
  // question for ranking, without copying answer text into the reference.
  const symbols = question.match(/\b[A-Z]\w*\.\w+|\b\w+_\w+\b/g);
  if (symbols) {
    for (const symbol of [...new Set(symbols)].slice(0, 3)) {
      const { results: [item] } = await lookupReference({ query: symbol.slice(0, 200), limit: 1 }, runtime);
      if (item) add([item.signature || item.name, item.text.slice(0, 480)].join("\n"));
    }
  }
  if (simulation) {
    if (rotation) {
      add(sequence);
      const sample = examples.find(e => e.name === "scripts/crop_sequence.py");
      if (sample) {
        add("Working sequence example: " + sample.name + ". " + sample.text.split("\n")[0]);
        add("read_example returns its complete setup and grow(session, crop, sowing) helper. Copy the script and adapt the final calls, reusing grow and its checks. Keep the fallow. Print each result and the difference.");
      }
    } else {
      add(experiment);
      if (timing) {
        add(windows);
        if (has("week", "anthesis")) {
          add("On a weeks axis starting at 0, mark anthesis at (a-p).days/7 when requested. Only draw event markers on time axes.");
        } else {
          add("For yield curves plot x = radiation reduction (%) and y = HWAM (kg/ha). Use one figure and one curve per period per crop. No dates or growth stage markers on a percentage axis. Report the loss at the requested rate from that row, not the maximum over rates.");
        }
      }
      if (cultivar) add(varieties);
      if (grid && !timing) {
        const ratesOnly = has("nitrogen", "fertilizer", "dose") && !has("planting", "date");
        const noSchedule = crops.size === 1 && /MF=0\b/.test(setups.get([...crops][0]).baseline);
        if (noSchedule) {
          add("The first treatment has no fertilizer level (MF=0). Do not dereference a missing fertilizer. Check for another matching treatment with MF>0. If none exists, request an application schedule or define one explicitly in memory before varying N.");
        } else add(ratesOnly ? nitrogen : scenarios);
      }
    }
    // Use real loader expressions from the scripts tested with this build.
    // One setup per crop prevents dozens of similar examples crowding out the API.
    for (const crop of rotation ? [] : crops) {
      const sample = setups.get(crop);
      const assets = assetPaths(sample);
      const missing = agent && workspace ? assets.filter(p => !workspace.isFile(p)) : null;
      const status = !missing ? "" : missing.length ? " Missing: " + missing.join(", ") : " All these paths exist.";
      const compact = timing || crops.size > 1;
      const label = compact ? crop + " " + (sample.baseline?.match(/n=\d+/)?.[0] ?? "") :
        "Example " + sample.name + " (" + crop + ").";
      add(label + status + "\n" + [!compact && sample.baseline, sample.setup].filter(Boolean).join("\n"));
      if (cultivar && sample.cultivars?.length) {
        add(crop + " bundled IDs (name, ecotype): " +
          sample.cultivars.map(c => c.id + " (" + c.name + ", " + c.eco + ")").join(", "));
      }
    }
  }
  const previous = history.at(-2)?.text ?? "";
  const query = terms.size < 3 ? question + " " + previous : question;
  if (!symbols && query.trim() && (!simulation || !agent || !crops.size)) {
    const { results } = await lookupReference({ query: query.slice(0, 200), limit: 3 }, runtime);
    for (const item of results) {
      add([item.signature || item.name, item.text.slice(0, 680)].join("\n"));
    }
  }
  return notes.join("\n");
}
