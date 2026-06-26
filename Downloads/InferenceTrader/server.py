"""FastAPI server for portfolio analysis and trade management."""

import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from apscheduler.schedulers.background import BackgroundScheduler

from portfolio_config import get_public_tickers, get_all_positions, INFERENCE_POSITIONS, DEFENSE_POSITIONS
from broker import get_account_summary, get_positions, get_technicals, submit_order
from macro import get_macro_snapshot, get_sector_rotation
from analyst import run_analysis, run_quick_check
from notify import notify
from ingest import (
    start_loops, stop_loops, state, ingest_data, generate_signal,
    verify_signal, execute, enable_auto_mode, disable_auto_mode,
    is_auto_mode_enabled,
)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("inference-trader")

# Store last analysis in memory
last_analysis: dict = {}


def run_scheduled_analysis():
    """Run full portfolio analysis — triggered by scheduler or manually."""
    global last_analysis
    log.info("🔄 Running scheduled portfolio analysis...")

    try:
        account = get_account_summary()
        positions = get_positions()
        macro = get_macro_snapshot()

        # Calculate % of portfolio for each position
        total_value = account.get("portfolio_value", 1)
        for p in positions:
            p["pct_of_portfolio"] = round(p["market_value"] / total_value * 100, 2) if total_value > 0 else 0

        # Get technicals for all public tickers
        tickers = get_public_tickers()
        technicals = {}
        for ticker in tickers:
            try:
                technicals[ticker] = get_technicals(ticker)
            except Exception as e:
                log.warning(f"Failed to get technicals for {ticker}: {e}")
                technicals[ticker] = {"error": str(e)}

        # Add sector rotation data
        macro["sector_rotation"] = get_sector_rotation()

        # Run Claude analysis
        analysis = run_analysis(positions, technicals, macro, account)
        analysis["_meta"] = {
            "timestamp": datetime.now().isoformat(),
            "account_value": account.get("portfolio_value"),
            "positions_count": len(positions),
            "tickers_analyzed": len(technicals),
        }

        last_analysis = analysis

        # Send notifications
        notify(analysis)

        log.info(f"✅ Analysis complete. {len(analysis.get('signals', []))} signals generated.")
        return analysis

    except Exception as e:
        log.error(f"❌ Analysis failed: {e}", exc_info=True)
        return {"error": str(e)}


# Scheduler setup
scheduler = BackgroundScheduler()
# Run at 7:00 AM CT (13:00 UTC) Mon-Fri, 30 min before market open
scheduler.add_job(run_scheduled_analysis, "cron", hour=13, minute=0, day_of_week="mon-fri", id="daily_analysis")


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.start()
    start_loops()
    log.info("Scheduler started — daily analysis at 7:00 AM CT, ingestion every 1h")
    yield
    stop_loops()
    scheduler.shutdown()


app = FastAPI(
    title="Inference & Defense Portfolio Trader",
    description="AI-powered portfolio analysis engine for tokens-per-watt and defense autonomy theses",
    version="0.1.0",
    lifespan=lifespan,
)


# ============ API Endpoints ============

@app.get("/")
def health():
    return {
        "status": "running",
        "service": "inference-trader",
        "last_analysis": last_analysis.get("_meta", {}).get("timestamp"),
        "next_run": str(scheduler.get_job("daily_analysis").next_run_time) if scheduler.get_job("daily_analysis") else None,
    }


@app.get("/account")
def account():
    return get_account_summary()


@app.get("/positions")
def positions():
    return get_positions()


@app.get("/targets")
def targets():
    """Show target allocations vs current positions."""
    current = {p["ticker"]: p for p in get_positions()}
    all_targets = get_all_positions()

    comparison = []
    for t in all_targets:
        cur = current.get(t.ticker, {})
        comparison.append({
            "ticker": t.ticker,
            "portfolio": t.portfolio,
            "tier": t.tier,
            "target_alloc": t.target_alloc,
            "current_value": cur.get("market_value", 0),
            "drift": round(cur.get("market_value", 0) - t.target_alloc, 2),
            "drift_pct": round((cur.get("market_value", 0) - t.target_alloc) / t.target_alloc * 100, 2) if t.target_alloc > 0 else 0,
            "status": t.status,
        })

    return {"comparison": comparison}


@app.get("/technicals/{ticker}")
def technicals(ticker: str):
    ticker = ticker.upper()
    return get_technicals(ticker)


@app.get("/macro")
def macro():
    return {
        "snapshot": get_macro_snapshot(),
        "sector_rotation": get_sector_rotation(),
    }


@app.post("/analyze")
def analyze_now():
    """Trigger a full portfolio analysis immediately."""
    return run_scheduled_analysis()


@app.get("/analyze/{ticker}")
def analyze_ticker(ticker: str, context: str = ""):
    """Quick single-stock analysis."""
    ticker = ticker.upper()
    tech = get_technicals(ticker)
    return run_quick_check(ticker, tech, context)


@app.get("/last-analysis")
def get_last_analysis():
    if not last_analysis:
        raise HTTPException(status_code=404, detail="No analysis has been run yet. POST /analyze to trigger one.")
    return last_analysis


class TradeRequest(BaseModel):
    ticker: str
    side: str  # "buy" or "sell"
    amount: float
    order_type: str = "market"  # "market" or "limit"
    limit_price: float | None = None


@app.post("/trade")
def execute_trade(trade: TradeRequest):
    """Execute a trade (paper trading only). Requires explicit call — never auto-triggered."""
    log.info(f"🔔 TRADE REQUEST: {trade.side.upper()} {trade.ticker} ${trade.amount}")
    result = submit_order(
        ticker=trade.ticker.upper(),
        side=trade.side.lower(),
        amount=trade.amount,
        order_type=trade.order_type,
        limit_price=trade.limit_price,
    )
    log.info(f"✅ Order submitted: {result}")
    return result


@app.get("/data/latest")
def latest_data():
    """Return the latest ingested market data."""
    df = state.read("latest_data.parquet")
    if df is None:
        raise HTTPException(status_code=404, detail="No data ingested yet. Wait for the next cycle or restart the server.")
    return {
        "rows": len(df),
        "symbols": sorted(df["symbol"].unique().tolist()),
        "date_range": [str(df["date"].min()), str(df["date"].max())],
        "sample": df.tail(10).to_dict(orient="records"),
    }


@app.get("/signal/pending")
def pending_signal():
    """Return the latest Claude-generated alpha signal."""
    signal = state.read("pending_signal.json")
    if signal is None:
        raise HTTPException(status_code=404, detail="No signal generated yet. Waiting for data_updated event.")
    return signal


@app.get("/signal/verified")
def verified_signal():
    """Return the latest verified (approved) signal."""
    result = state.read("verified_signal.json")
    if result is None:
        raise HTTPException(status_code=404, detail="No verified signal yet.")
    return result


@app.get("/signal/rejected")
def rejected_signal():
    """Return the latest rejected signal with failure reasons."""
    result = state.read("rejected_signal.json")
    if result is None:
        raise HTTPException(status_code=404, detail="No rejected signals.")
    return result


@app.get("/auto-mode")
def auto_mode_status():
    """Check auto-mode status."""
    return {
        "enabled": is_auto_mode_enabled(),
        "warning": "Auto-mode executes trades on verified signals. Paper trading only.",
    }


class AutoModeRequest(BaseModel):
    confirm: str


@app.post("/auto-mode/enable")
def auto_mode_enable(req: AutoModeRequest):
    """Enable auto-mode. Requires confirm='I_ACCEPT_RISK'."""
    try:
        enable_auto_mode(confirm=req.confirm)
        return {"enabled": True, "warning": "Auto-mode is now ACTIVE. Verified signals will execute automatically."}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/auto-mode/disable")
def auto_mode_disable():
    """Disable auto-mode."""
    disable_auto_mode()
    return {"enabled": False}


@app.get("/trades/active")
def active_trades():
    """Return currently active auto-executed trades."""
    trades = state.read("active_trades.json")
    if trades is None:
        raise HTTPException(status_code=404, detail="No active trades.")
    return trades


@app.get("/trades/log")
def execution_log():
    """Return the auto-mode execution audit log."""
    log_data = state.read("execution_log.json")
    if log_data is None:
        return {"entries": []}
    return {"entries": log_data}


@app.get("/private-positions")
def private_positions():
    """Return private/pre-IPO positions (tracked manually, not on Alpaca)."""
    private = [p.model_dump() for p in get_all_positions() if p.status == "private"]
    return {
        "positions": private,
        "total_value": sum(p["target_alloc"] for p in private),
        "note": "These positions are tracked manually. Update via portfolio_config.py when valuations change.",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8100)
