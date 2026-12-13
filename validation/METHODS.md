# Historical validation | 13 December 2026

## Decision

Keep real-money execution disabled. Treat February 2027 as an evidence review. The single-position screen did not outperform matched SPY. The best compound growth among the main comparisons came from the momentum portfolio, which experienced a 62.97% drawdown. A separate slower trend strategy is worth following prospectively, but 15 simulated buys and sells provide little evidence about a one-month horizon.

## What the replay can establish

This is a retrospective test of deterministic decisions, not a reconstruction of what an AI or a human would have decided at the time. No point-in-time news, approval logs, order book, Trading 212 listing archive or vintage forecasts were available. No present-day headlines were turned into historical signals. No agent, bot framework or brokerage API is called by the replay.

The core stock models use adjusted daily USD closes and membership as of each signal date from [Johnbrick123/sp500-data](https://github.com/Johnbrick123/sp500-data). Investor returns are translated through [DEXUSUK](https://fred.stlouisfed.org/series/DEXUSUK), USD per GBP. This is a retrospective translation using the daily rate, never an input to ranking. Missing observations carry only past rates, up to five calendar days. The equity history runs to 11 December, but the frozen exchange-rate observations stop at 4 December 2026. The test ends there. 1995 provides indicator warm-up. The 300-day rule waits for its first 300 observations in March 1996.

The study uses 7,783 common sessions from 2 January 1996 to 4 December 2026. An index member can enter rankings only with 200 consecutive usable sessions. Historical labels like ABC-YYYYMM are kept for identity, removing the suffix only when testing the original one-to-five-letter ticker rule. Otherwise the code could identify future removals. The literal unmodified-label result in study.json is a bias diagnostic. Today's protected ticker list is excluded from the phone screen throughout. The two general paper models retain their original index universe.

## Current models and the phone rule

- Momentum and low volatility use the original top-ten rules and 21-session review interval. Signals are set after a close and filled at the following close. An unavailable purchase price leaves cash. Unsellable positions remain outside the rebalance until marked or removed. Base settlement on missing prices after index removal is 95% of the last mark. No claim is made that these are actual merger proceeds.
- The phone screen takes the first eligible stock from the low-volatility ten. It also needs positive 21- and 126-session performance, a close above the 200-day average and annualised 63-day volatility no higher than 25%.
- Only the candidate generation step can be replayed. The real pilot permits a single USD 8 buy attempt, requires fresh broker checks and approval, and has no fixed holding period. For research only, model repeated GBP 200 positions, one at a time, starting at GBP 1,000. Enter at next close and exit after 20 sessions. The new decision can be made at the exit close. Compare with investing the same amount in SPY at exactly the same times. Do not count signals near the data boundary without complete holding windows.
- Across 7,405 overlapping observations, mean 20-session performance was -0.47%, versus +0.34% for SPY. These observations share dates and holdings. The separate non-overlapping journal has 361 completed trades. The optional block bootstrap in study.json resamples six consecutive paired trades at a time. It cannot account for incorrect data or settlement assumptions.
- In the 361-trade test, 45 missing exits used estimated settlement. Base ending balances were GBP 696.87 and GBP 1,262.05 for matched SPY. Assuming settlement at the last mark raised the screen to GBP 1,147.96. Flat settlement and zero fees gave GBP 1,510.61 versus GBP 1,625.27. The sign of the shortfall persisted. In the severe stress run stake size can shrink with remaining capital, changing the matched benchmark.
- A separate limit sensitivity uses only days when the next adjusted close was no higher than the reference and assumes execution at the prior reference. This deliberately rough proxy cannot establish intraday fills. The historical data cannot reproduce approval times, live limit rounding, partial fills or execution availability.
- Base costs are 0.25% per side, comprising a hypothetical 0.10% trading friction plus the [0.15% applicable FX fee](https://helpcentre.trading212.com/hc/en-us/articles/360018909758-What-is-the-FX-fee-Invest-Stocks-ISA). Costs apply to turnover. No interest on cash, taxation, share-size rounding or terminal liquidation is modelled. The USD-to-GBP daily rate is not the broker's quoted conversion rate. Adjusted closes model reinvestment.

## External signals

These are implementations of published rules under a common harness. The code does not measure or certify vendor returns. Long or cash only, no leverage, no pyramiding. Model switches occur at the next close. All external rules use SPY to isolate timing rather than stock selection. The reference SPY in comparison.csv enters at the first next close and pays the same one-way cost. The original phase 3 reference retained in curves.csv is before fees and starts one close earlier.

| Reference | Rule and adaptation |
|---|---|
| [QuantConnect LEAN](https://github.com/QuantConnect/Lean/blob/master/Algorithm.Python/MovingAverageCrossAlgorithm.py) | 15/30 exponential averages, 0.015% entry buffer. Sell when fast is below slow. Daily close signals here. |
| [Quantopian Zipline](https://github.com/quantopian/zipline/blob/master/zipline/examples/dual_moving_average.py) | 100/300 simple moving averages. Replace AAPL and fixed share counts with funded SPY exposure. |
| [Backtrader Quickstart](https://www.backtrader.com/docu/quickstart/quickstart/) | Hold above a 15-day simple average and exit below it. No parameter optimisation. |
| [Community backtesting.py example](https://github.com/joey0629/trading-toolkits/blob/main/8_example_backtesting_daily_rsi_spy.py) | Buy on a downward crossing of RSI 30, exit on an upward crossing of 70. Use Wilder smoothing over 14 sessions. No repeated buys. |
| [Freqtrade template](https://github.com/freqtrade/freqtrade/blob/develop/freqtrade/templates/sample_strategy.py) | Exploratory daily transfer of the five-minute crypto entry and exit filters. RSI, triple exponential average and 20-bar typical-price centre. Omit short signals, intraday stops and ROI timing. Just five changes of position. This cannot evaluate the native bot. |

The 1996–2020 and 2021–2026 windows split the same paths. Neither is a clean holdout after retrospective selection. Annualised growth uses 252 intervals per year. Maximum drawdown is the worst close-to-close fall from a previous peak. Sharpe uses zero risk-free interest. Parameter neighbours for the 100/300 rule were checked after seeing its result. They are sensitivity analysis only. In the £200 entry-cap scenario a £10 loss initiates a next-close exit. A £30 daily loss or £100 peak decline freezes new entries permanently for the test. The cap applies at entry and winners can grow. The slow crossover hit the £100 review level in December 2000. The fully invested ranking is not the expected return of the constrained portfolio.

## Reproduce and inspect

From C:\TRAIDINGAI run powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\Replay.ps1. The existing Python runtime, NumPy, private DuckDB install and original frozen files under %USERPROFILE%\TradingAI-Research\validation\inputs are required. Preserve those files including DEXUSUK.csv before rerunning. The script verifies hashes and reuses the frozen local files independently of rolling research updates. It writes to validation only. Run Benchmark.cmd to view the offline report.

- comparison.csv, bot_curves.csv, annual.csv and bot_trades.csv cover the benchmark experiments.
- decisions.csv includes signal diagnostics, following marks and overlapping outcomes. single_position.csv includes actual simulated non-overlapping entries and exits.
- rebalances.csv and curves.csv describe the two existing ten-stock models and matched control paths.
- risk_exits.csv, risk_curves.csv and robustness.csv show guarded trials and the slower crossover sensitivity.
- study.json, bots.json and risk.json record calculated results and scenario metadata. The report displays rounded values.

The validation checks include future-data perturbation, cash accounting, missed prices, FX alignment, exit timing, transaction costs and daily drawdown calculations. The ranking implementation is compared with the original at 63 dates. Both historical paper portfolios and the uncosted SPY reference reproduce the saved 1,493-session USD paths before GBP simulations.
