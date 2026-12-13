# Phase 6 research | 2026-12-13

Five tests passed. TradingAI-Adaptive-Paper scheduled daily 08:00 London and verified via a manual task start. First scheduled run and first simulated fills remain unverified. Daily brief updated. Hybrid halted in 23 annual trials out of 30, comprising 15 daily-only, four drawdown-only and four combined triggers. Do not promote to live.

## Historical validation | 2026-12-13

Completed an offline GBP replay over 7,783 sessions through 4 December 2026 using 1,231 historical S&P index listings, five published signal examples and matched SPY controls. The seven checks passed. A second full run reproduced the comparison and both decision and trade journals byte for byte. Benchmark.cmd opens the local report. See validation/METHODS.md for sources, assumptions and output locations.

The one-position phone screen underperformed its matched comparator. A 20-session exit is a simulation assumption. The 100/300 moving-average signal warrants forward evaluation but produced just 15 orders. No strategy was promoted, no funds moved and no automation changed. February 2027 is a possible review point only. No go-live date is scheduled.

## Activity integration | 2026-12-13

Deployed Activity.ps1 alongside the pilot. Live read-only checks verified active orders, history, dividends, transactions and metadata. The history reader supports the broker's timestamped transaction cursors and flags truncated samples. Review groups fills and reported costs without changing strategy rules. Pilot reconciliation does not alter the approval ledger.

The daily 21:30 brief includes the activity summary. The first scheduled delivery of this update remains unverified. Ten gateway tests and seven activity tests passed, plus the masked setup check. No additional order routes, keys or external plugin were enabled. No live submission or cancellation was attempted.

## Phone order pilot | 2026-12-13

Installed a separate operator tool in %USERPROFILE%\TradingAI-Orders. No execution credential enrolled, no pending ticket and no live order attempted at deployment. The existing monitoring key is never used by this tool. Weekday chat review at 15:10 London verified active. Only preview and proposal creation are scheduled. Submission requires a separate explicit user decision for an exact ticket. See README for expiry, operator controls and how to disable.

The conservative initial limit is one USD 8 DAY buy attempt before charges and one separately approved exit. The GBP 1,000 plan is not enabled. Local controls do not isolate broker funds. The order tool is not independently authenticated against ChatGPT identity. Eight mock tests and the masked enrollment self-test passed. Live execution, broker order permissions, phone delivery and revocation of previously exposed credentials remain unverified.

## Phase 4 status | 2026-12-13

Autonomous forward simulation deployed in %USERPROFILE%\TradingAI-Research\paper. Paper.cmd opens the report. TradingAI-Paper completed a Task Scheduler start with exit 0. First timed run due 14 December at 07:30 London. The existing 21:30 brief now separates virtual and live results.

Momentum and low volatility each start with USD 10,000 virtual cash. SPY is a separate reference. The initial 11 December data produced two ten-name target lists recorded 13 December at 18:27 UTC. No simulated fills yet. Earliest eligible close is 14 December, normally observable in the 15 December refresh. Never reinterpret historical backtests as forward results.

Six synthetic tests passed. Verified repeat-run state hash, one ledger entry, zero fills, three cash portfolios, 20 pending targets and desktop and narrow layouts. First market-data settlement and delivery of the updated daily brief are pending observation. No broker integration in this phase.

## Phase 3 status | 2026-12-13

Research.cmd opens the independent US market screen. The signed-in Windows task TradingAI-Market-Research ran successfully through Task Scheduler at 18:23 London. First timed refresh due 14 December at 06:30. Deployment is %USERPROFILE%\TradingAI-Research because Codex virtualised a new LocalAppData folder that the scheduler could not see. Use Install-Research.ps1 after reviewed changes.

First close 11 December 2026. Screened 500 of 503 index members. FDXF, HONA and VYLR lacked complete coverage. Tests span 1,493 sessions from 4 January 2021. The model estimates one missing exit for momentum and 14 for low volatility. Review stress results before interpreting any comparison. Market research is not connected to order execution.

Five Python tests, Phase 2 regression tests and the independent SQL and ledger checks passed. Offline replay reproduced the returns. The browser checks covered ticker search, both date ranges and desktop and narrow layouts. The existing daily brief now includes research health and market context. Phone delivery and the next automatic research refresh remain unobserved.

## Phase 2 status | 2026-12-13

Live read-only monitoring deployed. No order functionality. Dashboard.cmd opens the private local dashboard on the host. README.md covers installation, privacy, thresholds, tests and shutdown.

## Verified

- Windows Task Scheduler job TradingAI-Live-ReadOnly uses the signed-in user's limited token. It runs on logon and repeats every 15 minutes. Two manual starts through Task Scheduler succeeded. The latest check at 18:11 London confirmed exit 0 and the same timestamp in SQLite, dashboard and daily JSON.
- The collector loads Windows DPAPI credentials and uses only the account summary and positions GET routes. The private deployment under %LOCALAPPDATA%\TradingAI-Live\app matches the project runtime files. Run Install-Monitor.ps1 after reviewing future changes.
- SQLite payloads are encrypted. Display files in the private Windows profile contain financial data in clear text. Account details are excluded from this status file.
- Windows PowerShell tests passed for mock requests, encryption, risk thresholds, gaps, account changes, event deduplication and database history. Edge rendered the dashboard at 390 and 1280 pixels. A publication failure on an early repeat run was fixed and retested. The first risk alert was acknowledged and the queue cleared.
- Both local ChatGPT automations were verified active in this thread. Trading 212 portfolio alerts checks every 15 minutes. Trading 212 daily portfolio and market brief runs at 21:30 London time and includes public web research.

## Pending observation

The unattended 18:15 portfolio run returned exit 0. Phone notification delivery and the first scheduled market brief remain unverified. Keep Windows signed in and Codex online. Daily comparison needs a previous London day. Volatility needs five valid daily changes. No pre-deployment history was imported. The read-only client cannot confirm revocation or the scope of a previously exposed key.

## Phase 1 archive

## Live read-only setup

Live authentication verified on 2026-12-13 at 17:54 UTC. Account summary and open positions both succeeded using the separate encrypted live store. Live.cmd opens the local masked form. No order support. Revocation of the previously shared pair has not been independently verified.

## Earlier practice setup (superseded)

The operator reported saving credentials and identified the pair shared in chat as live. Treat that pair as compromised. Revocation is unconfirmed. The saved pair's environment is unknown. No saved credentials were inspected or used during this follow-up. No authenticated requests were made and no balances or positions were retrieved.

Before running Snapshot, revoke the exposed pair in Trading 212, switch to Practice and generate a fresh pair with only account and portfolio read permissions. Run Setup locally to replace the saved pair. Confirm replacement without sharing either value. Keep all requests restricted to the demo host.

Windows 11 Pro x64 build 26200. Windows PowerShell available with Restricted default policy. Git 2.56.0.windows.4 available via Codex. Only a Python WindowsApps alias was found on the user path. No py launcher or Docker CLI found. WSL reports uninstalled. No runtime installations or permanent policy changes.

Practice.ps1 handles masked setup and JSON snapshots. src/Practice.ps1 implements DPAPI, HTTP GET, validation and event logging. tests/Test.ps1 exercises these locally. See README for commands and official references.

Both demo GET endpoints returned HTTP 401 during initial unauthenticated probes. Authenticated Snapshot and comparison with the practice UI remain pending. Record only the verification outcome here. No scheduler, live endpoint or order capability.

Git was initialized on main by the sandbox user. Windows denied changing .git ownership. For this known checkout use git -c safe.directory=C:/TRAIDINGAI status --short under the server user. No global trust exception was configured. No commit made.

