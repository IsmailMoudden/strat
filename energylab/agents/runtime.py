"""Bind the desk tools to a context as SDK tool-runner tools (shared by the desk agents and the chat)."""
from __future__ import annotations

import json
from typing import Any

from energylab.agents import tools as D
from energylab.agents.signals import SignalSpec

STRUCTURE_HELP = ('JSON of a structure: {"name": str, "legs": [{"kind": "call"|"put"|"future", "contract": '
                  '"CLH27", "quantity": signed lots, "strike": number or null}]}. Contract = product (CL, BZ, HO, '
                  'RB, NG, TTF) + month letter (F G H J K M N Q U V X Z) + 2-digit year; use contracts listed by '
                  'forward_curve.')
SIGNAL_HELP = "JSON of a SignalSpec: " + json.dumps(SignalSpec.model_json_schema()["properties"], separators=(",", ":"))


def make_tools(ctx: D.DeskContext, *, eager: bool = False, include_briefs: bool = True,
               extra: list | None = None) -> list:
    from anthropic import beta_tool

    deco = beta_tool(eager_input_streaming=True) if eager else beta_tool

    @deco
    def market_overview() -> str:
        """Front prices, daily moves, curve shape (m1-m2, m1-m6, m1-m12) and front ATM vol proxy for every product."""
        return D.safe(D.market_overview, ctx)

    @deco
    def forward_curve(symbol: str) -> str:
        """Listed futures curve of one product: contracts, forwards, ATM vol proxies, option expiries.

        Args:
            symbol: CL, BZ, HO, RB, NG or TTF.
        """
        return D.safe(D.forward_curve, ctx, symbol)

    @deco
    def spread_monitor() -> str:
        """Cracks, regional and calendar spreads with 1y and seasonal z-scores, percentiles, realized vol and flags."""
        return D.safe(D.spread_monitor, ctx)

    @deco
    def vol_watch() -> str:
        """Realized vol by product and the validated debiased-OVX forecast of next-month WTI realized vol."""
        return D.safe(D.vol_watch, ctx)

    @deco
    def edge_board() -> str:
        """The platform's systematic signal board (carry, trend, seasonality, spreads) with costs and Holm p-values."""
        return D.safe(D.edge_board, ctx)

    @deco
    def product_models(symbol: str) -> str:
        """Distribution and dynamics fits for a product (GARCH, fat tails, jumps, curve model).

        Args:
            symbol: CL, BZ, HO, RB, NG or TTF.
        """
        return D.safe(D.product_models, ctx, symbol)

    @deco
    def cot_positioning(symbol: str) -> str:
        """CFTC managed-money net positioning, 1y rank and 4-week change.

        Args:
            symbol: CL, BZ, HO, RB or NG.
        """
        return D.safe(D.cot_positioning, ctx, symbol)

    @deco
    def news_headlines(query: str = "crude oil OR OPEC OR refinery OR diesel", days: int = 3) -> str:
        """Recent headlines from the lab's news feed.

        Args:
            query: Search query (OR-separated terms).
            days: Lookback in days (1-14).
        """
        return D.safe(D.news_headlines, ctx, query, max(1, min(days, 14)))

    @deco
    def lab_research() -> str:
        """The lab's research results: what was validated out of sample and what was rejected. Read before proposing."""
        return D.safe(D.lab_research, ctx)

    @deco
    def price_structure(structure_json: str) -> str:
        """Value an options/futures structure on today's market (premium, max P&L, breakevens, greeks, probability
        of profit) and show its payoff chart to the user.

        Args:
            structure_json: STRUCTURE_HELP
        """
        return D.safe(D.price_structure, ctx, structure_json)

    @deco
    def test_signal(spec_json: str) -> str:
        """Backtest a systematic rule from a fixed menu on roll-clean data with costs. Every test is registered and
        the p-value is Holm-corrected over all tests of this run; the returned verdict (survives / weak / reject)
        is final. Shows the equity curve to the user.

        Args:
            spec_json: SIGNAL_HELP
        """
        return D.safe(D.test_signal, ctx, spec_json)

    @deco
    def show_history(series: str, years: int = 3) -> str:
        """Show a price chart of a product front month (CL, BZ, HO, RB, NG, TTF) or a Monitor spread name.

        Args:
            series: Product symbol or spread name (e.g. crack_321, brent_wti, ho_rb).
            years: Years of history (1-20).
        """
        return D.safe(D.show_history, ctx, series, years)

    @deco
    def show_table(title: str, columns: list[str], rows: list[list[Any]]) -> str:
        """Show a table to the user (comparisons, signal lists, scenario summaries). Keep it short.

        Args:
            title: Table title.
            columns: Column headers.
            rows: Rows of cell values (strings or numbers), same length as columns.
        """
        return D.safe(D.show_table, ctx, title, columns, rows)

    tools = [market_overview, forward_curve, spread_monitor, vol_watch, edge_board, product_models, cot_positioning,
             news_headlines, lab_research, price_structure, test_signal, show_history, show_table]

    if include_briefs:
        @deco
        def latest_briefs() -> str:
            """The latest desk run: each analyst agent's headline, signals and tested strategies, and the desk summary."""
            return D.safe(D.latest_briefs, ctx)

        tools.append(latest_briefs)
    for t in tools:  # docstring placeholders -> real help text in the schema sent to the model
        _fill_help(t)
    return tools + list(extra or [])


def _fill_help(tool) -> None:
    try:
        props = tool.input_schema.get("properties", {})
    except AttributeError:
        return
    for p in props.values():
        d = p.get("description", "")
        if d == "STRUCTURE_HELP":
            p["description"] = STRUCTURE_HELP
        elif d == "SIGNAL_HELP":
            p["description"] = SIGNAL_HELP
