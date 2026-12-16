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

const limit = 4000;
export async function sdkContext({ question, agent, history = [] }, runtime, workspace) {
  if (!runtime.reference) return "";
  const examples = await sdkExamples(runtime);
  const terms = sdkTerms(question);
  const has = (...words) => words.some(word => terms.has(word));
  const crops = new Set(examples.filter(e => e.setup && has(e.crop)).map(e => e.crop));
  const rotation = has("rotation", "previous", "simulate_sequence", "session.run") ||
    (crops.size > 1 && /\b(siguiente|despu[eé]s|luego|tras|after|following|preceding|followed)\b/i.test(question));
  const grid = has("grid", "scenario", "planting", "fertilizer", "nitrogen", "dose");
  const simulation = rotation || grid || crops.size || has("simulate", "treatment", "experiment", "yield");
  const notes = [];
  function add(text) {
    if (text && notes.join("\n").length + text.length + 1 <= limit) notes.push(text);
  }
  if (agent && workspace) add("Available new Python path: " + workspace.freePath("analysis.py"));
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
      if (grid) add(scenarios);
    }
    // Use real loader expressions from the scripts tested with this build.
    // One setup per crop prevents dozens of similar examples crowding out the API.
    for (const crop of rotation ? [] : crops) {
      const sample = examples.find(e => e.crop === crop && e.setup);
      const assets = [...new Set(sample.setup.match(/data\/[\w.-]+/g) ?? [])];
      const missing = agent && workspace ? assets.filter(p => !workspace.isFile(p)) : null;
      const status = !missing ? "" : missing.length ? " Missing: " + missing.join(", ") : " All these paths exist.";
      add("Example " + sample.name + " (" + crop + ")." + status + "\n" +
        [sample.baseline, sample.setup].filter(Boolean).join("\n"));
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
