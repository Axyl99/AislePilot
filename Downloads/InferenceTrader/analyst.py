"""Claude-powered portfolio analyst agent."""

import os
import json
from pathlib import Path
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()

client = Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
CLAUDE_MD = Path(__file__).parent / "CLAUDE.md"


def build_analysis_prompt(positions: list[dict], technicals: dict, macro: dict, account: dict) -> str:
    return f"""Analyze the current state of my inference and defense portfolios.

## Account Summary
```json
{json.dumps(account, indent=2)}
```

## Current Positions (from Alpaca paper trading)
```json
{json.dumps(positions, indent=2)}
```

## Technical Indicators (per position)
```json
{json.dumps(technicals, indent=2)}
```

## Macro Environment
```json
{json.dumps(macro, indent=2)}
```

Based on the thesis in CLAUDE.md, provide:
1. Overall portfolio health assessment
2. Any positions that need attention (RSI extremes, drift from targets, thesis violations)
3. Specific trade recommendations if any (with confidence scores)
4. Key risks to monitor this week
5. Any rebalancing needed

Respond in the JSON format specified in CLAUDE.md."""


def run_analysis(positions: list[dict], technicals: dict, macro: dict, account: dict) -> dict:
    system_prompt = CLAUDE_MD.read_text()
    user_prompt = build_analysis_prompt(positions, technicals, macro, account)

    response = client.messages.create(
        model=os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514"),
        max_tokens=4096,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    text = response.content[0].text

    # Extract JSON from response
    try:
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0]
        return json.loads(text.strip())
    except json.JSONDecodeError:
        return {
            "raw_analysis": text,
            "parse_error": True,
            "date": None,
        }


def run_quick_check(ticker: str, technicals: dict, context: str = "") -> dict:
    """Quick single-stock analysis for ad-hoc checks."""
    system_prompt = CLAUDE_MD.read_text()

    response = client.messages.create(
        model=os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514"),
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": f"""Quick analysis on {ticker}:

Technicals: {json.dumps(technicals, indent=2)}
Context: {context}

Is this a BUY, HOLD, SELL, or TRIM right now? Brief reasoning. JSON response with signal, confidence (0-1), and reasoning."""}],
    )

    text = response.content[0].text
    try:
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0]
        return json.loads(text.strip())
    except json.JSONDecodeError:
        return {"raw": text, "parse_error": True}
