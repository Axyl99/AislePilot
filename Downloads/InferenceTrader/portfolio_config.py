"""Portfolio target allocations and thesis configuration."""

from pydantic import BaseModel

class Position(BaseModel):
    ticker: str
    name: str
    portfolio: str  # "inference" | "defense"
    tier: str
    target_alloc: float  # dollar amount
    target_pct: float
    status: str  # "public" | "private" | "cash"
    notes: str = ""

INFERENCE_BUDGET = 200_000
DEFENSE_BUDGET = 100_000

INFERENCE_POSITIONS: list[Position] = [
    Position(ticker="NVDA", name="NVIDIA", portfolio="inference", tier="silicon", target_alloc=34000, target_pct=0.17, status="public", notes="Core conviction. Vera Rubin + Groq. PEG 0.55"),
    Position(ticker="AMD", name="AMD", portfolio="inference", tier="silicon", target_alloc=14000, target_pct=0.07, status="public", notes="Helios H2 2026. Credible #2"),
    Position(ticker="AVGO", name="Broadcom", portfolio="inference", tier="silicon", target_alloc=12000, target_pct=0.06, status="public", notes="Custom ASICs for hyperscalers. PEG 0.58"),
    Position(ticker="MRVL", name="Marvell", portfolio="inference", tier="silicon", target_alloc=8000, target_pct=0.04, status="public", notes="Custom AI silicon + interconnect"),
    Position(ticker="TSM", name="TSMC", portfolio="inference", tier="foundry", target_alloc=12000, target_pct=0.06, status="public", notes="Monopoly foundry. Taiwan geo risk"),
    Position(ticker="AMAT", name="Applied Materials", portfolio="inference", tier="foundry", target_alloc=5000, target_pct=0.025, status="public", notes="Picks and shovels. CoWoS bottleneck"),
    Position(ticker="VRT", name="Vertiv", portfolio="inference", tier="infrastructure", target_alloc=10000, target_pct=0.05, status="public", notes="Liquid cooling + power distribution"),
    Position(ticker="VST", name="Vistra Energy", portfolio="inference", tier="infrastructure", target_alloc=8000, target_pct=0.04, status="public", notes="Nuclear + gas for AI factories"),
    Position(ticker="CEG", name="Constellation Energy", portfolio="inference", tier="infrastructure", target_alloc=6000, target_pct=0.03, status="public", notes="Largest US nuclear fleet. MSFT PPA"),
    Position(ticker="ANET", name="Arista Networks", portfolio="inference", tier="infrastructure", target_alloc=7000, target_pct=0.035, status="public", notes="800G switches for inference clusters"),
    Position(ticker="CRWD", name="CrowdStrike", portfolio="inference", tier="software", target_alloc=7000, target_pct=0.035, status="public", notes="Inference endpoint security"),
    Position(ticker="PLTR", name="Palantir", portfolio="inference", tier="software", target_alloc=7000, target_pct=0.035, status="public", notes="Inference-to-action platform"),
    Position(ticker="CBRS", name="Cerebras", portfolio="inference", tier="private", target_alloc=16000, target_pct=0.08, status="private", notes="Pre-IPO Q2 2026. $23B val. OpenAI $10B deal"),
    Position(ticker="LMDA", name="Lambda Labs", portfolio="inference", tier="private", target_alloc=10000, target_pct=0.05, status="private", notes="Pre-IPO H2 2026. $520M rev. DFW data centers"),
    Position(ticker="PSTN", name="Positron AI", portfolio="inference", tier="private", target_alloc=8000, target_pct=0.04, status="private", notes="4x tok/watt vs H100. Series B"),
    Position(ticker="ETCH", name="Etched", portfolio="inference", tier="private", target_alloc=5000, target_pct=0.025, status="private", notes="Transformer ASIC. Series A"),
]

DEFENSE_POSITIONS: list[Position] = [
    Position(ticker="PLTR", name="Palantir", portfolio="defense", tier="ai_decision", target_alloc=14000, target_pct=0.14, status="public", notes="Pentagon AI OS. AIP + TITAN"),
    Position(ticker="BBAI", name="BigBear.ai", portfolio="defense", tier="ai_decision", target_alloc=4000, target_pct=0.04, status="public", notes="VANE predictive analytics. Micro-cap"),
    Position(ticker="AVAV", name="AeroVironment", portfolio="defense", tier="autonomous_air", target_alloc=10000, target_pct=0.10, status="public", notes="Switchblade. Rev +151% YoY"),
    Position(ticker="KTOS", name="Kratos", portfolio="defense", tier="autonomous_air", target_alloc=8000, target_pct=0.08, status="public", notes="Valkyrie loyal wingman. +196% in 2025"),
    Position(ticker="SHIELD", name="Shield AI", portfolio="defense", tier="autonomous_air", target_alloc=8000, target_pct=0.08, status="private", notes="Hivemind AI pilot. CCA program. $12B val"),
    Position(ticker="ANDURIL", name="Anduril", portfolio="defense", tier="autonomous_air", target_alloc=6000, target_pct=0.06, status="private", notes="Lattice OS. $60B val. IPO 2026"),
    Position(ticker="LMT", name="Lockheed Martin", portfolio="defense", tier="primes", target_alloc=8000, target_pct=0.08, status="public", notes="$179B backlog. F-35. Autonomous Black Hawk"),
    Position(ticker="RTX", name="RTX Corp", portfolio="defense", tier="primes", target_alloc=6000, target_pct=0.06, status="public", notes="$251B backlog. Patriot. AMRAAM"),
    Position(ticker="NOC", name="Northrop Grumman", portfolio="defense", tier="primes", target_alloc=5000, target_pct=0.05, status="public", notes="B-21. Sentinel. Golden Dome"),
    Position(ticker="CRWD", name="CrowdStrike", portfolio="defense", tier="cyber", target_alloc=5000, target_pct=0.05, status="public", notes="Autonomous system cyber defense"),
    Position(ticker="LHX", name="L3Harris", portfolio="defense", tier="cyber", target_alloc=5000, target_pct=0.05, status="public", notes="TITAN. Shield AI investor. $34B backlog"),
    Position(ticker="SARONIC", name="Saronic", portfolio="defense", tier="maritime", target_alloc=4000, target_pct=0.04, status="private", notes="Autonomous warships. $4B val"),
    Position(ticker="LDOS", name="Leidos", portfolio="defense", tier="maritime", target_alloc=4000, target_pct=0.04, status="public", notes="Autonomous ships. Classified intel"),
    Position(ticker="ITA", name="iShares Defense ETF", portfolio="defense", tier="etf", target_alloc=5000, target_pct=0.05, status="public", notes="Broad defense diversification"),
]

def get_public_tickers(portfolio: str = "all") -> list[str]:
    positions = []
    if portfolio in ("all", "inference"):
        positions.extend([p for p in INFERENCE_POSITIONS if p.status == "public"])
    if portfolio in ("all", "defense"):
        positions.extend([p for p in DEFENSE_POSITIONS if p.status == "public"])
    seen = set()
    return [p.ticker for p in positions if p.ticker not in seen and not seen.add(p.ticker)]

def get_all_positions() -> list[Position]:
    return INFERENCE_POSITIONS + DEFENSE_POSITIONS

REJECTED_TICKERS = {"GROQ", "SMBA", "GFS", "DMAT", "LCID"}
