/** Offline smoke: Python tools only (no LLM). */
import { runOmegaTool } from "./tools.js";

const summary = await runOmegaTool([
  "journal-summary",
  "--path",
  "tests/fixtures/journal_sample.jsonl",
  "--hours",
  "9999",
]);
console.log(JSON.stringify(summary, null, 2));

const profiles = await runOmegaTool(["profiles", "--assets", "config/assets.pepperstone.yaml"]);
const p = profiles as { count: number };
console.log("profiles", p.count);
