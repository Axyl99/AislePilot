"""Notification system for trade signals and portfolio alerts."""

import os
import json
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

import httpx
from dotenv import load_dotenv

load_dotenv()


def send_slack(message: str, blocks: list = None) -> bool:
    webhook_url = os.getenv("SLACK_WEBHOOK_URL")
    if not webhook_url:
        print(f"[SLACK DISABLED] {message[:100]}...")
        return False

    payload = {"text": message}
    if blocks:
        payload["blocks"] = blocks

    try:
        r = httpx.post(webhook_url, json=payload, timeout=10)
        return r.status_code == 200
    except Exception as e:
        print(f"[SLACK ERROR] {e}")
        return False


def send_email(subject: str, body: str) -> bool:
    host = os.getenv("SMTP_HOST")
    user = os.getenv("SMTP_USER")
    passwd = os.getenv("SMTP_PASS")
    to_addr = os.getenv("NOTIFY_EMAIL")

    if not all([host, user, passwd, to_addr]):
        print(f"[EMAIL DISABLED] {subject}")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to_addr
    msg.attach(MIMEText(body, "plain"))

    try:
        with smtplib.SMTP(host, 587) as server:
            server.starttls()
            server.login(user, passwd)
            server.sendmail(user, to_addr, msg.as_string())
        return True
    except Exception as e:
        print(f"[EMAIL ERROR] {e}")
        return False


def format_analysis_notification(analysis: dict) -> tuple[str, str]:
    """Format Claude's analysis into Slack message and email body."""
    date = analysis.get("date", datetime.now().strftime("%Y-%m-%d"))
    signals = analysis.get("signals", [])
    alerts = analysis.get("alerts", [])
    trades = analysis.get("recommended_trades", [])
    macro = analysis.get("macro_environment", {})

    # Slack message (concise)
    slack_lines = [
        f"📊 *Portfolio Analysis — {date}*",
        f"Sentiment: {macro.get('sentiment', 'unknown')} | Oil: ${macro.get('oil_wti', '?')} | VIX: {macro.get('vix', '?')}",
    ]

    if trades:
        slack_lines.append(f"\n🔔 *{len(trades)} Trade Recommendation(s):*")
        for t in trades:
            emoji = "🟢" if t.get("action") in ("BUY", "ADD") else "🔴" if t.get("action") in ("SELL", "TRIM") else "🟡"
            slack_lines.append(f"  {emoji} {t.get('action')} {t.get('ticker')} — {t.get('reasoning', '')[:80]}")

    if alerts:
        slack_lines.append(f"\n⚠️ *Alerts:*")
        for a in alerts:
            slack_lines.append(f"  • {a}")

    # Count signals by type
    holds = sum(1 for s in signals if s.get("signal") == "HOLD")
    buys = sum(1 for s in signals if s.get("signal") in ("BUY", "ADD"))
    sells = sum(1 for s in signals if s.get("signal") in ("SELL", "TRIM"))
    slack_lines.append(f"\nSignals: {holds} HOLD | {buys} BUY/ADD | {sells} SELL/TRIM")

    slack_msg = "\n".join(slack_lines)

    # Email body (detailed)
    email_lines = [
        f"INFERENCE & DEFENSE PORTFOLIO ANALYSIS — {date}",
        "=" * 60,
        f"\nMacro: {json.dumps(macro, indent=2)}",
        f"\n{'=' * 60}",
        f"\nSIGNALS ({len(signals)} positions analyzed):",
    ]

    for s in signals:
        conf = s.get("confidence", 0)
        emoji = "✅" if conf > 0.7 else "⚠️" if conf > 0.4 else "❌"
        email_lines.append(f"\n  {emoji} {s.get('ticker')} — {s.get('signal')} (confidence: {conf:.0%})")
        email_lines.append(f"     {s.get('reasoning', 'No reasoning provided')}")
        tech = s.get("technicals", {})
        if tech:
            email_lines.append(f"     RSI: {tech.get('rsi')} | vs 50DMA: {tech.get('vs_50dma')} | Vol: {tech.get('volume_signal')}")

    if trades:
        email_lines.append(f"\n{'=' * 60}")
        email_lines.append(f"\nRECOMMENDED TRADES ({len(trades)}):")
        for t in trades:
            email_lines.append(f"\n  >>> {t.get('action')} {t.get('ticker')} — {t.get('quantity_or_amount')}")
            email_lines.append(f"      Order: {t.get('order_type')} | Urgency: {t.get('urgency')}")
            email_lines.append(f"      Reason: {t.get('reasoning')}")
            email_lines.append(f"      Risk: {t.get('risk_note')}")

    if alerts:
        email_lines.append(f"\n{'=' * 60}")
        email_lines.append("\nALERTS:")
        for a in alerts:
            email_lines.append(f"  ⚠️ {a}")

    email_lines.append(f"\n{'=' * 60}")
    email_lines.append("\nDISCLAIMER: Not financial advice. All trades require manual approval.")

    email_body = "\n".join(email_lines)
    return slack_msg, email_body


def notify(analysis: dict):
    """Send analysis via all configured channels."""
    slack_msg, email_body = format_analysis_notification(analysis)

    # Always print to console
    print(email_body)

    # Send to Slack if configured
    send_slack(slack_msg)

    # Send email if configured
    date = analysis.get("date", datetime.now().strftime("%Y-%m-%d"))
    trades = analysis.get("recommended_trades", [])
    subject = f"Portfolio Analysis {date}"
    if trades:
        subject += f" — {len(trades)} TRADE(S) RECOMMENDED"
    send_email(subject, email_body)
