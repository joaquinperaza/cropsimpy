// Generate the service's trusted instructions and schemas from this checkout.
// No user files, provider credentials or requests enter this build step.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { agent as agentRules, agentInstructions, declaration } from "../../website/ide/cropy-agent.js";
import { createCropyMcp } from "../../website/ide/cropy-mcp.js";
import { chat, instructions } from "../../website/ide/gemini.js";

const investigation = `For a new analysis or simulation call list_files with intent create_script.
An intent is a parameter, never a tool name. For requests about existing files preserve the requested scope.
Use the workspace inventory, exact paths and SDK documentation to choose an approach.
Prefer ordinary Python objects. Inspect the actual SDK before writing unfamiliar code.
For successive crops compare continuous sequences using the package's state carryover API.
Verify dates and units in each treatment. Inspect fixed dates in imported experiments, including
emergence, weather coverage, initialization and any inputs retained from the baseline. Check that
the simulation actually applied the requested management, matured and covered all requested years.
For comparisons isolate independent scenarios, and keep all other choices equal where possible.
A response to an input requires multiple distinct realized levels of that input within each group.
Check coverage of the group-by-level combinations and compare against a common control. A run at
one fixed level cannot establish a response. If coverage is incomplete, repair the script and rerun.
Do not invent cultivars, weather, dates or field conditions. For a demonstration use compatible,
documented inputs in the workspace and state assumptions. Report any unavailable evidence.
Print compact results and diagnostic counts from the saved script, not just plots or table counts.
Only create input files when the task requires them.
For missing facts search by concept, then inspect the matching public interface.
Use search_sdk and inspect_sdk for classes and function signatures. Only two short run_python
diagnostics are available. Save all simulations in a .py file with write_file, then use run_file.
For every simulated treatment assert dates, management totals and completed harvests before reporting.
Each fertilizer application has its own famn. For seasonal N targets replace the whole schedule or
account for all retained events. Verify realized kg N/ha using result.summary['NICM'] against each
target. Do not label a single application as the seasonal total.
When splitting a date range into periods, assert full coverage with no shared days or gaps.
Use half-open intervals or start the next period one day after the previous inclusive end.
Calendar fractions are not observed phenological stages.
Never substitute zeros for missing values. Only assign measured or documented dates of emergence,
otherwise let the model calculate them. Prefer modifying existing public fields over rebuilding input records.
For linked or large data inspect a bounded sample and process the full file locally.
Use profile_csv only on delimited data. Never infer the experiment or its population from an example.
Resolve ambiguity using the conversation and the available evidence. Ask a focused question only
when an essential choice cannot be inferred. Honor the user's chosen inputs across follow-ups.
Never substitute random outputs, fake inputs or mock experiments for measurements or model runs.
If an agronomic choice is essential, ask a brief question about the missing input in field terms.
Report differences at comparable times. State the actual management assumptions, including timing,
and mention if inputs were transferred from another site. Do not claim local calibration without evidence.
Report measured results. Do not infer causal mechanisms from endpoints alone. If asked to explain a
cause, distinguish measured drivers from hypotheses. Never claim a flux or duration that was not measured.
Verify units, data coverage, run results and requested artifacts. Check the number of completed seasons
and the years in the returned evidence. A program that printed results may still have missed seasons. Report assumptions and limitations.
Never claim success after a partial or failed run. Keep messages in the user's language.`;

function rules(agent, sdk = false) {
  const actions = sdk ? agentInstructions(true) : agentRules;
  return instructions(agent ? actions : chat).parts[0].text +
    "\nOnly give runnable Python in fenced python blocks. Never paste annotated signatures as executable code." +
    (agent ? "\n" + investigation : '\nReturn a JSON object with string "text" and optional "edit" object ' +
      'containing string fields "path", "before", "after". Never include tool calls.');
}

const tools = await createCropyMcp({}).list();
const catalog = initial => Object.fromEntries(tools.map(tool => {
  const { name, description, parametersJsonSchema } = declaration(tool, initial);
  return [name, { type: "function", function: { name, description, parameters: parametersJsonSchema } }];
}));
// The IDE holds edit revisions locally. Older clients still use the original schema.
function sdkFiles(initial) {
  const { read_file, write_file } = structuredClone(catalog(initial));
  read_file.function.description = "Read workspace text, including unsaved edits. Read the complete script before a rewrite.";
  write_file.function.description = "Write a new path with complete content. To rewrite an existing Python file read it fully first. The IDE checks for concurrent edits.";
  delete write_file.function.parameters.properties.revision;
  return { read_file, write_file };
}

// Publish only API metadata from the same source as the IDE. Browser-supplied
// excerpts, examples and user files cannot add facts to the shared vocabulary.
function sdkCatalog() {
  const dir = mkdtempSync(join(tmpdir(), "cropy-reference-"));
  try {
    const builder = fileURLToPath(new URL("../../website/build_reference.py", import.meta.url));
    const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
    const reference = execFileSync(python, ["-B", builder, dir], { encoding: "utf8" }).trim();
    const { entries, version } = JSON.parse(readFileSync(join(dir, reference), "utf8"));
    const items = entries.filter(e => e.signature && e.text.startsWith("from cropsimpy"))
      .map(e => [e.name, e.signature, e.text.split("\n")[0], e.fields ?? {}]);
    return { reference, version, items };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

process.stdout.write(JSON.stringify({
  catalog: sdkCatalog(),
  chat: rules(false), agent: rules(true), initial: catalog(true), tools: catalog(false),
  sdk: { agent: rules(true, true), initial: sdkFiles(true), tools: sdkFiles(false) },
}) + "\n");
