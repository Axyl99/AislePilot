# alpha_research

## Goal
Generate signals using linear regression on the last 30 days
of price and volume data.

## Rules
- Sharpe ratio must be above 1.5 in 3 of the last 5 backtests
- Position size limited to 2 percent of capital per signal
- Skip signals on FOMC announcement days
- Skip signals 48 hours before earnings releases
- Cap sector exposure at 30 percent of portfolio

## Output Format
Return a JSON object with:
- "signals": list of {ticker, signal, confidence, reasoning, position_size_pct}
- "top_conviction": the single highest-confidence trade
- "risk_flags": any warnings (FOMC proximity, earnings blackout, sector cap breach)
- "skipped": list of {ticker, reason} for any signals filtered out by rules
- "backtest_sharpe": Sharpe ratio of the signal set over trailing 5 windows
- "sector_exposure": dict of sector -> current % exposure
- "timestamp": current ISO timestamp

## Lessons Learned
- 2026-02-14: Lost 4.2 percent during earnings week.
  New rule: skip any signal 48 hours before earnings.
- 2026-03-08: Sector exposure breach caused 6 percent drawdown.
  New rule: cap sector exposure at 30 percent.
- 2026-04-22: Momentum signal blew up on FOMC day.
  New rule: kill all momentum signals on FOMC days.
