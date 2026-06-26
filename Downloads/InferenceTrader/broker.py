"""Alpaca paper trading client for portfolio management."""

import os
import logging
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, LimitOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockSnapshotRequest, StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from datetime import datetime, timedelta
from dotenv import load_dotenv

log = logging.getLogger("inference-trader.broker")

load_dotenv()

trading_client = TradingClient(
    os.getenv("ALPACA_API_KEY"),
    os.getenv("ALPACA_SECRET_KEY"),
    paper=True,
)

data_client = StockHistoricalDataClient(
    os.getenv("ALPACA_API_KEY"),
    os.getenv("ALPACA_SECRET_KEY"),
)


def get_account_summary() -> dict:
    account = trading_client.get_account()
    return {
        "equity": float(account.equity),
        "cash": float(account.cash),
        "buying_power": float(account.buying_power),
        "portfolio_value": float(account.portfolio_value),
        "day_pnl": float(account.equity) - float(account.last_equity),
        "day_pnl_pct": (float(account.equity) - float(account.last_equity)) / float(account.last_equity) * 100 if float(account.last_equity) > 0 else 0,
    }


def get_positions() -> list[dict]:
    positions = trading_client.get_all_positions()
    return [{
        "ticker": p.symbol,
        "qty": float(p.qty),
        "market_value": float(p.market_value),
        "cost_basis": float(p.cost_basis),
        "unrealized_pnl": float(p.unrealized_pl),
        "unrealized_pnl_pct": float(p.unrealized_plpc) * 100,
        "current_price": float(p.current_price),
        "avg_entry": float(p.avg_entry_price),
        "side": p.side,
        "pct_of_portfolio": 0,  # calculated after
    } for p in positions]


def get_snapshots(tickers: list[str]) -> dict:
    request = StockSnapshotRequest(symbol_or_symbols=tickers)
    snapshots = data_client.get_stock_snapshot(request)
    result = {}
    for ticker, snap in snapshots.items():
        result[ticker] = {
            "price": float(snap.latest_trade.price) if snap.latest_trade else None,
            "volume": int(snap.latest_trade.size) if snap.latest_trade else None,
            "bid": float(snap.latest_quote.bid_price) if snap.latest_quote else None,
            "ask": float(snap.latest_quote.ask_price) if snap.latest_quote else None,
            "prev_close": float(snap.previous_daily_bar.close) if snap.previous_daily_bar else None,
            "day_high": float(snap.daily_bar.high) if snap.daily_bar else None,
            "day_low": float(snap.daily_bar.low) if snap.daily_bar else None,
        }
    return result


def get_bars(ticker: str, days: int = 50) -> list[dict]:
    request = StockBarsRequest(
        symbol_or_symbols=ticker,
        timeframe=TimeFrame.Day,
        start=datetime.now() - timedelta(days=days + 10),
        limit=days,
    )
    bars = data_client.get_stock_bars(request)
    return [{
        "date": bar.timestamp.isoformat(),
        "open": float(bar.open),
        "high": float(bar.high),
        "low": float(bar.low),
        "close": float(bar.close),
        "volume": int(bar.volume),
    } for bar in bars[ticker]]


def calculate_rsi(closes: list[float], period: int = 14) -> float:
    if len(closes) < period + 1:
        return 50.0
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [d if d > 0 else 0 for d in deltas[-period:]]
    losses = [-d if d < 0 else 0 for d in deltas[-period:]]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def get_technicals(ticker: str) -> dict:
    bars = get_bars(ticker, days=200)
    if not bars:
        return {"error": f"No data for {ticker}"}

    closes = [b["close"] for b in bars]
    current = closes[-1]

    sma_50 = sum(closes[-50:]) / min(50, len(closes)) if len(closes) >= 10 else current
    sma_200 = sum(closes[-200:]) / min(200, len(closes)) if len(closes) >= 50 else current

    rsi = calculate_rsi(closes)

    avg_vol = sum(b["volume"] for b in bars[-20:]) / min(20, len(bars))
    last_vol = bars[-1]["volume"]
    vol_ratio = last_vol / avg_vol if avg_vol > 0 else 1.0

    return {
        "ticker": ticker,
        "price": current,
        "sma_50": round(sma_50, 2),
        "sma_200": round(sma_200, 2),
        "vs_50dma": round((current / sma_50 - 1) * 100, 2),
        "vs_200dma": round((current / sma_200 - 1) * 100, 2),
        "rsi_14": round(rsi, 1),
        "volume_ratio": round(vol_ratio, 2),
        "volume_signal": "high" if vol_ratio > 1.5 else "low" if vol_ratio < 0.5 else "normal",
        "trend": "above_both" if current > sma_50 and current > sma_200 else "below_both" if current < sma_50 and current < sma_200 else "mixed",
    }


def submit_order(ticker: str, side: str, amount: float, order_type: str = "market", limit_price: float = None) -> dict:
    if order_type == "limit" and limit_price:
        qty = int(amount / limit_price)
        request = LimitOrderRequest(
            symbol=ticker,
            qty=qty,
            side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
            time_in_force=TimeInForce.DAY,
            limit_price=limit_price,
        )
    else:
        request = MarketOrderRequest(
            symbol=ticker,
            notional=amount,
            side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
            time_in_force=TimeInForce.DAY,
        )

    order = trading_client.submit_order(request)
    return {
        "order_id": str(order.id),
        "ticker": order.symbol,
        "side": str(order.side),
        "qty": str(order.qty) if order.qty else None,
        "notional": str(order.notional) if order.notional else None,
        "status": str(order.status),
        "type": str(order.type),
    }


def close_all() -> list[dict]:
    """Close all open positions. Emergency use only."""
    positions = trading_client.get_all_positions()
    results = []
    for p in positions:
        try:
            trading_client.close_position(p.symbol)
            results.append({"ticker": p.symbol, "status": "closed", "market_value": float(p.market_value)})
            log.warning(f"CLOSED position: {p.symbol} (${float(p.market_value):.2f})")
        except Exception as e:
            results.append({"ticker": p.symbol, "status": "error", "error": str(e)})
            log.error(f"Failed to close {p.symbol}: {e}")
    return results


def drawdown(positions: list[dict]) -> float:
    """Calculate current drawdown as a fraction (0.0 to 1.0).

    Drawdown = total unrealized loss / total cost basis.
    """
    total_cost = sum(p.get("cost_basis", 0) for p in positions)
    total_pnl = sum(p.get("unrealized_pnl", 0) for p in positions)
    if total_cost <= 0:
        return 0.0
    dd = -total_pnl / total_cost if total_pnl < 0 else 0.0
    return round(dd, 4)


def send_orders(signal: dict, max_position: float = 0.02) -> list[dict]:
    """Execute orders from a signal dict, capping each at max_position of portfolio.

    Expects signal to have a "signals" list with entries containing:
        ticker, signal (BUY/SELL/TRIM/ADD), confidence, position_size_pct
    """
    account = get_account_summary()
    portfolio_value = account["portfolio_value"]
    max_amount = portfolio_value * max_position

    results = []
    signals = signal.get("signals", [])
    for s in signals:
        ticker = s.get("ticker")
        action = s.get("signal", "").upper()
        if action not in ("BUY", "ADD", "SELL", "TRIM"):
            continue

        # Respect position_size_pct from signal, but cap at max_position
        size_pct = min(s.get("position_size_pct", max_position), max_position)
        amount = round(portfolio_value * size_pct, 2)
        amount = min(amount, max_amount)

        side = "buy" if action in ("BUY", "ADD") else "sell"

        log.info(f"AUTO ORDER: {side.upper()} {ticker} ${amount} (cap: ${max_amount})")
        try:
            result = submit_order(ticker=ticker, side=side, amount=amount)
            result["auto_mode"] = True
            result["capped_at"] = max_position
            results.append(result)
        except Exception as e:
            log.error(f"Order failed for {ticker}: {e}")
            results.append({"ticker": ticker, "error": str(e), "auto_mode": True})

    return results
