"""Offline tests of the AI layer: tools on a synthetic session, parser and analyst with a fake client."""
import datetime as dt
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from energylab.ai import analyst, tools
from energylab.instruments import Leg, MarketSnapshot, Trade

ASOF = dt.date(2026, 12, 24)


@pytest.fixture
def session():
    snap = MarketSnapshot(asof=ASOF, forwards={"CLH27": 80.0, "CLJ27": 79.5, "CLK27": 79.0},
                          atm_vols={"CLH27": 0.32, "CLJ27": 0.31, "CLK27": 0.30}, source="test")
    trade = Trade(name="CL call spread", legs=[Leg(kind="call", contract="CLH27", quantity=1, strike=80),
                                              Leg(kind="call", contract="CLH27", quantity=-1, strike=90)])
    s = tools.LabSession.build(trade, snap)
    idx = pd.bdate_range("2014-01-01", "2026-12-23")
    rng = np.random.default_rng(0)
    s.history["CL"] = pd.Series(70 * np.exp(np.cumsum(rng.normal(0, 0.02, len(idx)))), index=idx, name="close")
    return s


def test_tools_return_json(session):
    for fn, args in [(tools.trade_analytics, ()), (tools.scenarios, (5.0, 10)), (tools.vol_surface, ("CLH27",)),
                     (tools.backtest, (5, 0, 1.1))]:
        out = json.loads(tools.safe_call(fn, session, *args))
        assert "error" not in out, (fn.__name__, out)
    summ = json.loads(tools.trade_analytics(session))["summary"]
    assert summ["max_profit"] == pytest.approx(10_000 - summ["net_premium"], rel=1e-6)
    assert summ["max_loss"] == pytest.approx(-summ["net_premium"], rel=1e-6)


def test_evaluate_variant_and_errors(session):
    v = Trade(name="v", legs=[Leg(kind="call", contract="CLJ27", quantity=1, strike=85)]).model_dump_json()
    assert "summary" in json.loads(tools.evaluate_variant(session, v))
    bad = Trade(name="v", legs=[Leg(kind="call", contract="CLZ29", quantity=1, strike=85)]).model_dump_json()
    assert "error" in json.loads(tools.evaluate_variant(session, bad))
    assert "error" in json.loads(tools.safe_call(tools.evaluate_variant, session, "{not json"))


def test_tool_schemas_build(session):
    built = analyst.build_tools(session)
    names = {t.name for t in built}
    assert {"trade_analytics", "backtest", "scenarios", "vol_surface"} <= names
    for t in built:
        assert t.to_dict()["input_schema"]["type"] == "object"


class FakeMessages:
    def __init__(self, parsed=None, run=None):
        self._parsed, self._run, self.kwargs = parsed, run, {}

    def parse(self, **kw):
        self.kwargs = kw
        return SimpleNamespace(stop_reason="end_turn", parsed_output=self._parsed)

    def tool_runner(self, **kw):
        self.kwargs = kw
        tools_by_name = {t.name: t for t in kw["tools"]}
        tools_by_name["trade_analytics"].call({})  # the runner would execute it
        return iter(self._run)


def fake_client(messages):
    return SimpleNamespace(beta=SimpleNamespace(messages=messages))


def test_parse_trade_with_fake_client(session):
    parsed = analyst.ParsedTrade(name="CL H27 80/90 cs", thesis=None, assumptions=["March = H27"],
                                 clarifications_needed=[],
                                 legs=[analyst.ParsedLeg(kind="call", contract="clh27", quantity=1, strike=80,
                                                         entry_price=None, vol=None)])
    fm = FakeMessages(parsed=parsed)
    trade, p = analyst.parse_trade("buy CL march 80 call", session.snapshot, client=fake_client(fm))
    assert trade.legs[0].contract == "CLH27"
    assert "CLH27" in fm.kwargs["messages"][0]["content"] and fm.kwargs["fallbacks"] == "default"


def test_analyze_with_fake_client(session):
    tool_msg = SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="trade_analytics", input={})],
                               stop_reason="tool_use", model="m", usage=None)
    final = SimpleNamespace(content=[SimpleNamespace(type="text", text="## Verdict\nok")], stop_reason="end_turn",
                            model="m", usage=None)
    fm = FakeMessages(run=[tool_msg, final])
    res = analyst.analyze(session, "q?", language="Français", client=fake_client(fm))
    assert res.report.startswith("## Verdict") and res.tool_calls[0]["name"] == "trade_analytics"
    assert "Français" in fm.kwargs["system"] and fm.kwargs["output_config"]["effort"] == analyst.EFFORT
    assert "valuation" in session.artefacts


def test_mcp_server_registers_tools():
    import asyncio

    from energylab.mcp_server import build_server

    names = {t.name for t in asyncio.run(build_server().list_tools())}
    assert {"trade_analytics", "backtest", "vol_surface", "market_snapshot"} <= names
