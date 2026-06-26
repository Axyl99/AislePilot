"""
Seed the Alpaca paper trading portfolio at 1/3 SCALE.
$100K paper account mirrors $300K real deployment.
Percentages are identical — multiply by 3x for real capital.

Usage:
    python seed_portfolio.py --dry-run --tranche 1   # Preview
    python seed_portfolio.py --tranche 1             # Deploy core
    python seed_portfolio.py --tranche 2             # Deploy remaining
    python seed_portfolio.py --tranche 3             # Deploy final
    python seed_portfolio.py --verify                # Check vs targets
"""

import argparse
import time
import httpx

BASE = "http://localhost:8100"
SCALE = 1 / 3

TRANCHES = {
    1: {
        "name": "Core Conviction (40%)",
        "wait": "Deploy today",
        "positions": [
            {"ticker": "NVDA", "real": 34000, "paper": 11333, "pct": "17.0%", "pf": "inference", "note": "Vera Rubin + Groq. PEG 0.55"},
            {"ticker": "AMD",  "real": 14000, "paper": 4667,  "pct": "7.0%",  "pf": "inference", "note": "Helios H2 2026. Credible #2"},
            {"ticker": "AVGO", "real": 12000, "paper": 4000,  "pct": "6.0%",  "pf": "inference", "note": "Custom ASICs. PEG 0.58"},
            {"ticker": "TSM",  "real": 12000, "paper": 4000,  "pct": "6.0%",  "pf": "inference", "note": "Monopoly 2nm foundry"},
            {"ticker": "PLTR", "real": 21000, "paper": 7000,  "pct": "10.5%", "pf": "both",      "note": "$14K defense + $7K inference"},
            {"ticker": "CRWD", "real": 12000, "paper": 4000,  "pct": "6.0%",  "pf": "both",      "note": "$7K inference + $5K defense"},
            {"ticker": "LMT",  "real": 8000,  "paper": 2667,  "pct": "4.0%",  "pf": "defense",   "note": "$179B backlog. Dividend"},
            {"ticker": "RTX",  "real": 6000,  "paper": 2000,  "pct": "3.0%",  "pf": "defense",   "note": "$251B backlog. Patriot"},
        ],
    },
    2: {
        "name": "Remaining Core (30%)",
        "wait": "Deploy 1 week after Tranche 1",
        "positions": [
            {"ticker": "MRVL", "real": 8000,  "paper": 2667,  "pct": "4.0%",  "pf": "inference", "note": "Custom silicon + interconnect"},
            {"ticker": "VRT",  "real": 10000, "paper": 3333,  "pct": "5.0%",  "pf": "inference", "note": "Liquid cooling for inference DCs"},
            {"ticker": "VST",  "real": 8000,  "paper": 2667,  "pct": "4.0%",  "pf": "inference", "note": "Nuclear/gas power"},
            {"ticker": "CEG",  "real": 6000,  "paper": 2000,  "pct": "3.0%",  "pf": "inference", "note": "Largest US nuclear fleet"},
            {"ticker": "ANET", "real": 7000,  "paper": 2333,  "pct": "3.5%",  "pf": "inference", "note": "800G inference switches"},
            {"ticker": "AMAT", "real": 5000,  "paper": 1667,  "pct": "2.5%",  "pf": "inference", "note": "CoWoS packaging equipment"},
            {"ticker": "AVAV", "real": 10000, "paper": 3333,  "pct": "5.0%",  "pf": "defense",   "note": "Switchblade. Rev +151%"},
            {"ticker": "KTOS", "real": 8000,  "paper": 2667,  "pct": "4.0%",  "pf": "defense",   "note": "Valkyrie loyal wingman"},
            {"ticker": "NOC",  "real": 5000,  "paper": 1667,  "pct": "2.5%",  "pf": "defense",   "note": "B-21. Sentinel ICBM"},
        ],
    },
    3: {
        "name": "Final Positions (30%)",
        "wait": "Deploy 2 weeks after Tranche 1",
        "positions": [
            {"ticker": "BBAI", "real": 4000,  "paper": 1333,  "pct": "2.0%",  "pf": "defense",   "note": "VANE predictive analytics"},
            {"ticker": "LHX",  "real": 5000,  "paper": 1667,  "pct": "2.5%",  "pf": "defense",   "note": "TITAN + Shield AI investor"},
            {"ticker": "LDOS", "real": 4000,  "paper": 1333,  "pct": "2.0%",  "pf": "defense",   "note": "Autonomous ships"},
            {"ticker": "ITA",  "real": 5000,  "paper": 1667,  "pct": "2.5%",  "pf": "defense",   "note": "Defense ETF floor"},
        ],
    },
}

PRIVATE = [
    {"name": "Cerebras",  "real": 16000, "where": "Forge / EquityZen / Hiive"},
    {"name": "Lambda",    "real": 10000, "where": "Hiive / Forge (~$62/sh)"},
    {"name": "Positron",  "real": 8000,  "where": "AngelList / Fundrise"},
    {"name": "Etched",    "real": 5000,  "where": "YC / AngelList syndicates"},
    {"name": "Shield AI", "real": 8000,  "where": "Forge / EquityZen / Hiive"},
    {"name": "Anduril",   "real": 6000,  "where": "Forge / Hiive (limited)"},
    {"name": "Saronic",   "real": 4000,  "where": "Limited secondary"},
]


def api(method, path, body=None):
    try:
        if method == "GET":
            return httpx.get(f"{BASE}{path}", timeout=15).json()
        return httpx.post(f"{BASE}{path}", json=body, timeout=30).json()
    except Exception as e:
        return {"error": str(e)}


def deploy_tranche(num, dry_run=False):
    tr = TRANCHES.get(num)
    if not tr:
        print(f"❌ Invalid tranche: {num}"); return

    print(f"\n{'='*70}")
    print(f"  TRANCHE {num}: {tr['name']}")
    print(f"  {tr['wait']} | Scale: 1/3 (paper $100K = real $300K)")
    print(f"{'='*70}\n")

    health = api("GET", "/")
    if "error" in health:
        print("❌ Server not running. Start: python server.py"); return

    acct = api("GET", "/account")
    cash = acct.get("cash", 0)
    needed = sum(p["paper"] for p in tr["positions"])

    print(f"  Cash available:  ${cash:>10,.2f}")
    print(f"  Tranche cost:    ${needed:>10,.2f} paper (${needed/SCALE:>10,.0f} real)")
    print(f"  After deploy:    ${cash - needed:>10,.2f}\n")

    if cash < needed and not dry_run:
        print(f"  ⚠️ Short ${needed - cash:,.0f}. Continue? ", end="")
        if input("(y/n): ").lower() != "y": return

    current = {p["ticker"]: p for p in api("GET", "/positions")} if not isinstance(api("GET", "/positions"), dict) else {}

    print(f"  {'Ticker':<6} {'Paper':>7} {'Real':>7} {'%':>6} {'Portfolio':<10} {'Action'}")
    print(f"  {'─'*6} {'─'*7} {'─'*7} {'─'*6} {'─'*10} {'─'*35}")

    ok, fail = 0, 0
    for p in tr["positions"]:
        t = p["ticker"]

        if t in current:
            cv = current[t]["market_value"]
            print(f"  {t:<6} ${p['paper']:>6,} ${p['real']:>6,} {p['pct']:>6} {p['pf']:<10} ⏭️ SKIP (own ${cv:,.0f})")
            continue

        if dry_run:
            print(f"  {t:<6} ${p['paper']:>6,} ${p['real']:>6,} {p['pct']:>6} {p['pf']:<10} 🔵 DRY — {p['note'][:30]}")
            ok += 1
        else:
            print(f"  {t:<6} ${p['paper']:>6,} ${p['real']:>6,} {p['pct']:>6} {p['pf']:<10} 🟢 BUY — {p['note'][:30]}")
            r = api("POST", "/trade", {"ticker": t, "side": "buy", "amount": p["paper"]})
            if "error" in r:
                print(f"  {'':6} {'':>7} {'':>7} {'':>6} {'':10} ❌ {r['error']}")
                fail += 1
            else:
                print(f"  {'':6} {'':>7} {'':>7} {'':>6} {'':10} ✅ {r.get('status','')} [{r.get('order_id','')[:8]}]")
                ok += 1
            time.sleep(1)

    print(f"\n  Result: {ok} placed, {fail} failed")
    if not dry_run and num < 3:
        print(f"  📅 Next: wait ~1 week, then: python seed_portfolio.py --tranche {num+1}\n")


def verify():
    acct = api("GET", "/account")
    if "error" in acct:
        print("❌ Server not running."); return

    positions = api("GET", "/positions")
    if isinstance(positions, dict) and "error" in positions:
        positions = []
    current = {p["ticker"]: p for p in positions}

    print(f"\n{'='*75}")
    print(f"  PORTFOLIO VERIFICATION — 1/3 Scale (×3 = real)")
    print(f"{'='*75}\n")

    pv = acct.get("portfolio_value", 0)
    cash = acct.get("cash", 0)
    pnl = acct.get("day_pnl", 0)
    pnl_pct = acct.get("day_pnl_pct", 0)

    print(f"  Portfolio:  ${pv:>10,.2f} paper  →  ${pv/SCALE:>12,.2f} real")
    print(f"  Cash:       ${cash:>10,.2f} paper  →  ${cash/SCALE:>12,.2f} real")
    print(f"  Day P&L:    ${pnl:>+10,.2f} ({pnl_pct:+.2f}%)\n")

    # Combine all targets
    targets = {}
    for _, tr in TRANCHES.items():
        for p in tr["positions"]:
            t = p["ticker"]
            if t in targets:
                targets[t]["paper"] += p["paper"]
                targets[t]["real"] += p["real"]
            else:
                targets[t] = {"paper": p["paper"], "real": p["real"], "pct": p["pct"], "pf": p["pf"]}

    print(f"  {'Ticker':<6} {'Target':>7} {'Actual':>7} {'Drift':>7} {'D%':>6} {'P&L':>8} {'P&L%':>7} {'Status'}")
    print(f"  {'─'*6} {'─'*7} {'─'*7} {'─'*7} {'─'*6} {'─'*8} {'─'*7} {'─'*14}")

    deployed = 0
    missing = []
    for t in sorted(targets):
        tgt = targets[t]
        cur = current.get(t, {})
        cv = cur.get("market_value", 0)
        drift = cv - tgt["paper"]
        dpct = (drift / tgt["paper"] * 100) if tgt["paper"] > 0 else 0
        upnl = cur.get("unrealized_pnl", 0)
        upct = cur.get("unrealized_pnl_pct", 0)

        if cv == 0:
            st = "⬜ PENDING"
            missing.append(t)
        elif abs(dpct) > 10:
            st = "🟡 DRIFT"
            deployed += 1
        else:
            st = "✅ OK"
            deployed += 1

        print(f"  {t:<6} ${tgt['paper']:>6,} ${cv:>6,.0f} ${drift:>+6,.0f} {dpct:>+5.1f}% ${upnl:>+7,.0f} {upct:>+6.1f}% {st}")

    invested = sum(current.get(t, {}).get("market_value", 0) for t in targets)

    print(f"\n  {'─'*75}")
    print(f"  Deployed: {deployed}/{len(targets)} positions")
    print(f"  Invested: ${invested:>10,.2f} paper (${invested/SCALE:>10,.0f} real)")
    print(f"  Cash:     ${cash:>10,.2f} paper (${cash/SCALE:>10,.0f} real)")

    if missing:
        print(f"\n  ⬜ Pending: {', '.join(missing)}")
        for n, tr in TRANCHES.items():
            m = [p["ticker"] for p in tr["positions"] if p["ticker"] in missing]
            if m: print(f"     Tranche {n}: {', '.join(m)}")

    print(f"\n  {'='*75}")
    print(f"  PRIVATE POSITIONS (manual — not on Alpaca)")
    print(f"  {'─'*75}")
    for p in PRIVATE:
        print(f"  {p['name']:<12} ${p['real']:>7,}  via {p['where']}")
    pt = sum(p["real"] for p in PRIVATE)
    print(f"  {'TOTAL':<12} ${pt:>7,}")

    grand = invested / SCALE + cash / SCALE + pt
    print(f"\n  GRAND TOTAL: ${grand:>12,.2f} real (target: $300,000)")
    print(f"{'='*75}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed portfolio at 1/3 scale")
    parser.add_argument("--tranche", type=int, choices=[1, 2, 3])
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.verify:
        verify()
    elif args.tranche:
        deploy_tranche(args.tranche, args.dry_run)
    else:
        parser.print_help()
        print(f"\n  Scale: 1/3 (paper $100K = real $300K)")
        print(f"  Step 1: python seed_portfolio.py --dry-run --tranche 1")
        print(f"  Step 2: python seed_portfolio.py --tranche 1")
        print(f"  Step 3: python seed_portfolio.py --verify\n")
