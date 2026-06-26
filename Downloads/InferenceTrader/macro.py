"""Macro environment data fetcher using Alpaca data + web signals."""

from broker import data_client, get_bars
from alpaca.data.requests import StockSnapshotRequest


# Proxy tickers for macro signals (tradeable on Alpaca)
MACRO_PROXIES = {
    "oil": "USO",      # United States Oil Fund
    "vix": "VIXY",     # ProShares VIX Short-Term Futures
    "gold": "GLD",     # SPDR Gold Shares
    "bonds": "TLT",    # iShares 20+ Year Treasury
    "dollar": "UUP",   # Invesco DB US Dollar Index
    "defense": "ITA",  # iShares Aerospace & Defense
    "energy": "XLE",   # Energy Select Sector SPDR
    "sp500": "SPY",    # S&P 500
}


def get_macro_snapshot() -> dict:
    """Get current macro environment via proxy ETFs."""
    tickers = list(MACRO_PROXIES.values())

    try:
        request = StockSnapshotRequest(symbol_or_symbols=tickers)
        snapshots = data_client.get_stock_snapshot(request)
    except Exception as e:
        return {"error": str(e)}

    result = {}
    for label, ticker in MACRO_PROXIES.items():
        snap = snapshots.get(ticker)
        if not snap:
            continue

        current = float(snap.daily_bar.close) if snap.daily_bar else None
        prev = float(snap.previous_daily_bar.close) if snap.previous_daily_bar else None
        change_pct = ((current - prev) / prev * 100) if current and prev else None

        result[label] = {
            "ticker": ticker,
            "price": current,
            "prev_close": prev,
            "change_pct": round(change_pct, 2) if change_pct else None,
        }

    # Derive sentiment signals
    oil_chg = result.get("oil", {}).get("change_pct", 0) or 0
    vix_price = result.get("vix", {}).get("price", 20) or 20
    gold_chg = result.get("gold", {}).get("change_pct", 0) or 0
    sp500_chg = result.get("sp500", {}).get("change_pct", 0) or 0

    if vix_price > 30:
        sentiment = "fear"
    elif vix_price > 25:
        sentiment = "cautious"
    elif vix_price > 18:
        sentiment = "neutral"
    else:
        sentiment = "bullish"

    result["derived"] = {
        "sentiment": sentiment,
        "oil_stress": oil_chg > 3,
        "flight_to_safety": gold_chg > 1 and sp500_chg < -1,
        "risk_on": sp500_chg > 1 and vix_price < 20,
        "stagflation_risk": oil_chg > 2 and sp500_chg < 0,
    }

    return result


def get_sector_rotation() -> dict:
    """Compare sector ETF performance to detect rotation."""
    sectors = {
        "tech": "XLK",
        "energy": "XLE",
        "defense": "ITA",
        "healthcare": "XLV",
        "financials": "XLF",
        "utilities": "XLU",
        "consumer_disc": "XLY",
        "consumer_staples": "XLP",
    }

    try:
        tickers = list(sectors.values())
        request = StockSnapshotRequest(symbol_or_symbols=tickers)
        snapshots = data_client.get_stock_snapshot(request)
    except Exception as e:
        return {"error": str(e)}

    performance = {}
    for label, ticker in sectors.items():
        snap = snapshots.get(ticker)
        if not snap or not snap.daily_bar or not snap.previous_daily_bar:
            continue
        current = float(snap.daily_bar.close)
        prev = float(snap.previous_daily_bar.close)
        performance[label] = round((current - prev) / prev * 100, 2)

    sorted_sectors = sorted(performance.items(), key=lambda x: x[1], reverse=True)

    return {
        "sector_performance": dict(sorted_sectors),
        "leaders": [s[0] for s in sorted_sectors[:3]],
        "laggards": [s[0] for s in sorted_sectors[-3:]],
        "inference_relevant": {
            "tech": performance.get("tech"),
            "energy": performance.get("energy"),
            "utilities": performance.get("utilities"),
        },
        "defense_relevant": {
            "defense": performance.get("defense"),
        },
    }
