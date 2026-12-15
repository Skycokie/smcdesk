/**
 * Spawn read-only Python omega_tools — never place orders.
 */
import { spawn } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { tool } from "@future-agi/omega-core";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = path.resolve(__dirname, "..", "..");

function pythonBin(): string {
  if (process.env.OMEGA_PYTHON) return process.env.OMEGA_PYTHON;
  const win = process.platform === "win32";
  const venv = path.join(REPO_ROOT, ".venv", win ? "Scripts" : "bin", win ? "python.exe" : "python");
  return venv;
}

export async function runOmegaTool(args: string[]): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const child = spawn(pythonBin(), ["-m", "src.omega_tools", ...args], {
      cwd: REPO_ROOT,
      env: process.env,
      windowsHide: true,
    });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (d) => {
      stdout += String(d);
    });
    child.stderr.on("data", (d) => {
      stderr += String(d);
    });
    child.on("error", reject);
    child.on("close", (code) => {
      const text = stdout.trim();
      if (!text) {
        reject(new Error(`omega_tools empty stdout (code=${code}): ${stderr.slice(0, 500)}`));
        return;
      }
      // last JSON object line
      const lines = text.split(/\r?\n/).filter(Boolean);
      const last = lines[lines.length - 1];
      try {
        resolve(JSON.parse(last));
      } catch (err) {
        reject(
          new Error(
            `omega_tools JSON parse failed (code=${code}): ${String(err)}; out=${last.slice(0, 400)}; err=${stderr.slice(0, 300)}`,
          ),
        );
      }
    });
  });
}

export const journalSummaryTool = tool({
  name: "journal_summary",
  description:
    "Summarize SMC journal events (setups, rejects, orders, exits) over the last N hours. Read-only.",
  inputSchema: {
    type: "object",
    properties: {
      path: { type: "string", description: "JSONL journal path relative to repo" },
      hours: { type: "number", description: "Lookback hours" },
    },
    additionalProperties: false,
  },
  execute: async (input: { path?: string; hours?: number }) => {
    const pathArg = input.path || "data/journal_pepperstone.jsonl";
    const hours = input.hours ?? 24;
    return runOmegaTool(["journal-summary", "--path", pathArg, "--hours", String(hours)]);
  },
});

export const journalTailTool = tool({
  name: "journal_tail",
  description: "Return the last N journal events as JSON. Read-only.",
  inputSchema: {
    type: "object",
    properties: {
      path: { type: "string" },
      n: { type: "number" },
    },
    additionalProperties: false,
  },
  execute: async (input: { path?: string; n?: number }) => {
    const pathArg = input.path || "data/journal_pepperstone.jsonl";
    const n = input.n ?? 50;
    return runOmegaTool(["journal-tail", "--path", pathArg, "--n", String(n)]);
  },
});

export const scanTool = tool({
  name: "smc_scan",
  description:
    "Run one SMC scan (no orders) on the venue config (Pepperstone CFD or Alpaca). Returns live and recent accepted setups.",
  inputSchema: {
    type: "object",
    properties: {
      config: { type: "string" },
      lookback: { type: "number" },
    },
    additionalProperties: false,
  },
  execute: async (input: { config?: string; lookback?: number }) => {
    const cfg = input.config || "config.pepperstone.yaml";
    const lookback = input.lookback ?? 180;
    return runOmegaTool(["scan", "--config", cfg, "--lookback", String(lookback)]);
  },
});

export const accountTool = tool({
  name: "paper_account",
  description: "Read-only paper account, clock, and open positions. Never places orders.",
  inputSchema: {
    type: "object",
    properties: {
      config: { type: "string" },
    },
    additionalProperties: false,
  },
  execute: async (input: { config?: string }) => {
    const cfg = input.config || "config.pepperstone.yaml";
    return runOmegaTool(["account", "--config", cfg]);
  },
});

export const profilesTool = tool({
  name: "asset_profiles",
  description: "Dump AssetFlow mathematical profiles (pip/lot/contract) for CFD readiness.",
  inputSchema: {
    type: "object",
    properties: {
      assets: { type: "string" },
    },
    additionalProperties: false,
  },
  execute: async (input: { assets?: string }) => {
    const assets = input.assets || "config/assets.pepperstone.yaml";
    return runOmegaTool(["profiles", "--assets", assets]);
  },
});

export const coachTools = [
  journalSummaryTool,
  journalTailTool,
  scanTool,
  accountTool,
  profilesTool,
];
