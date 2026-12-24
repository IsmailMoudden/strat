"""Claude-powered trade parsing and analysis.

- `parse_trade(text, snapshot)`: free text -> validated `Trade` (structured outputs).
- `analyze(session, question)`: an analyst loop (SDK tool runner) that calls the lab tools (pricing, scenarios,
  vol surface, backtest, monitor, news, COT) and writes a markdown research note.

Credentials: the Anthropic client resolves `ANTHROPIC_API_KEY` or an `ant auth login` profile.
Model: `ENERGYLAB_MODEL` (default claude-opus-5-6), effort `ENERGYLAB_EFFORT` (default high).
"""
from __future__ import annotations

import datetime as dt
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from energylab.ai import tools as T
from energylab.instruments import Leg, MarketSnapshot, Trade

log = logging.getLogger(__name__)

MODEL = os.environ.get("ENERGYLAB_MODEL", "claude-opus-5-6")
EFFORT = os.environ.get("ENERGYLAB_EFFORT", "high")
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def get_client():
    """Anthropic client, or a clear RuntimeError explaining how to sign in."""
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("Install the AI extra: pip install -e '.[ai]'") from e
    return anthropic.Anthropic()


# ---------------------------------------------------------------- parsing


class ParsedLeg(BaseModel):
    kind: Literal["future", "call", "put"]
    contract: str = Field(description="Futures contract code from the provided list, e.g. CLH27")
    quantity: float = Field(description="Signed lots: positive = long/buy, negative = short/sell")
    strike: float | None = Field(description="Option strike in quote units; null for futures")
    entry_price: float | None = Field(description="Traded price if the user gave one, else null")
    vol: float | None = Field(description="Implied vol as a decimal if the user gave one, else null")


class ParsedTrade(BaseModel):
    name: str = Field(description="Short conventional name, e.g. 'CL H27 75/80 call spread'")
    legs: list[ParsedLeg]
    thesis: str | None = Field(description="The user's view/rationale if stated, else null")
    assumptions: list[str] = Field(description="Every interpretation you made (month, size, side, strikes)")
    clarifications_needed: list[str] = Field(description="Blocking ambiguities; empty if the trade is clear")


def _contracts_table(snap: MarketSnapshot) -> str:
    rows = []
    for code, F in sorted(snap.forwards.items()):
        try:
            leg = Leg(kind="call", contract=code, quantity=1, strike=F)
            fut = Leg(kind="future", contract=code, quantity=1)
            vol = snap.atm_vols.get(code)
            rows.append(f"{code}\tF={F:.4g}\toption_expiry={leg.expiry}\tfuture_expiry={fut.expiry}"
                        + (f"\tatm_vol={vol:.1%}" if vol else ""))
        except ValueError:
            continue
    return "\n".join(rows)


PARSE_SYSTEM = """You convert an energy trader's free-text trade idea into a precise list of legs on listed futures
and options on futures. Use ONLY contract codes from the provided table (code = product + month letter + 2-digit
year; F G H J K M N Q U V X Z = Jan..Dec). Products: CL WTI, BZ Brent, HO ULSD (USD/gal), RB RBOB (USD/gal),
NG Henry Hub (USD/MMBtu), TTF (EUR/MWh).
Rules: quantity is signed lots (default 1 lot per leg when unspecified; ratios such as 1x2 scale the legs).
"buy/long" = positive, "sell/short/write" = negative. A month name without a year means the nearest listed contract
with that delivery month. "Front"/unspecified month means the first contract whose option has not expired.
Gasoline/diesel strikes given in cents mean USD/gal /100. Do not invent prices: leave entry_price/vol null unless given.
Spreads: a crack or inter-commodity spread is expressed as futures legs in each product. Record every
interpretation in `assumptions`; only put real blockers in `clarifications_needed`."""


def parse_trade(text: str, snapshot: MarketSnapshot, client=None) -> tuple[Trade, ParsedTrade]:
    """Parse free text into a validated Trade. Raises ValueError with the model's clarifications if blocked."""
    client = client or get_client()
    msg = (f"Today: {snapshot.asof}\nAvailable contracts:\n{_contracts_table(snapshot)}\n\n"
           f"Trade idea:\n{text}")
    resp = client.beta.messages.parse(
        model=MODEL,
        max_tokens=4000,
        system=PARSE_SYSTEM,
        messages=[{"role": "user", "content": msg}],
        output_format=ParsedTrade,
        output_config={"effort": "medium"},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    if resp.stop_reason not in ("end_turn", "stop_sequence") or resp.parsed_output is None:
        raise RuntimeError(f"trade parsing failed (stop_reason={resp.stop_reason})")
    parsed: ParsedTrade = resp.parsed_output
    if parsed.clarifications_needed and not parsed.legs:
        raise ValueError("Clarification needed: " + "; ".join(parsed.clarifications_needed))
    trade = Trade(name=parsed.name, thesis=parsed.thesis,
                  legs=[Leg(**leg.model_dump()) for leg in parsed.legs])
    return trade, parsed


# ---------------------------------------------------------------- analysis

ANALYST_SYSTEM = """You are a senior energy options strategist reviewing a trade idea for a paper-trading desk.
You have tools over a research lab: valuation and greeks, scenario grids, the vol smile/skew, market context
(curve, realized vol, COT), a model-priced historical backtest, statistical flags on cracks/spreads, and news.

Work like a desk strategist: call trade_analytics first, then gather what the trade actually depends on (vol
surface for option legs, scenarios across spot/vol/time, market context, backtest, flags and news when relevant).
Use evaluate_variant to test one or two concrete alternatives (different strikes, tenor, ratio, adding a wing)
when that would improve the risk/reward. Be quantitative and specific; quote numbers from the tools with units.

Be honest about data: data is free and delayed; the vol surface may be a realized-vol or ETF proxy, not
exchange option quotes; the backtest is model-priced on the continuous front month, not executable fills. Say
plainly when evidence is weak. This is research, not investment advice; do not tell anyone to trade.

Write the final answer in {language} as a markdown note with these sections:
1. **Structure**: legs, net premium, what the payoff looks like (shape, breakevens, max gain/loss)
2. **Greeks & risks**: delta/gamma/vega/theta/vanna/volga/charm in $ and what they mean for this trade
3. **Vol view**: ATM vs realized, skew/smile and where the strikes sit on it, term structure
4. **Scenarios**: key cells of the spot x vol x time grid
5. **Backtest**: what the historical replay shows (stats, worst periods), and its limits
6. **Market context**: curve, positioning, flags, news that matter
7. **Verdict & variants**: strengths, weaknesses, conditions that would invalidate the thesis, better variants"""


@dataclass
class AnalysisResult:
    report: str
    tool_calls: list[dict] = field(default_factory=list)
    model: str = MODEL
    stop_reason: str | None = None
    usage: dict = field(default_factory=dict)


def build_tools(session: T.LabSession) -> list:
    """Wrap the lab tools as SDK `beta_tool`s bound to `session`."""
    from anthropic import beta_tool

    @beta_tool
    def trade_analytics() -> str:
        """Value the trade: leg table (forward, strike, T, vol, price, money greeks) and summary (net premium,
        max profit/loss, breakevens, probability of profit)."""
        return T.safe_call(T.trade_analytics, session)

    @beta_tool
    def evaluate_variant(trade_json: str) -> str:
        """Evaluate an alternative structure on the same market and return its summary.

        Args:
            trade_json: JSON of a Trade: {"name": str, "legs": [{"kind": "call"|"put"|"future", "contract": "CLH27",
                "quantity": signed lots, "strike": number or null}]}.
        """
        return T.safe_call(T.evaluate_variant, session, trade_json)

    @beta_tool
    def scenarios(vol_shift_points: float = 0.0, days_forward: int = 0) -> str:
        """P&L in USD across futures moves of -30%..+30%, at the current vol/date and at a shifted vol/date.

        Args:
            vol_shift_points: Parallel implied-vol shift in vol points (e.g. -5 or 10).
            days_forward: Calendar days to roll forward (theta / expiry effects).
        """
        return T.safe_call(T.scenarios, session, vol_shift_points, days_forward)

    @beta_tool
    def vol_surface(contract: str = "") -> str:
        """Vol smile and skew metrics (ATM, 25d/10d risk reversal and butterfly) and the surface's source.

        Args:
            contract: Contract code such as CLH27; empty for the trade's first leg.
        """
        return T.safe_call(T.vol_surface, session, contract or None)

    @beta_tool
    def market_context(symbol: str = "") -> str:
        """Curve shape, recent returns, realized vols, 1y range and CFTC managed-money positioning.

        Args:
            symbol: Product symbol (CL, BZ, HO, RB, NG, TTF); empty for the trade's first product.
        """
        return T.safe_call(T.market_context, session, symbol or None)

    @beta_tool
    def backtest(years: int = 10, hold_days: int = 0, iv_rv_ratio: float = 1.1) -> str:
        """Model-priced historical replay of this structure entered monthly on the front-month series.

        Args:
            years: Lookback in years.
            hold_days: Exit after this many calendar days; 0 = hold to first expiry.
            iv_rv_ratio: Implied/realized vol ratio used to price options historically.
        """
        return T.safe_call(T.backtest, session, years, hold_days, iv_rv_ratio)

    @beta_tool
    def monitor_flags() -> str:
        """Latest crack/spread levels and statistical flags (z-scores, seasonality, vol regime, outliers)."""
        return T.safe_call(T.monitor_flags, session)

    @beta_tool
    def news(query: str = "", days: int = 7) -> str:
        """Recent energy news headlines.

        Args:
            query: Search query; empty for the trade's products.
            days: Lookback in days.
        """
        return T.safe_call(T.news, session, query or None, days)

    return [trade_analytics, evaluate_variant, scenarios, vol_surface, market_context, backtest,
            monitor_flags, news]


def analyze(session: T.LabSession, question: str | None = None, language: str = "English",
            client=None, on_message: Callable | None = None, max_iterations: int = 14) -> AnalysisResult:
    """Run the analyst loop and return the markdown report plus a trace of tool calls."""
    client = client or get_client()
    prompt = (f"Analyse this trade as of {session.snapshot.asof}:\n{session.trade.describe()}\n"
              f"Thesis: {session.trade.thesis or 'not stated'}\n"
              + (f"\nSpecific question: {question}\n" if question else ""))
    runner = client.beta.messages.tool_runner(
        model=MODEL,
        max_tokens=16000,
        system=ANALYST_SYSTEM.format(language=language),
        tools=build_tools(session),
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": EFFORT},
        max_iterations=max_iterations,
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    calls: list[dict] = []
    last = None
    for message in runner:
        last = message
        for block in message.content:
            if getattr(block, "type", None) == "tool_use":
                calls.append({"name": block.name, "input": block.input})
        if on_message:
            on_message(message)
    if last is None:
        raise RuntimeError("no response from the model")
    text = "\n".join(b.text for b in last.content if getattr(b, "type", None) == "text").strip()
    if last.stop_reason == "refusal":
        text = text or "The model declined this request."
    usage = getattr(last, "usage", None)
    return AnalysisResult(report=text, tool_calls=calls, model=getattr(last, "model", MODEL),
                          stop_reason=last.stop_reason,
                          usage=usage.model_dump() if hasattr(usage, "model_dump") else {})


def today() -> dt.date:
    return dt.date.today()
