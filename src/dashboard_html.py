"""Inline HTML/CSS/JS for the SMC Desk sidebar dashboard."""

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>SMC Desk</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Sora:wght@400;550;650&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg0: #07110e;
      --bg1: #0c1a15;
      --panel: rgba(14, 28, 22, 0.92);
      --line: #1f3a2f;
      --text: #e7f3ec;
      --muted: #8eab9a;
      --accent: #c8f542;
      --long: #3dd68c;
      --short: #ff6b7a;
      --warn: #f0c24b;
      --chip: #143028;
      --side: #0a1612;
      --side-w: 260px;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      font-family: "Sora", system-ui, sans-serif;
      color: var(--text);
      background:
        radial-gradient(900px 500px at 10% -10%, #163d2c 0%, transparent 55%),
        radial-gradient(700px 420px at 100% 0%, #1a2f45 0%, transparent 50%),
        linear-gradient(180deg, var(--bg0), var(--bg1));
    }
    .shell { display: grid; grid-template-columns: var(--side-w) 1fr; min-height: 100vh; }
    .sidebar {
      background: var(--side);
      border-right: 1px solid var(--line);
      padding: 20px 14px;
      display: flex; flex-direction: column; gap: 18px;
      position: sticky; top: 0; height: 100vh;
    }
    .brand {
      font-size: 22px; font-weight: 650; letter-spacing: -0.03em; margin: 0;
      padding: 0 8px;
    }
    .side-meta {
      display: grid; gap: 6px; padding: 0 8px;
      font-family: "IBM Plex Mono", monospace; font-size: 11px; color: var(--muted);
    }
    .side-meta .pill-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
    .pill {
      display: inline-flex; align-items: center; gap: 6px;
      padding: 4px 8px; border-radius: 999px;
      background: var(--chip); border: 1px solid var(--line);
      font-size: 11px; font-family: "IBM Plex Mono", monospace; color: var(--text);
    }
    .pill.live { border-color: #3a5a20; color: var(--accent); }
    .pill.warn { border-color: #6a5a20; color: var(--warn); }
    .side-pnl {
      margin-top: 4px; padding: 10px 10px 12px; border-radius: 12px;
      border: 1px solid var(--line); background: rgba(14, 28, 22, 0.72);
      display: grid; gap: 8px;
    }
    .side-pnl .label { margin: 0; }
    .side-pnl-row {
      display: flex; justify-content: space-between; gap: 8px; align-items: baseline;
      font-family: "IBM Plex Mono", monospace; font-size: 11px;
    }
    .side-pnl-row span:last-child { color: var(--text); text-align: right; }
    .side-pnl-syms {
      display: grid; gap: 4px; max-height: 120px; overflow: auto;
      font-family: "IBM Plex Mono", monospace; font-size: 10px; color: var(--muted);
    }
    .side-pnl-syms div { display: flex; justify-content: space-between; gap: 6px; }
    .side-verdict {
      font-size: 11px; line-height: 1.35; padding: 8px 9px; border-radius: 10px;
      border: 1px solid var(--line); background: var(--chip);
      font-family: "IBM Plex Mono", monospace;
    }
    .side-verdict.ok { border-color: #3a5a20; color: var(--accent); }
    .side-verdict.weak { border-color: #6a5a20; color: var(--warn); }
    .side-verdict.live { border-color: #6a3038; color: var(--short); }
    nav { display: grid; gap: 4px; margin-top: 8px; }
    .nav-btn {
      appearance: none; border: 1px solid transparent; background: transparent;
      color: var(--muted); text-align: left; padding: 10px 12px; border-radius: 10px;
      font: inherit; font-size: 13px; cursor: pointer;
    }
    .nav-btn:hover { background: rgba(200,245,66,0.06); color: var(--text); }
    .nav-btn.active {
      background: rgba(200,245,66,0.12); border-color: #3a5a20; color: var(--accent);
    }
    .main { padding: 22px 28px 36px; min-width: 0; }
    .view { display: none; }
    .view.active { display: block; }
    .view-head { margin-bottom: 18px; }
    .view-head h1 {
      margin: 0; font-size: clamp(26px, 3vw, 34px); font-weight: 650;
      letter-spacing: -0.03em;
    }
    .view-head p { margin: 8px 0 0; color: var(--muted); font-size: 14px; max-width: 56ch; }
    .banner {
      display: none; margin-bottom: 14px; padding: 10px 14px; border-radius: 12px;
      border: 1px solid #6a5a20; background: rgba(240,194,75,0.1); color: var(--warn);
      font-size: 13px;
    }
    .banner.show { display: block; }
    .err { color: var(--warn); font-size: 13px; margin-bottom: 12px; }
    .strip {
      display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px;
      font-family: "IBM Plex Mono", monospace; font-size: 12px;
    }
    .metrics {
      display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px;
      margin-bottom: 16px;
    }
    .card {
      background: var(--panel); border: 1px solid var(--line); border-radius: 14px;
      padding: 14px 16px;
    }
    .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; }
    .value { font-size: 22px; margin-top: 8px; font-variant-numeric: tabular-nums; font-family: "IBM Plex Mono", monospace; }
    .ok { color: var(--long); }
    .bad { color: var(--short); }
    .warnc { color: var(--warn); }
    .accent { color: var(--accent); }
    .panel {
      background: var(--panel); border: 1px solid var(--line); border-radius: 16px; overflow: hidden;
    }
    .panel h2 {
      margin: 0; padding: 14px 16px; font-size: 12px; letter-spacing: 0.08em;
      text-transform: uppercase; color: var(--muted); border-bottom: 1px solid var(--line);
    }
    .scroll { max-height: 58vh; overflow: auto; }
    .scroll.sm { max-height: 28vh; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; font-family: "IBM Plex Mono", monospace; }
    th, td { text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--line); vertical-align: top; }
    th { color: var(--muted); font-weight: 550; font-size: 10px; text-transform: uppercase; position: sticky; top: 0; background: #0e1c16; }
    .side-long { color: var(--long); font-weight: 600; }
    .side-short { color: var(--short); font-weight: 600; }
    .tag {
      display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 10px;
      background: var(--chip); border: 1px solid var(--line);
    }
    .tag.accept { color: var(--long); border-color: #24563a; }
    .tag.reject { color: var(--short); border-color: #5a2a32; }
    .tag.info { color: var(--warn); }
    .tag.order { color: var(--accent); border-color: #4a6a1f; }
    .feed-item { padding: 10px 14px; border-bottom: 1px solid var(--line); font-size: 12.5px; }
    .feed-meta { color: var(--muted); font-family: "IBM Plex Mono", monospace; font-size: 11px; margin-bottom: 4px; }
    .mono { font-family: "IBM Plex Mono", monospace; }
    .empty { color: var(--muted); padding: 18px; font-size: 13px; }
    .reasons { color: var(--muted); max-width: 280px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .pos { display: flex; justify-content: space-between; gap: 8px; padding: 10px 14px; border-bottom: 1px solid var(--line); font-family: "IBM Plex Mono", monospace; font-size: 12px; }
    .proposal { padding: 12px 14px; border-bottom: 1px solid var(--line); }
    .proposal pre {
      margin: 8px 0 0; white-space: pre-wrap; word-break: break-word;
      color: var(--muted); font-size: 11px; max-height: 220px; overflow: auto;
      font-family: "IBM Plex Mono", monospace;
    }
    .live-grid { display: grid; grid-template-columns: 1.45fr 1fr; gap: 14px; }
    .stack { display: grid; gap: 14px; }
    .filters { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; align-items: end; }
    .field { display: grid; gap: 6px; }
    .field label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em; }
    input, select, button.btn {
      font: inherit; font-size: 13px; color: var(--text);
      background: #0e1c16; border: 1px solid var(--line); border-radius: 10px;
      padding: 9px 12px;
    }
    input:focus, select:focus { outline: 1px solid #3a5a20; }
    .btn {
      cursor: pointer; background: rgba(200,245,66,0.15); border: 1px solid #3a5a20; color: var(--accent);
      font-weight: 550; text-decoration: none; display: inline-flex; align-items: center;
      border-radius: 10px; padding: 9px 12px; font-size: 13px;
    }
    .btn:hover { background: rgba(200,245,66,0.22); }
    .btn.ghost { background: transparent; color: var(--muted); }
    .btn.danger { background: rgba(255,107,122,0.12); border-color: #5a2a32; color: var(--short); }
    .btn:disabled { opacity: 0.45; cursor: not-allowed; }
    .mode-toggle {
      display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 12px 0 14px;
    }
    .mode-btn {
      appearance: none; cursor: pointer; border-radius: 12px; padding: 14px 12px;
      border: 1px solid var(--line); background: #0e1c16; color: var(--muted);
      font: inherit; font-size: 15px; font-weight: 650; text-align: center;
    }
    .mode-btn small {
      display: block; margin-top: 4px; font-size: 11px; font-weight: 400;
      font-family: "IBM Plex Mono", monospace; color: var(--muted);
    }
    .mode-btn.active-demo {
      border-color: #3a5a20; background: rgba(200,245,66,0.12); color: var(--accent);
    }
    .mode-btn.active-live {
      border-color: #6a5a20; background: rgba(240,194,75,0.12); color: var(--warn);
    }
    .check-list {
      display: grid; gap: 8px; margin: 0 0 12px;
      font-family: "IBM Plex Mono", monospace; font-size: 12px;
    }
    .check-list .item {
      display: flex; justify-content: space-between; gap: 10px; align-items: baseline;
      padding: 8px 10px; border-radius: 10px; border: 1px solid var(--line); background: var(--chip);
    }
    .check-list .item .ok { color: var(--long); }
    .check-list .item .warnc { color: var(--warn); }
    .check-list .hint { color: var(--muted); font-size: 11px; margin-top: 2px; }
    .form-grid {
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px;
      max-width: 720px;
    }
    .form-grid .span2 { grid-column: 1 / -1; }
    .form-actions { display: flex; gap: 10px; margin-top: 18px; flex-wrap: wrap; }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
    .chip {
      display: inline-flex; align-items: center; gap: 8px;
      padding: 7px 10px; border-radius: 999px; background: var(--chip);
      border: 1px solid var(--line); font-family: "IBM Plex Mono", monospace; font-size: 12px;
    }
    .chip button {
      appearance: none; border: 0; background: transparent; color: var(--short);
      cursor: pointer; font-size: 14px; line-height: 1; padding: 0;
    }
    .kv { display: grid; gap: 8px; padding: 14px; font-family: "IBM Plex Mono", monospace; font-size: 12px; }
    .kv div { display: flex; justify-content: space-between; gap: 12px; border-bottom: 1px solid var(--line); padding-bottom: 8px; }
    .kv span:last-child { color: var(--text); }
    .kv span:first-child { color: var(--muted); }
    .modal-back {
      display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.55);
      align-items: center; justify-content: center; padding: 20px; z-index: 40;
    }
    .modal-back.show { display: flex; }
    .modal {
      width: min(480px, 100%); background: #0e1c16; border: 1px solid var(--line);
      border-radius: 16px; padding: 18px;
    }
    .modal h3 { margin: 0 0 8px; font-size: 18px; }
    .modal p { margin: 0 0 12px; color: var(--muted); font-size: 13px; line-height: 1.45; }
    .modal pre {
      background: #07110e; border: 1px solid var(--line); border-radius: 10px;
      padding: 10px; font-size: 11px; max-height: 160px; overflow: auto;
      font-family: "IBM Plex Mono", monospace; color: var(--muted);
    }
    .check { display: flex; gap: 8px; align-items: flex-start; font-size: 13px; color: var(--muted); margin: 10px 0; }
    .check input { margin-top: 3px; }
    .toast {
      position: fixed; right: 18px; bottom: 18px; padding: 10px 14px; border-radius: 10px;
      background: #143028; border: 1px solid var(--line); font-size: 13px; display: none; z-index: 50;
    }
    .toast.show { display: block; }
    @media (max-width: 980px) {
      .shell { grid-template-columns: 1fr; }
      .sidebar { position: relative; height: auto; }
      .metrics { grid-template-columns: repeat(2, 1fr); }
      .live-grid, .form-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="shell">
    <aside class="sidebar">
      <div>
        <h1 class="brand">SMC Desk</h1>
        <div class="side-meta">
          <div id="sidePulse">● —</div>
          <div class="pill-row">
            <span class="pill" id="sideMode">paper</span>
            <span class="pill" id="sideVenue">—</span>
            <span class="pill" id="sideExit">—</span>
          </div>
        </div>
        <div class="side-pnl" id="sidePnl">
          <div class="label">P&amp;L (exit %)</div>
          <div class="side-pnl-row"><span>Today</span><span id="pnlToday">—</span></div>
          <div class="side-pnl-row"><span>7d</span><span id="pnl7d">—</span></div>
          <div class="side-pnl-syms" id="pnlBySymbol"><div class="empty">No exits yet</div></div>
          <div class="side-verdict" id="pnlVerdict">Need more Demo trades</div>
        </div>
      </div>
      <nav id="nav">
        <button class="nav-btn active" data-view="overview">Overview</button>
        <button class="nav-btn" data-view="live">Live</button>
        <button class="nav-btn" data-view="journal">Journal</button>
        <button class="nav-btn" data-view="risk">Risk &amp; Mode</button>
        <button class="nav-btn" data-view="symbols">Symbols</button>
        <button class="nav-btn" data-view="omega">Omega</button>
        <button class="nav-btn" data-view="broker">Broker</button>
      </nav>
    </aside>
    <div class="main">
      <div class="banner" id="restartBanner">Strategy updated. Restarting runner… Live also needs <span class="mono">ALLOW_LIVE=1</span> in Railway env.</div>
      <div class="banner" id="trainBanner" style="display:none"></div>
      <div class="err" id="error"></div>

      <section class="view active" id="view-overview">
        <div class="view-head">
          <h1>Overview</h1>
          <p>What the agent is doing right now — equity, positions, and the latest fills.</p>
        </div>
        <div class="strip" id="overviewStrip"></div>
        <div class="metrics">
          <div class="card"><div class="label">Equity</div><div class="value" id="equity">—</div></div>
          <div class="card"><div class="label">Market</div><div class="value" id="market">—</div></div>
          <div class="card"><div class="label">Positions</div><div class="value accent" id="posCount">0</div></div>
          <div class="card"><div class="label">Orders / Exits</div><div class="value" id="ordersExits">0 / 0</div></div>
        </div>
        <section class="panel">
          <h2>Last trades</h2>
          <div id="recentTrades" class="scroll sm"><div class="empty">No orders yet</div></div>
        </section>
      </section>

      <section class="view" id="view-live">
        <div class="view-head">
          <h1>Live</h1>
          <p>Setups, open positions, and the activity stream.</p>
        </div>
        <div class="live-grid">
          <section class="panel">
            <h2>Setups</h2>
            <div class="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Time</th><th>Symbol</th><th>Side</th><th>Score</th>
                    <th>Entry</th><th>Status</th><th>Reasons</th>
                  </tr>
                </thead>
                <tbody id="rows"><tr><td colspan="7" class="empty">No journal yet</td></tr></tbody>
              </table>
            </div>
          </section>
          <div class="stack">
            <section class="panel">
              <h2>Open positions</h2>
              <div id="platformHint" class="empty" style="padding:8px 12px 0; font-size:12px;">—</div>
              <div id="positions" class="scroll sm"><div class="empty">Flat</div></div>
            </section>
            <section class="panel">
              <h2>Activity</h2>
              <div id="activity" class="scroll sm"><div class="empty">Waiting…</div></div>
            </section>
            <section class="panel">
              <h2>Reject reasons</h2>
              <div id="reasons" class="scroll sm"><div class="empty">—</div></div>
            </section>
          </div>
        </div>
      </section>

      <section class="view" id="view-journal">
        <div class="view-head">
          <h1>Journal</h1>
          <p>Filter the event log by symbol, type, or free text.</p>
        </div>
        <div class="filters">
          <div class="field"><label>Symbol</label><input id="jSymbol" placeholder="US500" /></div>
          <div class="field">
            <label>Event</label>
            <select id="jEvent">
              <option value="">all</option>
              <option value="order">order</option>
              <option value="exit">exit</option>
              <option value="setup">setup</option>
              <option value="info">info</option>
            </select>
          </div>
          <div class="field"><label>Search</label><input id="jQuery" placeholder="distal_break…" /></div>
          <button class="btn" id="jSearch" type="button">Filter</button>
        </div>
        <section class="panel">
          <h2>Events <span class="mono" id="jCount"></span></h2>
          <div id="journalFeed" class="scroll"><div class="empty">Load filters to browse</div></div>
        </section>
      </section>

      <section class="view" id="view-risk">
        <div class="view-head">
          <h1>Risk &amp; Mode</h1>
          <p>Demo is where Omega learns knobs (threshold, notional, TP). Switch to Live keeps those knobs — only the account changes. Omega will not patch while Live. Live needs typing LIVE; runner restarts after save.</p>
        </div>
        <section class="panel" style="margin-bottom:14px; padding:14px 16px;">
          <h2>Account</h2>
          <div class="mode-toggle">
            <button class="mode-btn" type="button" id="btnModeDemo">Demo<small id="demoLoginHint">login —</small></button>
            <button class="mode-btn" type="button" id="btnModeLive">Live<small id="liveLoginHint">login —</small></button>
          </div>
          <div class="pill-row" style="gap:8px; margin:0 0 12px;">
            <span class="pill" id="allowLivePill">ALLOW_LIVE —</span>
            <span class="pill" id="activeCtidPill">ctid —</span>
          </div>
          <div class="label" style="margin-bottom:8px;">Live readiness</div>
          <div class="check-list" id="liveChecklist"></div>
          <div class="form-actions" style="margin:0;">
            <button class="btn ghost" type="button" id="btnRestartRunner">Restart runner</button>
          </div>
        </section>
        <form id="riskForm" class="panel" style="padding:16px;" onsubmit="return false;">
          <div class="form-grid">
            <div class="field">
              <label>Mode</label>
              <select id="fMode">
                <option value="paper">Demo (paper)</option>
                <option value="live">Live</option>
              </select>
            </div>
            <div class="field">
              <label>Exit mode</label>
              <select id="fExitMode">
                <option value="scalp">scalp</option>
                <option value="bracket">bracket</option>
              </select>
            </div>
            <div class="field">
              <label>Take profit %</label>
              <input id="fTp" type="number" step="0.0001" />
            </div>
            <div class="field">
              <label>Score threshold</label>
              <input id="fThr" type="number" step="1" />
            </div>
            <div class="field">
              <label>Per-trade risk %</label>
              <input id="fPerTrade" type="number" step="0.0001" />
            </div>
            <div class="field">
              <label>Daily halt %</label>
              <input id="fDailyHalt" type="number" step="0.0001" />
            </div>
            <div class="field">
              <label>Max trades / day (0 = unlimited)</label>
              <input id="fMaxTrades" type="number" step="1" min="0" />
            </div>
            <div class="field">
              <label>Max open positions</label>
              <input id="fMaxOpen" type="number" step="1" />
            </div>
            <div class="field">
              <label>Notional %</label>
              <input id="fNotional" type="number" step="0.001" />
            </div>
            <div class="field">
              <label>Allow short</label>
              <select id="fAllowShort">
                <option value="true">true</option>
                <option value="false">false</option>
              </select>
            </div>
          </div>
          <div class="form-actions">
            <button class="btn" type="button" id="btnSaveRisk">Apply</button>
            <button class="btn ghost" type="button" id="btnResetRisk">Reset form</button>
          </div>
        </form>
      </section>

      <section class="view" id="view-symbols">
        <div class="view-head">
          <h1>Symbols</h1>
          <p>Pepperstone CFD only — symbols must exist in <span class="mono">config/assets.pepperstone.yaml</span> (FX, metal, index, energy).</p>
        </div>
        <div class="panel" style="padding:16px;">
          <div class="label">AssetFlow</div>
          <div class="mono" id="assetsPath" style="margin:8px 0 14px; color:var(--muted);">—</div>
          <div class="chips" id="symbolChips"></div>
          <div class="filters" style="margin:0;">
            <div class="field"><label>Add symbol</label><input id="symAdd" placeholder="EURUSD" /></div>
            <button class="btn" type="button" id="btnAddSym">Add</button>
            <button class="btn" type="button" id="btnSaveSym">Save symbols</button>
          </div>
        </div>
      </section>

      <section class="view" id="view-omega">
        <div class="view-head">
          <h1>Omega</h1>
          <p>On Demo, Omega learns from the journal by itself — auto-learn, coach, then restart. Live keeps the Demo knobs; Omega will not patch while Live.</p>
        </div>
        <section class="panel" style="margin-bottom:14px; padding:14px 16px;">
          <h2>Autopilot</h2>
          <div id="autopilotStatus" class="empty">—</div>
        </section>
        <section class="panel" style="margin-bottom:14px; padding:14px 16px;">
          <h2>Strategy knobs</h2>
          <div class="kv" id="strategyKnobs"></div>
        </section>
        <section class="panel" style="margin-bottom:14px;">
          <h2>Jobs</h2>
          <div class="form-actions" style="padding:12px 14px 0;">
            <button class="btn" type="button" id="btnRunLearn">Run Auto-learn</button>
            <button class="btn ghost" type="button" id="btnRunLearnDry">Dry-run</button>
            <button class="btn" type="button" id="btnRunOmega">Run Omega coach</button>
          </div>
          <div id="jobStatus" class="empty" style="padding:10px 14px;">No job running</div>
          <pre id="jobLog" style="max-height:140px; overflow:auto; margin:0; padding:0 14px 14px; font-size:11px; color:var(--muted);"></pre>
        </section>
        <section class="panel" style="margin-bottom:14px;">
          <h2>Auto-learn</h2>
          <div id="learnCooldown" class="empty">—</div>
          <div id="learnLog" class="scroll sm"><div class="empty">No learning events yet</div></div>
        </section>
        <section class="panel">
          <h2>Proposals</h2>
          <div id="omega" class="scroll"><div class="empty">No proposals yet</div></div>
        </section>
      </section>

      <section class="view" id="view-broker">
        <div class="view-head">
          <h1>Broker</h1>
          <p>Connection status and where to see the same positions in the trader platform.</p>
        </div>
        <section class="panel" style="margin-bottom:14px; padding:14px 16px;">
          <h2>Platform</h2>
          <p id="brokerPlatformHint" class="empty" style="margin:8px 0 12px;">—</p>
          <div class="form-actions" style="margin:0;">
            <a class="btn" id="brokerPlatformLink" href="https://app.ctrader.com" target="_blank" rel="noopener">Open cTrader</a>
          </div>
        </section>
        <section class="panel">
          <h2>Status</h2>
          <div class="kv" id="brokerKv"></div>
        </section>
      </section>
    </div>
  </div>

  <div class="modal-back" id="modal">
    <div class="modal">
      <h3 id="modalTitle">Confirm</h3>
      <p id="modalText"></p>
      <pre id="modalDiff"></pre>
      <div id="modalLiveExtra" style="display:none;">
        <div class="check">
          <input type="checkbox" id="liveCheck" />
          <label for="liveCheck">I understand the runner must restart, and live needs ALLOW_LIVE=1.</label>
        </div>
        <div class="field">
          <label>Type LIVE to confirm</label>
          <input id="liveType" autocomplete="off" placeholder="LIVE" />
        </div>
      </div>
      <div class="form-actions">
        <button class="btn danger" type="button" id="modalOk">Confirm</button>
        <button class="btn ghost" type="button" id="modalCancel">Cancel</button>
      </div>
    </div>
  </div>
  <div class="toast" id="toast"></div>

  <script>
    const $ = (id) => document.getElementById(id);
    let state = null;
    let draftSymbols = [];
    let currentView = "overview";
    let pollTimer = null;
    let pendingPatch = null;
    let confirmStep = 0;

    function money(n) {
      try {
        return Number(n).toLocaleString("en-US", {style:"currency", currency:"USD", maximumFractionDigits:0});
      } catch { return String(n); }
    }
    function esc(s) {
      return String(s ?? "").replace(/[<>&]/g, ch => ({'<':'&lt;','>':'&gt;','&':'&amp;'}[ch]));
    }
    function toast(msg) {
      const t = $("toast");
      t.textContent = msg;
      t.classList.add("show");
      setTimeout(() => t.classList.remove("show"), 3200);
    }
    function setView(name) {
      currentView = name;
      document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === "view-" + name));
      document.querySelectorAll(".nav-btn").forEach(b => b.classList.toggle("active", b.dataset.view === name));
      location.hash = name;
      if (name === "journal") loadJournal();
      schedulePoll();
    }
    function schedulePoll() {
      if (pollTimer) clearInterval(pollTimer);
      const liveish = ["overview", "live", "broker", "omega"].includes(currentView);
      pollTimer = setInterval(loadState, liveish ? 5000 : 20000);
    }

    function fillRiskForm(ed) {
      if (!ed) return;
      $("fMode").value = ed.mode || "paper";
      $("fExitMode").value = (ed.exits && ed.exits.mode) || "scalp";
      $("fTp").value = ed.exits ? ed.exits.take_profit_pct : "";
      $("fThr").value = ed.scoring ? ed.scoring.threshold : "";
      $("fPerTrade").value = ed.risk ? ed.risk.per_trade_pct : "";
      $("fDailyHalt").value = ed.risk ? ed.risk.daily_halt_pct : "";
      $("fMaxTrades").value = ed.risk ? ed.risk.max_trades_per_day : "";
      $("fMaxOpen").value = ed.risk ? ed.risk.max_open_positions : "";
      $("fNotional").value = ed.risk ? ed.risk.notional_pct : "";
      $("fAllowShort").value = String(!!ed.allow_short);
    }

    function renderSymbols() {
      $("symbolChips").innerHTML = draftSymbols.length
        ? draftSymbols.map((s, i) =>
            `<span class="chip">${esc(s)} <button type="button" data-i="${i}" aria-label="remove">×</button></span>`
          ).join("")
        : `<div class="empty">No symbols</div>`;
      $("symbolChips").querySelectorAll("button").forEach(btn => {
        btn.onclick = () => {
          draftSymbols.splice(Number(btn.dataset.i), 1);
          renderSymbols();
        };
      });
    }

    function collectRiskPatch() {
      return {
        mode: $("fMode").value,
        allow_short: $("fAllowShort").value === "true",
        exits: {
          mode: $("fExitMode").value,
          take_profit_pct: Number($("fTp").value),
        },
        scoring: { threshold: Number($("fThr").value) },
        risk: {
          per_trade_pct: Number($("fPerTrade").value),
          daily_halt_pct: Number($("fDailyHalt").value),
          max_trades_per_day: Number($("fMaxTrades").value),
          max_open_positions: Number($("fMaxOpen").value),
          notional_pct: Number($("fNotional").value),
        },
      };
    }

    function needsLiveConfirm(patch) {
      const cur = (state && state.config && state.config.mode) || "paper";
      return cur === "live" || patch.mode === "live";
    }

    function fmtPct(v) {
      if (v == null || Number.isNaN(Number(v))) return "—";
      const n = Number(v) * 100;
      const sign = n > 0 ? "+" : "";
      return sign + n.toFixed(2) + "%";
    }

    function fmtWindow(w) {
      if (!w || !w.exits) return "0 exits";
      const wr = w.winrate == null ? "—" : Math.round(Number(w.winrate) * 100) + "%";
      return `${w.wins || 0}W/${w.losses || 0}L · ${wr} · ${fmtPct(w.avg_pnl_pct)}`;
    }

    function renderLiveReadiness(d) {
      const isLive = d.config.mode === "live";
      const allow = !!d.allow_live;
      const tokenOk = !!(d.ctrader && d.ctrader.access_token_set);
      const liveLogin = (d.ctrader && d.ctrader.live_platform_login) || (d.broker && d.broker.live_platform_login);
      const demoLogin = (d.ctrader && d.ctrader.demo_platform_login) || (d.broker && d.broker.demo_platform_login);
      const liveCtid = (d.ctrader && d.ctrader.live_ctid) || "";
      const verdict = (d.pnl && d.pnl.verdict) || {};
      if ($("demoLoginHint")) $("demoLoginHint").textContent = "login " + (demoLogin || "—");
      if ($("liveLoginHint")) $("liveLoginHint").textContent = "login " + (liveLogin || "—");
      if ($("btnModeDemo")) {
        $("btnModeDemo").classList.toggle("active-demo", !isLive);
        $("btnModeDemo").disabled = !isLive;
      }
      if ($("btnModeLive")) {
        $("btnModeLive").classList.toggle("active-live", isLive);
        $("btnModeLive").disabled = isLive;
      }
      if (!$("liveChecklist")) return;
      const rows = [
        {
          label: "ALLOW_LIVE=1",
          ok: allow,
          detail: allow ? "ok" : "set in Railway env",
        },
        {
          label: "cTrader access token",
          ok: tokenOk,
          detail: tokenOk ? "set" : "missing",
        },
        {
          label: "Live account",
          ok: !!(liveLogin && liveCtid),
          detail: liveLogin ? ("login " + liveLogin + " · ctid " + liveCtid) : "missing",
        },
        {
          label: "Demo sample (info)",
          ok: verdict.code === "ok_demo" || verdict.code === "already_live",
          detail: verdict.label || "—",
          info: true,
        },
      ];
      $("liveChecklist").innerHTML = rows.map(r => {
        const cls = r.ok ? "ok" : "warnc";
        const mark = r.ok ? "ready" : (r.info ? "info" : "needed");
        return `<div class="item"><span>${esc(r.label)}</span><span class="${cls}">${esc(mark)} · ${esc(r.detail)}</span></div>`;
      }).join("");
    }

    function requestModeSwitch(targetMode) {
      if (!state) return;
      const cur = state.config.mode || "paper";
      if (cur === targetMode) {
        toast(targetMode === "live" ? "Already Live" : "Already Demo");
        return;
      }
      if ($("fMode")) $("fMode").value = targetMode;
      const patch = { mode: targetMode };
      if (targetMode === "live") {
        openConfirm(
          patch,
          "Go Live — step 1",
          "Keeps Demo knobs. Switches Pepperstone to Live account. Review, then type LIVE. Needs ALLOW_LIVE=1."
        );
      } else {
        openConfirm(
          patch,
          "Back to Demo?",
          "Switch mode to Demo (paper). Omega can learn again. Runner will restart."
        );
      }
    }

    function renderPnl(pnl) {
      if (!$("pnlToday") || !pnl) return;
      $("pnlToday").textContent = fmtWindow(pnl.today);
      $("pnlToday").className = (pnl.today && pnl.today.avg_pnl_pct > 0) ? "ok" : ((pnl.today && pnl.today.avg_pnl_pct < 0) ? "bad" : "");
      $("pnl7d").textContent = fmtWindow(pnl.d7);
      $("pnl7d").className = (pnl.d7 && pnl.d7.avg_pnl_pct > 0) ? "ok" : ((pnl.d7 && pnl.d7.avg_pnl_pct < 0) ? "bad" : "");
      const syms = pnl.by_symbol || [];
      $("pnlBySymbol").innerHTML = syms.length
        ? syms.slice(0, 8).map(s => {
            const wr = s.winrate == null ? "—" : Math.round(Number(s.winrate) * 100) + "%";
            const cls = s.sum_pnl_pct > 0 ? "ok" : (s.sum_pnl_pct < 0 ? "bad" : "");
            return `<div><span>${esc(s.symbol)} ${s.wins || 0}W/${s.losses || 0}L</span><span class="${cls}">${fmtPct(s.sum_pnl_pct)} · ${wr}</span></div>`;
          }).join("")
        : `<div class="empty">No exits yet</div>`;
      const v = pnl.verdict || {};
      const el = $("pnlVerdict");
      el.textContent = v.label || "—";
      el.title = (v.reasons || []).join(" · ");
      el.className = "side-verdict";
      if (v.code === "ok_demo") el.classList.add("ok");
      else if (v.code === "already_live") el.classList.add("live");
      else el.classList.add("weak");
      const src = state || {};
      const tr = (src.autopilot && src.autopilot.training) || src.training || {};
      const tb = $("trainBanner");
      if (tb) {
        if (tr.announcement) {
          tb.style.display = "block";
          tb.textContent = tr.announcement;
        } else if (tr.phase === "explore") {
          tb.style.display = "block";
          tb.textContent = "Training: scanning full CFD universe. Will announce when Demo is ok_demo, then drop unprofitable symbols.";
        } else if (tr.phase === "prune") {
          tb.style.display = "block";
          tb.textContent = "Prune phase: dropping weak CFDs from the universe.";
        } else {
          tb.style.display = "none";
          tb.textContent = "";
        }
      }
    }

    function openConfirm(patch, title, text) {
      pendingPatch = patch;
      confirmStep = 1;
      $("modalTitle").textContent = title;
      $("modalText").textContent = text;
      $("modalDiff").textContent = JSON.stringify(patch, null, 2);
      const live = needsLiveConfirm(patch);
      $("modalLiveExtra").style.display = live ? "block" : "none";
      $("liveCheck").checked = false;
      $("liveType").value = "";
      $("modalOk").textContent = live ? "Continue" : "Confirm save";
      $("modal").classList.add("show");
    }

    function closeModal() {
      $("modal").classList.remove("show");
      pendingPatch = null;
      confirmStep = 0;
    }

    async function postConfig(patch) {
      const res = await fetch("/api/config", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(patch),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || res.statusText);
      return data;
    }

    async function postJob(path, body) {
      const res = await fetch(path, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(body || {}),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok && data.error) throw new Error(data.error);
      if (data.ok === false && data.error) throw new Error(data.error);
      return data;
    }

    async function commitPatch(extra) {
      const body = Object.assign({ restart_runner: true }, pendingPatch, extra || {});
      try {
        const data = await postConfig(body);
        closeModal();
        toast(data.runner_restart ? "Saved — restarting runner" : "Config saved");
        if (data.restart_required) $("restartBanner").classList.add("show");
        if (data.editable) {
          fillRiskForm(data.editable);
          draftSymbols = (data.editable.symbols || []).slice();
          renderSymbols();
        }
        await loadState();
      } catch (e) {
        toast(String(e.message || e));
      }
    }

    function renderState(d) {
      state = d;
      if (d.restart_required) $("restartBanner").classList.add("show");
      $("sidePulse").textContent = "● " + new Date(d.generated_at).toLocaleTimeString();
      const isLive = d.config.mode === "live";
      $("sideMode").textContent = isLive ? "Live" : "Demo";
      $("sideMode").classList.toggle("warn", isLive);
      $("sideMode").classList.toggle("live", !isLive);
      $("sideVenue").textContent = d.config.venue || "—";
      $("sideExit").textContent = d.config.exit_mode || "—";
      renderPnl(d.pnl);
      renderLiveReadiness(d);
      if ($("allowLivePill")) {
        const al = !!(d.allow_live);
        $("allowLivePill").textContent = al ? "ALLOW_LIVE ok" : "ALLOW_LIVE off";
        $("allowLivePill").classList.toggle("warn", isLive && !al);
        $("allowLivePill").classList.toggle("live", al);
      }
      if ($("activeCtidPill")) {
        const kn = d.strategy_knobs || {};
        $("activeCtidPill").textContent = "ctid " + (kn.active_ctid || d.ctrader.account_id || "—");
      }

      const platLogin = (d.broker && d.broker.platform_login) || (d.ctrader && d.ctrader.platform_login);
      $("overviewStrip").innerHTML = [
        `<span class="pill">${esc(d.config.path)}</span>`,
        `<span class="pill">${esc(d.session.now)} ${esc(d.session.timezone)}</span>`,
        `<span class="pill">thr ${esc(d.config.threshold)}</span>`,
        platLogin ? `<span class="pill">${isLive ? "Live" : "Demo"} login ${esc(platLogin)}</span>` : "",
        d.session.killzone ? `<span class="pill live">killzone</span>` : "",
        d.session.entry_window ? `<span class="pill live">entries on</span>` : `<span class="pill">entries off</span>`,
      ].join("");

      const acct = d.broker.account;
      $("equity").textContent = acct ? money(acct.equity) : "offline";
      const open = d.broker.clock && d.broker.clock.is_open;
      const m = $("market");
      if (!d.broker.connected) { m.textContent = "No broker"; m.className = "value warnc"; }
      else if (open) { m.textContent = "Open"; m.className = "value ok"; }
      else { m.textContent = "Closed"; m.className = "value"; }
      $("posCount").textContent = (d.broker.positions || []).length;
      $("ordersExits").textContent = (d.summary.orders || 0) + " / " + (d.summary.exits || 0);

      let err = "";
      if (d.broker.error && !d.broker.connected) err = "Broker: " + d.broker.error;
      else if (d.broker.stale && d.broker.error) err = "Broker stale: " + d.broker.error;
      if ((d.config.venue || "").toLowerCase() === "pepperstone" && !d.ctrader.access_token_set) {
        err = (err ? err + " · " : "") + "Pepperstone: Open API Active + OAuth tokens required";
      }
      $("error").textContent = err;

      const trades = d.recent_trades || [];
      $("recentTrades").innerHTML = trades.length
        ? trades.map(t => {
            const tag = t.kind === "order" ? "order" : "info";
            const line = t.kind === "order"
              ? `${esc(t.side)} ${esc(t.symbol)} qty=${esc(t.qty)} @ ${esc(t.entry)}`
              : `EXIT ${esc(t.symbol)} ${esc(t.reason)} pnl=${esc(t.pnl_pct)}`;
            return `<div class="feed-item"><div class="feed-meta"><span class="tag ${tag}">${esc(t.kind)}</span> ${esc(t.when)}</div>${line}</div>`;
          }).join("")
        : `<div class="empty">No orders / exits yet</div>`;

      const body = $("rows");
      if (!(d.setups || []).length) {
        body.innerHTML = `<tr><td colspan="7" class="empty">No setups yet. Use Restart runner on Risk if the agent is idle.</td></tr>`;
      } else {
        body.innerHTML = d.setups.map(r => {
          const sideClass = r.side === "long" ? "side-long" : "side-short";
          const st = r.rejected
            ? `<span class="tag reject">${esc((r.reject_reason || "rejected").toString().slice(0,48))}</span>`
            : `<span class="tag accept">accepted</span>`;
          return `<tr>
            <td>${esc(r.timestamp_et)}</td>
            <td>${esc(r.symbol)}</td>
            <td class="${sideClass}">${esc((r.side || "").toUpperCase())}</td>
            <td>${esc(r.score)}</td>
            <td>${esc(r.entry)}</td>
            <td>${st}</td>
            <td class="reasons" title="${esc(r.reasons)}">${esc(r.reasons)}</td>
          </tr>`;
        }).join("");
      }

      const b0 = d.broker || {};
      const hint = b0.platform_hint || "";
      if ($("platformHint")) {
        $("platformHint").textContent = hint || "—";
        $("platformHint").className = hint ? "" : "empty";
        $("platformHint").style.cssText = "padding:8px 12px 0; font-size:12px; color:var(--muted);";
      }
      const pos = b0.positions || [];
      const recentOrders = (d.recent_trades || []).filter(t => t.kind === "order");
      if (pos.length) {
        $("positions").innerHTML = pos.map(p => {
          const pid = p.position_id != null ? `id ${esc(p.position_id)}` : "";
          return `<div class="pos"><span>${esc(p.symbol)} · ${esc(p.side)}</span><span>lots ${esc(p.qty)}</span><span>@ ${esc(p.avg_entry_price)}</span><span class="mono">${pid}</span></div>`;
        }).join("");
      } else if (recentOrders.length) {
        $("positions").innerHTML = `<div class="empty">Flat now — last ORDER may already be closed (scalp). Check History in the broker app on the same login.</div>`;
      } else {
        $("positions").innerHTML = `<div class="empty">Flat</div>`;
      }

      const act = d.activity || [];
      $("activity").innerHTML = act.length
        ? act.map(r => {
            const ev = r.event || "info";
            const tag = ev === "order" ? "order" : ev === "setup" ? (r.rejected ? "reject" : "accept") : "info";
            const line = ev === "setup"
              ? `${esc(r.symbol)} ${esc(r.side)} score=${esc(r.score)} ${r.rejected ? esc(r.reject_reason || "reject") : "ok"}`
              : ev === "order"
                ? `${esc(r.side)} ${esc(r.symbol)} qty=${esc(r.qty)}`
                : `${esc(r.message || JSON.stringify(r).slice(0,120))}`;
            return `<div class="feed-item"><div class="feed-meta"><span class="tag ${tag}">${esc(ev)}</span> ${esc(r.when)}</div>${line}</div>`;
          }).join("")
        : `<div class="empty">No activity</div>`;

      const rr = d.summary.reject_reasons || {};
      const keys = Object.keys(rr);
      $("reasons").innerHTML = keys.length
        ? keys.map(k => `<div class="pos"><span class="reasons" title="${esc(k)}">${esc(k)}</span><span>${rr[k]}</span></div>`).join("")
        : `<div class="empty">No rejects</div>`;

      const kn = d.strategy_knobs || {};
      if ($("strategyKnobs")) {
        $("strategyKnobs").innerHTML = [
          ["Mode", kn.display_mode || (d.config.mode === "live" ? "live" : "demo")],
          ["Threshold", kn.threshold],
          ["Notional %", kn.notional_pct],
          ["Take profit %", kn.take_profit_pct],
          ["Per-trade %", kn.per_trade_pct],
          ["Max trades/day", (kn.max_trades_per_day === 0 || kn.max_trades_per_day === "0") ? "unlimited" : kn.max_trades_per_day],
          ["Active ctid", kn.active_ctid],
        ].map(([k,v]) => `<div><span>${esc(k)}</span><span class="mono">${esc(v)}</span></div>`).join("");
      }

      const jobs = d.jobs || {};
      const jobBusy = jobs.state === "running";
      const ap = d.autopilot || {};
      if ($("autopilotStatus")) {
        if (!ap.enabled) {
          $("autopilotStatus").textContent = "Off (AUTO_LEARN=0). Manual buttons still work on Demo.";
        } else if (d.config.mode === "live") {
          $("autopilotStatus").textContent = "Paused on Live — Demo knobs kept, Omega will not patch. Switch to Demo to keep learning.";
        } else {
          const next = ap.next_at ? new Date(ap.next_at).toLocaleString() : "soon";
          const last = ap.last_cycle && ap.last_cycle.decision
            ? (ap.last_cycle.learn && ap.last_cycle.learn.applied
              ? "last: applied + restarted runner"
              : (ap.last_cycle.omega && ap.last_cycle.omega.applied
                ? "last: Omega applied + restarted"
                : "last: " + (ap.last_cycle.decision.reason || ap.reason || "idle")))
            : (ap.reason || "waiting for first cycle");
          const hold = ap.holdout_remaining ? ` · holdout ${ap.holdout_remaining}` : "";
          const tr = ap.training || {};
          const phase = tr.phase ? ` · phase ${tr.phase}` : "";
          const drop = tr.drop_weak_symbols ? " · drop weak ON" : " · drop weak OFF";
          $("autopilotStatus").textContent = `On · next ${next} · learn every ${ap.learn_every_min || 360}m · Omega every ${ap.omega_every_min || 360}m · ${last}${hold}${phase}${drop}`;
        }
      }
      if ($("jobStatus")) {
        $("jobStatus").textContent = jobBusy
          ? `Running: ${jobs.job || "…"}`
          : jobs.job
            ? `Last: ${jobs.job} · ${jobs.state}${jobs.error ? " · " + jobs.error : ""}`
            : "No job running";
      }
      if ($("jobLog")) $("jobLog").textContent = jobs.log_tail || "";
      const paper = d.config.mode !== "live";
      const remLearn = ((d.omega && d.omega.learning) || {}).cooldown_remaining_sec || 0;
      if ($("btnRunLearn")) $("btnRunLearn").disabled = jobBusy || !paper || remLearn > 0;
      if ($("btnRunLearnDry")) $("btnRunLearnDry").disabled = jobBusy;
      if ($("btnRunOmega")) {
        $("btnRunOmega").disabled = jobBusy || !d.openai_key_set;
        $("btnRunOmega").title = d.openai_key_set ? "" : "Set OPENAI_API_KEY in Railway";
      }

      const learn = (d.omega && d.omega.learning) || {};
      const rem = learn.cooldown_remaining_sec || 0;
      $("learnCooldown").textContent = rem > 0
        ? `Learn cooldown: ${Math.ceil(rem/60)} min remaining`
        : paper
          ? "Auto-learn ready (Demo / paper only)."
          : "Live keeps Demo knobs — Omega will not patch. Proposals stay view-only.";
      const lev = learn.events || [];
      $("learnLog").innerHTML = lev.length
        ? lev.map(e => {
            const applied = e.applied ? "applied" : "dry/blocked";
            let diff = "";
            if (e.before || e.after) {
              diff = `before ${esc(JSON.stringify(e.before||{}))} → after ${esc(JSON.stringify(e.after||{}))}`;
            } else if (e.patch) {
              diff = esc(JSON.stringify(e.patch)).slice(0, 220);
            }
            return `<div class="feed-item"><div class="feed-meta"><span class="tag info">${esc(e.source||"learn")}</span> ${esc(e.ts||"")} · ${applied}</div><span class="mono">${diff}</span></div>`;
          }).join("")
        : `<div class="empty">No learning events yet</div>`;

      const props = (d.omega && d.omega.proposals) || [];
      $("omega").innerHTML = props.length
        ? props.map(p => {
            const applyBtn = (p.has_yaml && paper)
              ? `<button class="btn" type="button" data-yaml="${esc(p.yaml_name)}" style="margin-top:8px;">Apply</button>`
              : (p.has_yaml ? `<span class="pill warn">view only (live)</span>` : "");
            return `<div class="proposal"><div class="feed-meta">${esc(p.name)}${p.has_yaml ? " · yaml ready" : ""}</div><pre>${esc(p.preview)}</pre>${applyBtn}</div>`;
          }).join("")
        : `<div class="empty">No Omega proposals yet. Use Run Omega coach above.</div>`;
      $("omega").querySelectorAll("button[data-yaml]").forEach(btn => {
        btn.onclick = async () => {
          try {
            await postJob("/api/jobs/apply-proposal", { yaml_name: btn.dataset.yaml });
            toast("Applying proposal…");
            $("restartBanner").classList.add("show");
            await loadState();
          } catch (e) { toast(String(e.message || e)); }
        };
      });

      $("assetsPath").textContent = d.config.assets_path || "—";
      if (!document.activeElement || !["INPUT","SELECT","TEXTAREA"].includes(document.activeElement.tagName)) {
        fillRiskForm(d.editable);
      }
      if (!draftSymbols.length && d.editable && d.editable.symbols) {
        draftSymbols = d.editable.symbols.slice();
        renderSymbols();
      }

      const b = d.broker || {};
      const ct = d.ctrader || {};
      const venue = (b.venue || d.config.venue || "").toLowerCase();
      if ($("brokerPlatformHint")) {
        $("brokerPlatformHint").textContent = b.platform_hint || ct.platform_hint || "—";
        $("brokerPlatformHint").className = (b.platform_hint || ct.platform_hint) ? "" : "empty";
      }
      if ($("brokerPlatformLink")) {
        const link = $("brokerPlatformLink");
        link.href = b.platform_url || ct.platform_url || "https://app.ctrader.com";
        link.textContent = "Open cTrader";
      }
      $("brokerKv").innerHTML = [
        ["Connected", b.connected ? "yes" : "no"],
        ["Mode", (b.display_mode || (d.config.mode === "live" ? "live" : "demo"))],
        ["Venue", b.venue || d.config.venue],
        ["Platform login", b.platform_login || ct.platform_login || "—"],
        ["Demo login", ct.demo_platform_login || b.demo_platform_login || "—"],
        ["Live login", ct.live_platform_login || b.live_platform_login || "—"],
        ["Active ctid", b.ctid || ct.account_id || "—"],
        ["Demo ctid", ct.demo_ctid || "—"],
        ["Live ctid", ct.live_ctid || "—"],
        ["Equity", b.account ? money(b.account.equity) : "—"],
        ["Cash", b.account ? money(b.account.cash) : "—"],
        ["Positions", (b.positions || []).length],
        ["Market open", b.clock ? String(!!b.clock.is_open) : "—"],
        ["cTrader client id", ct.client_id_set ? "set" : "missing"],
        ["cTrader access token", ct.access_token_set ? "set" : "missing"],
        ["ALLOW_LIVE", d.allow_live ? "1" : "off"],
        ["OPENAI_API_KEY", d.openai_key_set ? "set" : "missing"],
        ["Runner alive", (d.jobs && d.jobs.runner_alive) ? "yes" : "no"],
        ["Journal", d.config.journal || "—"],
        ["Error", b.error || "—"],
      ].map(([k,v]) => `<div><span>${esc(k)}</span><span>${esc(v)}</span></div>`).join("");
    }

    async function loadState() {
      try {
        const res = await fetch("/api/state");
        const d = await res.json();
        renderState(d);
      } catch (e) {
        $("error").textContent = String(e);
      }
    }

    async function loadJournal() {
      const qs = new URLSearchParams();
      const sym = $("jSymbol").value.trim();
      const ev = $("jEvent").value;
      const q = $("jQuery").value.trim();
      if (sym) qs.set("symbol", sym);
      if (ev) qs.set("event", ev);
      if (q) qs.set("q", q);
      qs.set("limit", "150");
      try {
        const res = await fetch("/api/journal?" + qs.toString());
        const d = await res.json();
        $("jCount").textContent = "(" + d.count + ")";
        const rows = d.rows || [];
        $("journalFeed").innerHTML = rows.length
          ? rows.map(r => {
              const evn = r.event || "info";
              const tag = evn === "order" ? "order" : evn === "setup" ? (r.rejected ? "reject" : "accept") : "info";
              let line = "";
              if (evn === "setup") line = `${esc(r.symbol)} ${esc(r.side)} score=${esc(r.score)} ${r.rejected ? esc(r.reject_reason) : "ok"}`;
              else if (evn === "order") line = `${esc(r.side)} ${esc(r.symbol)} qty=${esc(r.qty)} entry=${esc(r.entry)}`;
              else line = `${esc(r.message || "")} ${r.reason ? esc(r.reason) : ""} ${r.pnl_pct != null ? "pnl="+esc(r.pnl_pct) : ""}`.trim();
              return `<div class="feed-item"><div class="feed-meta"><span class="tag ${tag}">${esc(evn)}</span> ${esc(r.when)} ${esc(r.symbol||"")}</div>${line}</div>`;
            }).join("")
          : `<div class="empty">No matching events</div>`;
      } catch (e) {
        $("journalFeed").innerHTML = `<div class="empty">${esc(e)}</div>`;
      }
    }

    document.getElementById("nav").addEventListener("click", (e) => {
      const btn = e.target.closest(".nav-btn");
      if (btn) setView(btn.dataset.view);
    });
    $("jSearch").onclick = loadJournal;
    $("btnResetRisk").onclick = () => state && fillRiskForm(state.editable);
    if ($("btnModeDemo")) $("btnModeDemo").onclick = () => requestModeSwitch("paper");
    if ($("btnModeLive")) $("btnModeLive").onclick = () => requestModeSwitch("live");
    $("btnSaveRisk").onclick = () => {
      const patch = collectRiskPatch();
      const live = needsLiveConfirm(patch);
      openConfirm(
        patch,
        live ? "Live change — step 1" : "Save config?",
        live
          ? "You are saving settings that affect live trading. Review the diff, then continue to type LIVE."
          : `Write these settings to ${state.config.path}? Runner must restart to pick them up.`
      );
    };
    $("btnAddSym").onclick = () => {
      const v = $("symAdd").value.trim().toUpperCase();
      if (!v) return;
      if (!draftSymbols.includes(v)) draftSymbols.push(v);
      $("symAdd").value = "";
      renderSymbols();
    };
    $("btnSaveSym").onclick = () => {
      if (!draftSymbols.length) { toast("Need at least one symbol"); return; }
      const patch = { symbols: draftSymbols.slice() };
      const live = needsLiveConfirm(patch);
      openConfirm(
        patch,
        live ? "Live symbols — step 1" : "Save symbols?",
        live
          ? "Saving symbols while mode is live. Continue to type LIVE."
          : `Update symbols in ${state.config.path}?`
      );
    };
    $("modalCancel").onclick = closeModal;
    $("modalOk").onclick = async () => {
      if (!pendingPatch) return;
      const live = needsLiveConfirm(pendingPatch);
      if (!live) {
        await commitPatch({});
        return;
      }
      if (confirmStep === 1) {
        confirmStep = 2;
        $("modalTitle").textContent = "Live change — step 2";
        $("modalText").textContent = "Type LIVE and check the box to write the config.";
        $("modalOk").textContent = "Save live config";
        return;
      }
      if (!$("liveCheck").checked || $("liveType").value.trim() !== "LIVE") {
        toast("Check the box and type LIVE");
        return;
      }
      await commitPatch({ confirm_live: "LIVE" });
    };

    if ($("btnRestartRunner")) {
      $("btnRestartRunner").onclick = async () => {
        try {
          await postJob("/api/jobs/restart-runner", {});
          toast("Restarting runner…");
          $("restartBanner").classList.add("show");
          await loadState();
        } catch (e) { toast(String(e.message || e)); }
      };
    }
    if ($("btnRunLearn")) {
      $("btnRunLearn").onclick = async () => {
        try {
          await postJob("/api/jobs/learn", { apply: true });
          toast("Auto-learn started…");
          await loadState();
        } catch (e) { toast(String(e.message || e)); }
      };
    }
    if ($("btnRunLearnDry")) {
      $("btnRunLearnDry").onclick = async () => {
        try {
          await postJob("/api/jobs/learn", { dry_run: true, apply: false });
          toast("Learn dry-run started…");
          await loadState();
        } catch (e) { toast(String(e.message || e)); }
      };
    }
    if ($("btnRunOmega")) {
      $("btnRunOmega").onclick = async () => {
        try {
          await postJob("/api/jobs/omega", {});
          toast("Omega coach started…");
          await loadState();
        } catch (e) { toast(String(e.message || e)); }
      };
    }

    const hash = (location.hash || "#overview").slice(1);
    if (["overview","live","journal","risk","symbols","omega","broker"].includes(hash)) setView(hash);
    else setView("overview");
    loadState();
    schedulePoll();
  </script>
</body>
</html>
"""
