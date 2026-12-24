"""MCP server exposing the lab to any MCP client (Claude Code, Claude Desktop, ...).

Run:  energylab mcp      (stdio)
Register in Claude Code:  claude mcp add energylab -- /path/to/.venv/bin/energylab mcp
"""
from __future__ import annotations

import functools

from energylab.ai import tools as T
from energylab.instruments import Trade


@functools.lru_cache(maxsize=16)
def _session(trade_json: str) -> T.LabSession:
    return T.LabSession.build(Trade.model_validate_json(trade_json))


TRADE_DOC = ('trade_json: JSON Trade, e.g. {"name": "CL call spread", "legs": [{"kind": "call", "contract": "CLH27", '
             '"quantity": 1, "strike": 80}, {"kind": "call", "contract": "CLH27", "quantity": -1, "strike": 85}]}')


def build_server():
    try:  # mcp >= 2
        from mcp.server.mcpserver import MCPServer as Server
    except ImportError:  # mcp 1.x
        from mcp.server.fastmcp import FastMCP as Server

    mcp = Server("energylab", instructions="Energy futures/options research lab: valuation, greeks, scenarios, "
                 "vol smile, model-priced backtests, spread monitor, news. Research only.")

    @mcp.tool()
    def market_snapshot(symbols: str = "CL,BZ,HO,RB,NG") -> str:
        """Forward curves and proxy ATM vols for comma-separated product symbols."""
        from energylab.data.snapshot import market_snapshot as ms

        snap = ms([s.strip().upper() for s in symbols.split(",") if s.strip()])
        return T.to_json(snap.model_dump())

    @mcp.tool(description="""Valuation, money greeks, breakevens and max P&L of a trade.\n""" + TRADE_DOC)
    def trade_analytics(trade_json: str) -> str:
        """Valuation, money greeks, breakevens and max P&L of a trade. """
        return T.safe_call(T.trade_analytics, _session(trade_json))

    @mcp.tool(description="""P&L grid over futures moves for a vol shift (points) and a time roll (days).\n""" + TRADE_DOC)
    def scenarios(trade_json: str, vol_shift_points: float = 0.0, days_forward: int = 0) -> str:
        """P&L grid over futures moves for a vol shift (points) and a time roll (days)."""
        return T.safe_call(T.scenarios, _session(trade_json), vol_shift_points, days_forward)

    @mcp.tool(description="""Smile and skew metrics for a contract of the trade.\n""" + TRADE_DOC)
    def vol_surface(trade_json: str, contract: str = "") -> str:
        """Smile and skew metrics for a contract of the trade."""
        return T.safe_call(T.vol_surface, _session(trade_json), contract or None)

    @mcp.tool(description="""Model-priced monthly replay of the structure on front-month history.\n""" + TRADE_DOC)
    def backtest(trade_json: str, years: int = 10, hold_days: int = 0, iv_rv_ratio: float = 1.1) -> str:
        """Model-priced monthly replay of the structure on front-month history."""
        return T.safe_call(T.backtest, _session(trade_json), years, hold_days, iv_rv_ratio)

    @mcp.tool(description="""Curve, returns, realized vol, COT positioning.\n""" + TRADE_DOC)
    def market_context(trade_json: str, symbol: str = "") -> str:
        """Curve, returns, realized vol, COT positioning."""
        return T.safe_call(T.market_context, _session(trade_json), symbol or None)

    @mcp.tool(description="""Statistical flags on cracks and spreads.\n""" + TRADE_DOC)
    def monitor_flags(trade_json: str) -> str:
        """Statistical flags on cracks and spreads."""
        return T.safe_call(T.monitor_flags, _session(trade_json))

    @mcp.tool(description="""Recent energy headlines.\n""" + TRADE_DOC)
    def news(trade_json: str, query: str = "", days: int = 7) -> str:
        """Recent energy headlines."""
        return T.safe_call(T.news, _session(trade_json), query or None, days)

    return mcp


def main() -> None:
    build_server().run()


if __name__ == "__main__":
    main()
