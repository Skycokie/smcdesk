/**
 * Four-role Omega crew: analyze paper journal and propose config patches.
 * No order placement tools are registered.
 */
import {
  agent,
  createOmega,
  createProviderFromModel,
  defineCrew,
  type OmegaApp,
} from "@future-agi/omega-core";
import { coachTools } from "./tools.js";

export function buildCoachApp(model = process.env.OMEGA_MODEL ?? "openai:gpt-4o-mini"): OmegaApp {
  const provider = createProviderFromModel(model);
  return createOmega({
    providers: [provider],
    tools: coachTools,
    memory: true, // Omega Memory preset — persists coaching context across turns
    agents: [
      agent({
        id: "smc_analyst",
        name: "SMC Analyst",
        model,
        tools: ["journal_summary", "journal_tail", "smc_scan"],
        instructions: [
          "You coach an SMC/ICT paper scalper on Pepperstone CFDs (FX, XAU, US500, NAS100).",
          "Use journal_summary (by_symbol, exit_reasons, size_zero) and journal_tail; optionally smc_scan.",
          "Explain confluence misses (score, CISD, chase, RR) and distal_break / structure_mss exits.",
          "Never suggest placing live orders. Cite concrete reject_reasons and scores.",
          "Output short bullets with evidence from tool results.",
        ].join(" "),
      }),
      agent({
        id: "flow_reviewer",
        name: "Flow Reviewer",
        model,
        tools: ["journal_summary", "asset_profiles", "smc_scan"],
        instructions: [
          "Review AssetFlow / imbalance vs CFD setups (lots, pip, contract_size).",
          "Use asset_profiles for pip/lot math; relate ATR/pips when relevant.",
          "Note when flow_aligned would help scoring. No orders.",
        ].join(" "),
      }),
      agent({
        id: "risk_coach",
        name: "Risk Coach",
        model,
        tools: ["journal_summary", "paper_account", "journal_tail"],
        instructions: [
          "Review halt risk, CFD lot sizing, size_zero spikes, spread rejects, exit PnL from the journal.",
          "Use paper_account read-only (degraded is OK). Flag aggressive notional_pct / take_profit_pct / max_trades.",
          "Never place or recommend live market orders.",
        ].join(" "),
      }),
      agent({
        id: "playbook",
        name: "Playbook Writer",
        model,
        tools: ["journal_summary"],
        instructions: [
          "Synthesize prior specialist notes into ONE dated proposal for Pepperstone paper.",
          "Propose only: scoring.threshold, scoring.weights.*, risk.notional_pct, risk.max_spread_bps, risk.max_open_positions, exits.take_profit_pct, exits.mode, session.killzones.",
          "Include a YAML fenced block labeled proposal.yaml with only those keys.",
          "Improve expectancy without chasing. Cite journal evidence. No orders.",
        ].join(" "),
      }),
    ],
    defaultAgent: "smc_analyst",
  });
}

export function buildCoachCrew(app: OmegaApp) {
  return defineCrew({
    app,
    tasks: [
      {
        id: "smc_review",
        agent: "smc_analyst",
        description:
          "Review last {hours}h of journal at {journalPath} and config {configPath}. List top reject patterns and any accepted setups.",
        expectedOutput: "Bullets with reject_reasons counts and 2–4 concrete observations.",
      },
      {
        id: "flow_review",
        agent: "flow_reviewer",
        description:
          "Given the SMC review, check AssetFlow profiles and whether flow/score alignment would help for {venue} paper.",
        expectedOutput: "Short flow notes + any profile math caveats.",
        context: ["smc_review"],
      },
      {
        id: "risk_review",
        agent: "risk_coach",
        description:
          "Risk-check paper account and journal for {hours}h. Comment on size, halt, and order frequency.",
        expectedOutput: "Risk bullets with numbers from tools.",
        context: ["smc_review"],
      },
      {
        id: "proposal",
        agent: "playbook",
        description:
          "Write today's coaching proposal for improving paper expectancy on {venue}. Merge SMC, flow, and risk notes. Include a ```yaml proposal.yaml``` block.",
        expectedOutput: "Markdown proposal + yaml fence with scoring/risk/exits knobs only.",
        context: ["smc_review", "flow_review", "risk_review"],
      },
    ],
  });
}
