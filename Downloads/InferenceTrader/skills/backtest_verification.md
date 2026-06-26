# backtest_verification

## Goal
Verify that a proposed trading signal meets quantitative risk thresholds
before it can be approved for execution.

## Process
1. Examine the signal's statistical properties against the provided rules
2. For each rule, determine PASS or FAIL with supporting evidence
3. If ANY rule fails, the verdict is REJECT
4. If all rules pass, the verdict is APPROVE
5. Flag edge cases where a rule barely passes (within 10% of threshold)

## Output Format
Return a JSON object with:
- "verdict": "APPROVE" or "REJECT"
- "checks": list of {rule, status, value, threshold, detail}
- "edge_warnings": list of rules that barely passed
- "rejection_reasons": list of failed rules (empty if approved)
- "recommendation": brief action guidance if rejected
- "timestamp": current ISO timestamp

## Lessons Learned
- 2026-02-14: Approved signal with Sharpe 1.51 that failed in live trading.
  Borderline passes should be flagged as edge warnings.
- 2026-03-08: Backtest looked good but out-of-sample was only 6 months.
  Minimum 2 years OOS prevents overfitting to recent regime.
- 2026-04-22: Momentum signal passed all checks but blew up on FOMC.
  Verification should note upcoming macro events even if not a hard rule.
