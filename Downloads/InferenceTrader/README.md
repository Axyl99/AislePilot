# Inference & Defense Portfolio Trader

AI-powered portfolio analysis and trade recommendation engine built on Claude + Alpaca.

## Architecture

```
┌─────────────────────────────────────────────┐
│              FastAPI Server (:8100)          │
│                                             │
│  ┌──────────┐  ┌──────────┐  ┌───────────┐ │
│  │ Scheduler│  │ Endpoints│  │  Notifier  │ │
│  │ (7AM CT) │  │ REST API │  │ Slack/Email│ │
│  └────┬─────┘  └────┬─────┘  └─────┬─────┘ │
│       │              │              │       │
│  ┌────▼──────────────▼──────────────▼─────┐ │
│  │           Claude Analyst Agent         │ │
│  │  (CLAUDE.md thesis + analysis prompt)  │ │
│  └────┬──────────────┬──────────────┬─────┘ │
│       │              │              │       │
│  ┌────▼─────┐  ┌─────▼────┐  ┌─────▼────┐  │
│  │  Alpaca  │  │  Macro   │  │ Portfolio │  │
│  │  Broker  │  │  Fetcher │  │  Config   │  │
│  │(paper)   │  │(ETF prox)│  │ (targets) │  │
│  └──────────┘  └──────────┘  └──────────┘  │
└─────────────────────────────────────────────┘
```

## Quick Start

### 1. Get API Keys

**Alpaca (paper trading):**
- Sign up at https://app.alpaca.markets/signup
- Go to Paper Trading → API Keys → Generate
- Copy API Key + Secret Key

**Anthropic:**
- Get API key from https://console.anthropic.com/

### 2. Configure

```bash
cd inference-trader
cp .env.example .env
# Edit .env with your API keys
```

### 3. Install & Run

```bash
pip install -e .
python server.py
```

Server runs on http://localhost:8100

### 4. Seed Paper Portfolio

Fund your Alpaca paper account with $300K (default paper balance is $100K — you can reset it in the Alpaca dashboard to $300K for the $200K inference + $100K defense portfolios).

Then use the API to place initial positions:
```bash
# Example: Buy $34K of NVDA
curl -X POST http://localhost:8100/trade \
  -H "Content-Type: application/json" \
  -d '{"ticker": "NVDA", "side": "buy", "amount": 34000}'
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | Health check + next analysis time |
| GET | `/account` | Alpaca account summary |
| GET | `/positions` | Current positions with P&L |
| GET | `/targets` | Target vs actual allocation drift |
| GET | `/technicals/{ticker}` | RSI, SMAs, volume for any stock |
| GET | `/macro` | Macro snapshot via proxy ETFs |
| POST | `/analyze` | **Trigger full Claude analysis** |
| GET | `/analyze/{ticker}` | Quick single-stock check |
| GET | `/last-analysis` | Most recent analysis results |
| POST | `/trade` | Execute a trade (paper only) |
| GET | `/private-positions` | Private/pre-IPO tracking |

## Daily Workflow

1. **7:00 AM CT (auto):** Scheduler runs full analysis
2. **Slack/Email:** Notification with signals, alerts, trade recs
3. **Review:** D reviews recommendations in Slack or via `/last-analysis`
4. **Approve:** If trades look good, execute via `/trade` endpoint or Alpaca dashboard
5. **Ad-hoc:** Use `/analyze/{ticker}` for quick checks during the day

## Week 2 Additions (TODO)

- [ ] VARRD MCP integration for backtesting and pattern detection
- [ ] Web search integration for geopolitical signal ingestion
- [ ] Slack interactive buttons for trade approval
- [ ] Historical analysis storage (SQLite or Supabase)
- [ ] Dashboard UI (React/TypeScript)
- [ ] Fidelity CSV import for retirement account tracking

## Files

```
inference-trader/
├── CLAUDE.md            # Portfolio thesis + analysis framework (system prompt)
├── server.py            # FastAPI server with scheduler
├── analyst.py           # Claude API integration
├── broker.py            # Alpaca trading client
├── macro.py             # Macro data fetcher
├── notify.py            # Slack + email notifications
├── portfolio_config.py  # Target allocations + position metadata
├── pyproject.toml       # Dependencies
├── .env.example         # Environment template
└── README.md            # This file
```

## Important Notes

- **Paper trading only.** Never connects to live brokerage without explicit migration.
- **Human-in-the-loop.** Claude recommends, D approves. No auto-execution.
- **Private positions tracked manually.** Cerebras, Lambda, Positron, Etched, Shield AI, Anduril, Saronic are not on Alpaca.
- **Not financial advice.** This is a personal analysis tool.
