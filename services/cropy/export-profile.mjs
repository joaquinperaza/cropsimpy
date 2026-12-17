// Generate the service's trusted instructions and schemas from this checkout.
// No user files, provider credentials or requests enter this build step.
import { agent as agentRules, agentInstructions, declaration } from "../../website/ide/cropy-agent.js";
import { createCropyMcp } from "../../website/ide/cropy-mcp.js";
import { chat, instructions } from "../../website/ide/gemini.js";

const investigation = `For a new analysis or simulation call list_files with intent create_script.
An intent is a parameter, never a tool name. For requests about existing files preserve the requested scope.
Use the workspace inventory, exact paths and SDK documentation to choose an approach.
Prefer ordinary Python objects. Only create input files when the task requires them.
For missing facts search by concept, then inspect the matching public interface.
For linked or large data inspect a bounded sample and process the full file locally.
Use profile_csv only on delimited data. Never infer the experiment or its population from an example.
Resolve ambiguity using the conversation and the available evidence. Ask a focused question only
when an essential choice cannot be inferred. Honor the user's chosen inputs across follow-ups.
Never substitute random outputs, fake inputs or mock experiments for measurements or model runs.
If an agronomic choice is essential, ask a brief question about the missing input in field terms.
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

process.stdout.write(JSON.stringify({
  chat: rules(false), agent: rules(true), initial: catalog(true), tools: catalog(false),
  sdk: { agent: rules(true, true), initial: sdkFiles(true), tools: sdkFiles(false) },
}) + "\n");
