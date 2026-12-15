/**
 * One Omega coaching cycle → data/omega/proposals/YYYY-MM-DD.md
 * On paper configs, auto-applies the proposal via Python learner gate.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { buildCoachApp, buildCoachCrew } from "./crew.js";
import { REPO_ROOT, runOmegaTool } from "./tools.js";

type OmegaConfig = {
  model?: string;
  journalPath?: string;
  configPath?: string;
  venue?: string;
  proposalsDir?: string;
  watchMinutes?: number;
};

function loadOmegaConfig(): OmegaConfig {
  const p = path.join(REPO_ROOT, "omega", "omega.json");
  if (!fs.existsSync(p)) return {};
  return JSON.parse(fs.readFileSync(p, "utf8")) as OmegaConfig;
}

function todayStamp(): string {
  // Minute-level stamp so same-day coach runs do not overwrite each other
  return new Date().toISOString().replace(/[:.]/g, "-").slice(0, 16);
}

function extractYamlFence(md: string): string | null {
  const m =
    md.match(/```yaml\s+proposal\.yaml\s*([\s\S]*?)```/i) ||
    md.match(/```yaml\s*([\s\S]*?)```/i);
  return m ? m[1].trim() : null;
}

function stringifyResult(result: unknown): string {
  if (typeof result === "string") return result;
  if (result && typeof result === "object") {
    const r = result as Record<string, unknown>;
    if (typeof r.content === "string") return r.content;
    if (typeof r.output === "string") return r.output;
    if (typeof r.text === "string") return r.text;
    try {
      return JSON.stringify(result, null, 2);
    } catch {
      return String(result);
    }
  }
  return String(result);
}

function pythonBin(): string {
  if (process.env.OMEGA_PYTHON) return process.env.OMEGA_PYTHON;
  const win = process.platform === "win32";
  return path.join(REPO_ROOT, ".venv", win ? "Scripts" : "bin", win ? "python.exe" : "python");
}

function configMode(configPath: string): string {
  const abs = path.isAbsolute(configPath) ? configPath : path.join(REPO_ROOT, configPath);
  if (!fs.existsSync(abs)) return "paper";
  const text = fs.readFileSync(abs, "utf8");
  const m = text.match(/^\s*mode\s*:\s*(\w+)/m);
  return (m?.[1] || "paper").toLowerCase();
}

async function autoApplyProposal(yamlPath: string, configPath: string): Promise<void> {
  if (configMode(configPath) !== "paper") {
    console.log(`Skip auto-apply: config mode is not paper (${configPath})`);
    return;
  }
  await new Promise<void>((resolve) => {
    const child = spawn(
      pythonBin(),
      ["-m", "src.learn", "--apply-proposal", yamlPath, "--config", configPath],
      { cwd: REPO_ROOT, env: process.env, windowsHide: true },
    );
    let out = "";
    let err = "";
    child.stdout.on("data", (d) => {
      out += String(d);
    });
    child.stderr.on("data", (d) => {
      err += String(d);
    });
    child.on("close", (code) => {
      const text = (out || err).trim();
      console.log(text || `auto-apply exit=${code}`);
      resolve();
    });
    child.on("error", (e) => {
      console.error("auto-apply spawn failed:", e);
      resolve();
    });
  });
}

export async function runCoachOnce(opts?: {
  hours?: number;
  journalPath?: string;
  configPath?: string;
}): Promise<{ mdPath: string; yamlPath: string | null }> {
  const cfg = loadOmegaConfig();
  const model = process.env.OMEGA_MODEL || cfg.model || "openai:gpt-4o-mini";
  const journalPath = opts?.journalPath || cfg.journalPath || "data/journal_pepperstone.jsonl";
  const configPath =
    opts?.configPath ||
    process.env.SMC_CONFIG ||
    cfg.configPath ||
    "config.pepperstone.yaml";
  const venue = cfg.venue || "pepperstone";
  const hours = opts?.hours ?? 24;
  const proposalsDir = path.join(REPO_ROOT, cfg.proposalsDir || "data/omega/proposals");
  fs.mkdirSync(proposalsDir, { recursive: true });

  let summary: unknown = {};
  try {
    summary = await runOmegaTool([
      "journal-summary",
      "--path",
      journalPath,
      "--hours",
      String(hours),
    ]);
  } catch (err) {
    summary = { error: String(err) };
  }

  const app = buildCoachApp(model);
  const crew = buildCoachCrew(app);
  const kick = await crew.kickoff({
    hours: String(hours),
    journalPath,
    configPath,
    venue,
  });

  const body = stringifyResult(kick);
  const stamp = todayStamp();
  const mdPath = path.join(proposalsDir, `${stamp}.md`);
  const header = [
    `# Omega coaching proposal — ${stamp}`,
    "",
    `- model: \`${model}\``,
    `- journal: \`${journalPath}\``,
    `- config: \`${configPath}\``,
    `- hours: ${hours}`,
    "",
    "## Journal snapshot",
    "```json",
    JSON.stringify(summary, null, 2),
    "```",
    "",
    "## Crew output",
    "",
  ].join("\n");
  fs.writeFileSync(mdPath, header + body + "\n", "utf8");

  const yaml = extractYamlFence(body);
  let yamlPath: string | null = null;
  if (yaml) {
    yamlPath = path.join(proposalsDir, `${stamp}.proposal.yaml`);
    fs.writeFileSync(yamlPath, yaml + "\n", "utf8");
  }

  console.log(`Wrote ${mdPath}`);
  if (yamlPath) {
    console.log(`Wrote ${yamlPath}`);
    await autoApplyProposal(yamlPath, configPath);
  }
  return { mdPath, yamlPath };
}

async function sleep(ms: number) {
  await new Promise((r) => setTimeout(r, ms));
}

async function main() {
  const watch = process.argv.includes("--watch");
  const cfg = loadOmegaConfig();
  const minutes = Number(process.env.OMEGA_WATCH_MINUTES || cfg.watchMinutes || 60);

  if (!watch) {
    await runCoachOnce();
    return;
  }

  console.log(`Omega coach watch every ${minutes}m (Ctrl+C to stop)`);
  for (;;) {
    try {
      await runCoachOnce();
    } catch (err) {
      console.error("coach cycle failed:", err);
    }
    await sleep(Math.max(1, minutes) * 60_000);
  }
}

const thisFile = fileURLToPath(import.meta.url);
const isMain = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(thisFile);

if (isMain) {
  main().catch((err) => {
    console.error(err);
    process.exit(1);
  });
}
