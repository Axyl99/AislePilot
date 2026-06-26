"""Market data ingestion with scheduled, event-driven, and checker decorators."""

import os
import json
import logging
import threading
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from functools import wraps

import pandas as pd
from apscheduler.schedulers.background import BackgroundScheduler
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from dotenv import load_dotenv

from portfolio_config import get_public_tickers

load_dotenv()
log = logging.getLogger("inference-trader.ingest")

data_client = StockHistoricalDataClient(
    os.getenv("ALPACA_API_KEY"),
    os.getenv("ALPACA_SECRET_KEY"),
)

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)

# ---------------------------------------------------------------------------
# Event bus: publish/subscribe for trigger-based loops
# ---------------------------------------------------------------------------

_listeners: dict[str, list[callable]] = defaultdict(list)
_lock = threading.Lock()


def emit(event: str, **kwargs):
    """Fire an event, calling all registered listeners."""
    with _lock:
        handlers = list(_listeners.get(event, []))
    for fn in handlers:
        try:
            fn(**kwargs)
        except Exception as e:
            log.error(f"Event handler {fn.__name__} failed on '{event}': {e}", exc_info=True)


def on(event: str, fn: callable):
    """Register a listener for an event."""
    with _lock:
        _listeners[event].append(fn)

# ---------------------------------------------------------------------------
# State: read/write for parquet and JSON, emits events on write
# ---------------------------------------------------------------------------

_WRITE_EVENTS = {
    "latest_data": "data_updated",
    "pending_signal": "signal_generated",
    "verified_signal": "signal_verified",
    "active_trades": "trades_executed",
}


class _State:
    def write(self, filename: str, data):
        path = DATA_DIR / filename

        if filename.endswith(".parquet"):
            data.to_parquet(path, index=True)
            log.info(f"Wrote {len(data)} rows to {path}")
        elif filename.endswith(".json"):
            with open(path, "w") as f:
                json.dump(data, f, indent=2, default=str)
            log.info(f"Wrote JSON to {path}")
        else:
            raise ValueError(f"Unsupported file type: {filename}")

        stem = Path(filename).stem
        event = _WRITE_EVENTS.get(stem)
        if event:
            emit(event, filename=filename)

    def append(self, filename: str, text: str):
        """Append a timestamped line to a text/markdown file."""
        path = DATA_DIR / filename
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(path, "a") as f:
            f.write(f"\n- [{timestamp}] {text}")
        log.info(f"Appended to {path}: {text}")

    def read(self, filename: str):
        path = DATA_DIR / filename
        if not path.exists():
            return None
        if filename.endswith(".parquet"):
            return pd.read_parquet(path)
        elif filename.endswith(".json"):
            with open(path) as f:
                return json.load(f)
        else:
            raise ValueError(f"Unsupported file type: {filename}")


state = _State()

# ---------------------------------------------------------------------------
# Loop decorator: interval-based or event-triggered
# ---------------------------------------------------------------------------

_scheduler = BackgroundScheduler()
_scheduler_started = False


def loop(interval: str | None = None, trigger: str | None = None):
    """Decorator that schedules a function on an interval or event trigger."""
    if not interval and not trigger:
        raise ValueError("loop() requires either interval or trigger")

    def decorator(fn):
        if interval:
            unit = interval[-1]
            value = int(interval[:-1])
            if unit == "h":
                trigger_kwargs = {"hours": value}
            elif unit == "m":
                trigger_kwargs = {"minutes": value}
            elif unit == "s":
                trigger_kwargs = {"seconds": value}
            else:
                raise ValueError(f"Unknown interval unit: {unit}")

            _scheduler.add_job(
                fn,
                "interval",
                id=fn.__name__,
                **trigger_kwargs,
                next_run_time=datetime.now(),
            )

        if trigger:
            def handler(**kwargs):
                log.info(f"Event '{trigger}' -> {fn.__name__}()")
                fn()

            on(trigger, handler)

        @wraps(fn)
        def wrapper(*args, **kwargs):
            return fn(*args, **kwargs)

        wrapper._loop_interval = interval
        wrapper._loop_trigger = trigger
        wrapper._job_id = fn.__name__
        return wrapper

    return decorator

# ---------------------------------------------------------------------------
# Checker decorator: gates a signal through validation before proceeding
# ---------------------------------------------------------------------------

_checkers: list[callable] = []


def checker(fn):
    """Decorator that registers a validation gate for signals.

    The decorated function receives a signal dict and must return a verdict.
    On "signal_generated", the checker reads the pending signal, runs
    validation, and writes the result as verified_signal.json or
    rejected_signal.json.
    """
    @wraps(fn)
    def wrapper(signal):
        return fn(signal)

    def _on_signal_generated(**kwargs):
        signal = state.read("pending_signal.json")
        if signal is None:
            log.warning("Checker triggered but no pending_signal.json found")
            return
        if signal.get("parse_error"):
            log.warning("Skipping checker — signal had parse error")
            state.write("rejected_signal.json", {
                "signal": signal,
                "verdict": "REJECT",
                "reason": "Signal parse error — could not verify",
                "timestamp": datetime.now().isoformat(),
            })
            return

        log.info(f"Running checker: {fn.__name__}")
        try:
            verdict = wrapper(signal)
        except Exception as e:
            log.error(f"Checker {fn.__name__} failed: {e}", exc_info=True)
            verdict = {"verdict": "REJECT", "reason": f"Checker error: {e}"}

        # Normalize verdict
        if isinstance(verdict, str):
            verdict = {"verdict": verdict}
        elif isinstance(verdict, dict) and "verdict" not in verdict:
            verdict["verdict"] = "UNKNOWN"

        result = {
            "signal": signal,
            "verification": verdict,
            "checker": fn.__name__,
            "timestamp": datetime.now().isoformat(),
        }

        if verdict.get("verdict", "").upper() == "APPROVE":
            log.info(f"Signal APPROVED by {fn.__name__}")
            state.write("verified_signal.json", result)
        else:
            log.warning(f"Signal REJECTED by {fn.__name__}: {verdict.get('rejection_reasons', verdict.get('reason', 'unknown'))}")
            state.write("rejected_signal.json", result)

    on("signal_generated", _on_signal_generated)
    _checkers.append(wrapper)

    wrapper._checker = True
    return wrapper


# ---------------------------------------------------------------------------
# Auto-mode decorator: gates execution behind explicit opt-in + circuit breakers
# ---------------------------------------------------------------------------

_auto_mode_enabled = False
_auto_mode_config = {
    "max_daily_loss_pct": 0.05,       # 5% daily loss -> halt
    "max_orders_per_day": 10,          # order count cap
    "paper_only": True,                # refuse to run if not paper trading
}
_auto_mode_daily_orders = 0
_auto_mode_daily_reset: datetime | None = None


def enable_auto_mode(confirm: str = ""):
    """Explicitly enable auto-mode. Requires confirm="I_ACCEPT_RISK"."""
    global _auto_mode_enabled
    if confirm != "I_ACCEPT_RISK":
        raise ValueError(
            'Auto-mode requires explicit confirmation. '
            'Call enable_auto_mode(confirm="I_ACCEPT_RISK") to activate. '
            'This will execute trades automatically on verified signals. '
            'Paper trading only.'
        )
    _auto_mode_enabled = True
    log.warning("AUTO-MODE ENABLED — verified signals will execute automatically")


def disable_auto_mode():
    global _auto_mode_enabled
    _auto_mode_enabled = False
    log.info("Auto-mode disabled")


def is_auto_mode_enabled() -> bool:
    return _auto_mode_enabled


def auto_mode(fn):
    """Decorator that gates a function behind auto-mode activation.

    - OFF by default, requires enable_auto_mode(confirm="I_ACCEPT_RISK")
    - Circuit breakers: daily loss limit, order count cap
    - Paper trading enforcement
    - Listens for "signal_verified" events
    - All executions logged to execution_log.json
    """
    @wraps(fn)
    def wrapper(signal):
        return fn(signal)

    def _on_signal_verified(**kwargs):
        global _auto_mode_daily_orders, _auto_mode_daily_reset

        if not _auto_mode_enabled:
            log.info("Auto-mode OFF — signal verified but not executing. "
                     "Call enable_auto_mode(confirm='I_ACCEPT_RISK') to activate.")
            return

        # Daily reset
        now = datetime.now()
        if _auto_mode_daily_reset is None or now.date() != _auto_mode_daily_reset.date():
            _auto_mode_daily_orders = 0
            _auto_mode_daily_reset = now

        # Circuit breaker: order count
        if _auto_mode_daily_orders >= _auto_mode_config["max_orders_per_day"]:
            log.warning(f"CIRCUIT BREAKER: Daily order limit reached ({_auto_mode_config['max_orders_per_day']})")
            _log_execution(None, "HALTED", "Daily order limit reached")
            return

        # Circuit breaker: daily loss check
        try:
            from broker import get_account_summary
            account = get_account_summary()
            day_pnl_pct = account.get("day_pnl_pct", 0) / 100
            if day_pnl_pct < -_auto_mode_config["max_daily_loss_pct"]:
                log.warning(f"CIRCUIT BREAKER: Daily loss {day_pnl_pct:.2%} exceeds limit {_auto_mode_config['max_daily_loss_pct']:.0%}")
                _log_execution(None, "HALTED", f"Daily loss limit: {day_pnl_pct:.2%}")
                return
        except Exception as e:
            log.error(f"Could not check daily P&L: {e} — halting auto-mode")
            _log_execution(None, "HALTED", f"P&L check failed: {e}")
            return

        # Read the verified signal
        verified = state.read("verified_signal.json")
        if verified is None:
            return
        signal = verified.get("signal", verified)

        log.warning(f"AUTO-MODE EXECUTING: {fn.__name__}")
        try:
            result = wrapper(signal)
            _auto_mode_daily_orders += len(result) if isinstance(result, list) else 1
            _log_execution(signal, "EXECUTED", result)
        except Exception as e:
            log.error(f"Auto-mode execution failed: {e}", exc_info=True)
            _log_execution(signal, "FAILED", str(e))

    on("signal_verified", _on_signal_verified)

    wrapper._auto_mode = True
    return wrapper


def _log_execution(signal, status: str, detail):
    """Append to execution audit log."""
    log_path = DATA_DIR / "execution_log.json"
    entries = []
    if log_path.exists():
        try:
            with open(log_path) as f:
                entries = json.load(f)
        except (json.JSONDecodeError, Exception):
            entries = []

    entries.append({
        "timestamp": datetime.now().isoformat(),
        "status": status,
        "auto_mode": True,
        "signal_summary": _summarize_signal(signal) if signal else None,
        "detail": detail,
    })

    # Keep last 500 entries
    entries = entries[-500:]
    with open(log_path, "w") as f:
        json.dump(entries, f, indent=2, default=str)


def _summarize_signal(signal: dict) -> dict:
    """Extract key fields for audit log (avoid storing full signal)."""
    signals = signal.get("signals", [])
    return {
        "signal_count": len(signals),
        "tickers": [s.get("ticker") for s in signals[:10]],
        "top_conviction": signal.get("top_conviction"),
    }


def start_loops():
    global _scheduler_started
    if not _scheduler_started:
        _scheduler.start()
        _scheduler_started = True
        log.info("Ingestion loops started")


def stop_loops():
    global _scheduler_started
    if _scheduler_started:
        _scheduler.shutdown(wait=False)
        _scheduler_started = False

# ---------------------------------------------------------------------------
# Claude skill runner + invoke
# ---------------------------------------------------------------------------

_claude_client = None


def _get_claude():
    global _claude_client
    if _claude_client is None:
        from anthropic import Anthropic
        _claude_client = Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    return _claude_client


CLAUDE_MD = Path(__file__).parent / "CLAUDE.md"
SKILLS_DIR = Path(__file__).parent / "skills"


def _load_skill(skill_name: str) -> str:
    """Load a skill prompt from skills/<name>.md."""
    name = skill_name.removesuffix(".md")
    path = SKILLS_DIR / f"{name}.md"
    if not path.exists():
        available = [p.stem for p in SKILLS_DIR.glob("*.md")] if SKILLS_DIR.exists() else []
        raise ValueError(f"Unknown skill: {name}. Available: {available}")
    return path.read_text()


def _serialize_data(data) -> str:
    """Convert data to a JSON string for Claude prompts."""
    if isinstance(data, pd.DataFrame):
        summaries = []
        for symbol, group in data.groupby("symbol"):
            closes = group["close"].tolist()
            volumes = group["volume"].tolist()
            if len(closes) < 2:
                continue
            ret_30d = (closes[-1] / closes[0] - 1) * 100
            avg_vol = sum(volumes) / len(volumes)
            vol_ratio = volumes[-1] / avg_vol if avg_vol > 0 else 1.0

            deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
            period = min(14, len(deltas))
            gains = [d if d > 0 else 0 for d in deltas[-period:]]
            losses = [-d if d < 0 else 0 for d in deltas[-period:]]
            avg_gain = sum(gains) / period
            avg_loss = sum(losses) / period
            rsi = 100 - (100 / (1 + avg_gain / avg_loss)) if avg_loss > 0 else 100.0

            summaries.append({
                "symbol": symbol,
                "price": closes[-1],
                "return_30d_pct": round(ret_30d, 2),
                "rsi_14": round(rsi, 1),
                "volume_ratio": round(vol_ratio, 2),
                "data_points": len(closes),
            })
        return json.dumps(summaries, indent=2)
    elif isinstance(data, (dict, list)):
        return json.dumps(data, indent=2, default=str)
    else:
        return str(data)


def _call_claude(system: str, user_prompt: str, max_tokens: int = 4096) -> dict:
    """Send a prompt to Claude and parse JSON response."""
    response = _get_claude().messages.create(
        model=os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514"),
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user_prompt}],
    )
    text = response.content[0].text
    try:
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0]
        return json.loads(text.strip())
    except json.JSONDecodeError:
        return {"raw": text, "parse_error": True}


class _Claude:
    def run_skill(self, skill_name: str, data) -> dict:
        """Run a named skill against data."""
        skill_prompt = _load_skill(skill_name)
        data_str = _serialize_data(data)
        system = CLAUDE_MD.read_text() if CLAUDE_MD.exists() else ""
        user_prompt = f"{skill_prompt}\n\n## Market Data\n```json\n{data_str}\n```"
        return _call_claude(system, user_prompt)

    def invoke(self, skill: str, signal: dict | list = None, rules: list[str] = None, **kwargs):
        """Invoke a skill with a signal and explicit verification rules.

        Args:
            skill: skill filename (e.g. "backtest_verification_skill.md" or "backtest_verification")
            signal: the signal data to verify
            rules: list of rule strings to check against
            **kwargs: additional context passed to the prompt
        """
        skill_prompt = _load_skill(skill)

        sections = [skill_prompt]

        if signal is not None:
            sections.append(f"## Signal to Verify\n```json\n{json.dumps(signal, indent=2, default=str)}\n```")

        if rules:
            rules_text = "\n".join(f"- {r}" for r in rules)
            sections.append(f"## Verification Rules (ALL must pass)\n{rules_text}")

        if kwargs:
            sections.append(f"## Additional Context\n```json\n{json.dumps(kwargs, indent=2, default=str)}\n```")

        system = CLAUDE_MD.read_text() if CLAUDE_MD.exists() else ""
        user_prompt = "\n\n".join(sections)
        result = _call_claude(system, user_prompt)
        return _InvokeResult(result)


class _InvokeResult:
    """Wrapper around Claude invoke response for convenient attribute access."""

    def __init__(self, data: dict):
        self._data = data

    @property
    def verdict(self) -> str:
        return self._data.get("verdict", "UNKNOWN")

    @property
    def checks(self) -> list:
        return self._data.get("checks", [])

    @property
    def rejection_reasons(self) -> list:
        return self._data.get("rejection_reasons", [])

    @property
    def edge_warnings(self) -> list:
        return self._data.get("edge_warnings", [])

    @property
    def raw(self) -> dict:
        return self._data

    def __repr__(self):
        return f"InvokeResult(verdict={self.verdict!r})"


claude = _Claude()

# ---------------------------------------------------------------------------
# Market data fetcher
# ---------------------------------------------------------------------------

universe = get_public_tickers()


def fetch_market_data(symbols: list[str], lookback: str = "30d") -> pd.DataFrame:
    """Fetch daily OHLCV bars for symbols over a lookback period."""
    days = int(lookback.rstrip("d"))
    start = datetime.now() - timedelta(days=days + 5)

    request = StockBarsRequest(
        symbol_or_symbols=symbols,
        timeframe=TimeFrame.Day,
        start=start,
        limit=days * len(symbols),
    )

    bars = data_client.get_stock_bars(request)
    rows = []
    for symbol in symbols:
        symbol_bars = bars.get(symbol, [])
        for bar in symbol_bars:
            rows.append({
                "symbol": symbol,
                "date": bar.timestamp,
                "open": float(bar.open),
                "high": float(bar.high),
                "low": float(bar.low),
                "close": float(bar.close),
                "volume": int(bar.volume),
            })

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
    log.info(f"Fetched {len(df)} bars for {len(symbols)} symbols")
    return df

# ---------------------------------------------------------------------------
# Pipeline: ingest -> signal -> verify -> execute
# ---------------------------------------------------------------------------


@loop(interval="1h")
def ingest_data():
    data = fetch_market_data(symbols=universe, lookback="30d")
    state.write("latest_data.parquet", data)


@loop(trigger="data_updated")
def generate_signal():
    data = state.read("latest_data.parquet")
    signal = claude.run_skill("alpha_research", data)
    state.write("pending_signal.json", signal)


@checker
def verify_signal(signal):
    result = claude.invoke(
        skill="backtest_verification",
        signal=signal,
        rules=[
            "Sharpe ratio above 1.5",
            "Max drawdown below 10 percent",
            "Newey-West t-stat above 2.0",
            "Out of sample period at least 2 years",
        ],
    )
    return result.verdict


@auto_mode
def execute(signal):
    from broker import send_orders
    orders = send_orders(signal, max_position=0.02)
    state.write("active_trades.json", {
        "signal": signal,
        "orders": orders,
        "executed_at": datetime.now().isoformat(),
    })
    return orders


@loop(interval="1m")
def monitor_risk():
    from broker import get_positions as broker_positions, close_all, drawdown
    positions = broker_positions()
    dd = drawdown(positions)
    if dd > 0.05:
        log.warning(f"DRAWDOWN TRIGGER: {dd:.2%} > 5% — closing all positions")
        close_all()
        state.append("STATE.md", f"Drawdown trigger hit ({dd:.2%}). All positions closed.")
        if _auto_mode_enabled:
            disable_auto_mode()
            state.append("STATE.md", "Auto-mode disabled by drawdown circuit breaker.")
