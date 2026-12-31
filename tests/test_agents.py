"""Offline tests of the agent layer: provider profiles, the guardrailed signal tester, desk and chat storage, API."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from energylab.agents import signals
from energylab.agents.signals import Prepared, SignalSpec
from energylab.ai import llm


@pytest.fixture()
def tmp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("ENERGYLAB_HOME", str(tmp_path))
    return tmp_path


# ---------------------------------------------------------------- provider profiles


def test_profile_anthropic_default(monkeypatch):
    for k in ("ENERGYLAB_PROVIDER", "ENERGYLAB_MODEL", "ENERGYLAB_NO_WEB"):
        monkeypatch.delenv(k, raising=False)
    p = llm.profile()
    assert p.provider == "anthropic" and p.model == "claude-opus-5-6" and p.server_fallbacks
    assert llm.request_options()["fallbacks"] == "default"
    assert {t["type"] for t in llm.web_tools()} == {"web_search_20260318", "web_fetch_20260318"}


def test_profile_foundry_azure(monkeypatch):
    monkeypatch.setenv("ENERGYLAB_PROVIDER", "foundry")
    monkeypatch.delenv("ENERGYLAB_MODEL", raising=False)
    monkeypatch.delenv("ENERGYLAB_FOUNDRY_HOSTING", raising=False)
    monkeypatch.delenv("ENERGYLAB_NO_WEB", raising=False)
    p = llm.profile()
    assert p.hosting == "azure" and p.model == "claude-opus-5-5" and not p.server_fallbacks
    assert llm.request_options() == {}
    assert {t["type"] for t in llm.web_tools()} == {"web_search_20250305", "web_fetch_20250910"}
    monkeypatch.setenv("ENERGYLAB_FOUNDRY_HOSTING", "anthropic")
    assert llm.profile().model == "claude-opus-5-6"
    monkeypatch.delenv("ANTHROPIC_FOUNDRY_RESOURCE", raising=False)
    monkeypatch.delenv("ANTHROPIC_FOUNDRY_BASE_URL", raising=False)
    assert not llm.available()
    monkeypatch.setenv("ANTHROPIC_FOUNDRY_RESOURCE", "res")
    monkeypatch.setenv("ANTHROPIC_FOUNDRY_API_KEY", "k")
    assert llm.available()


# ---------------------------------------------------------------- signal tester


def _prep(level: pd.Series, kind: str = "spread", cost: float = 0.0) -> Prepared:
    return Prepared(level=level, pnl_unit=level.diff().fillna(0.0), unit_cost=cost, legs=1, kind=kind)


def test_signal_has_no_look_ahead(tmp_home, monkeypatch):
    """On a random walk a rule cannot earn anything if positions are lagged; a peeking rule would."""
    rng = np.random.default_rng(0)
    idx = pd.bdate_range("2008-01-01", periods=4000)
    level = pd.Series(np.cumsum(rng.normal(0, 1, len(idx))), index=idx)
    monkeypatch.setattr(signals, "_prepare", lambda spec: _prep(level))
    r = signals.test_signal(SignalSpec(series="crack_321", rule="momentum", lookback=2, start="2008-01-01"),
                            run_id="r1", agent="t")
    assert abs(r["stats"]["sharpe_net"]) < 0.6
    assert r["verdict"] in ("weak", "reject")


def test_signal_finds_real_trend_and_charges_costs(tmp_home, monkeypatch):
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2008-01-01", periods=4000)
    drift = np.where((np.arange(len(idx)) // 250) % 2 == 0, 0.25, -0.25)   # persistent yearly trends
    level = pd.Series(np.cumsum(drift + rng.normal(0, 1, len(idx))), index=idx)
    monkeypatch.setattr(signals, "_prepare", lambda spec: _prep(level))
    spec = SignalSpec(series="crack_321", rule="trend_ma", lookback=60, start="2008-01-01")
    free = signals.test_signal(spec, run_id="r2", agent="t")
    assert free["stats"]["sharpe_net"] > 1.0 and free["verdict"] == "survives"
    monkeypatch.setattr(signals, "_prepare", lambda spec: _prep(level, cost=5.0))
    costly = signals.test_signal(spec, run_id="r2", agent="t")
    assert costly["stats"]["sharpe_net"] < free["stats"]["sharpe_net"]


def test_holm_counts_every_trial_of_a_run(tmp_home, monkeypatch):
    rng = np.random.default_rng(2)
    idx = pd.bdate_range("2008-01-01", periods=3000)
    level = pd.Series(np.cumsum(rng.normal(0, 1, len(idx))), index=idx)
    monkeypatch.setattr(signals, "_prepare", lambda spec: _prep(level))
    outs = [signals.test_signal(SignalSpec(series="x", rule="momentum", lookback=lb, start="2008-01-01"),
                                run_id="r3", agent="t") for lb in (5, 10, 20, 40)]
    assert [o["trials_in_run"] for o in outs] == [1, 2, 3, 4]
    assert outs[-1]["p_holm"] >= outs[-1]["stats"]["p_value"]
    assert len(signals.run_trials("r3")) == 4 and signals.run_trials("other") == []


def test_reversion_and_seasonal_positions():
    idx = pd.bdate_range("2015-01-01", periods=600)
    level = pd.Series(np.sin(np.arange(600) / 20.0), index=idx)
    p = _prep(level)
    pos = signals._positions(SignalSpec(series="x", rule="reversion", window=60, z_entry=1.0, z_exit=0.2), p)
    assert set(np.unique(pos)) <= {-1.0, 0.0, 1.0} and (pos != 0).any()
    seas = signals._positions(SignalSpec(series="x", rule="seasonal", months=[8, 9], side="short"), p)
    assert (seas[seas.index.month == 8] == -1).all() and (seas[seas.index.month == 3] == 0).all()
    with pytest.raises(ValueError):
        signals._positions(SignalSpec(series="x", rule="seasonal"), p)


# ---------------------------------------------------------------- desk


def test_desk_run_is_saved_and_survives_a_failing_analyst(tmp_home, monkeypatch):
    from energylab.agents import desk

    def fake(analyst, run, language, client=None, on_event=None):
        if analyst.key == "macro":
            raise RuntimeError("boom")
        run.event(analyst.key, "spread_monitor")
        b = desk.Brief(headline=f"{analyst.key} view", stance="neutral", debrief="ok",
                       signals=[desk.Signal(market="CL", direction="long", horizon="weeks", conviction=3,
                                            why="x", invalidation="y")])
        return b.model_dump() | {"agent": analyst.key, "title": analyst.title, "blocks": []}

    monkeypatch.setattr(desk, "run_analyst", fake)
    monkeypatch.setattr(desk, "summarize", lambda briefs, language, client=None: {
        "headline": "desk", "takeaways": ["a"], "disagreements": [], "top_ideas": [], "risks_today": []})
    monkeypatch.setattr(llm, "get_client", lambda: object())
    run = desk.run_desk("full", language="English")
    assert run["status"] == "done" and len(run["briefs"]) == 3
    assert run["errors"][0]["agent"] == "macro" and run["summary"]["headline"] == "desk"
    assert desk.latest_run()["run_id"] == run["run_id"]
    assert desk.list_runs()[0]["headline"] == "desk"
    assert any(e["text"] == "spread_monitor" for e in desk.load_run(run["run_id"])["progress"])


def test_brief_schema_rejects_bad_conviction():
    from pydantic import ValidationError

    from energylab.agents.desk import Brief

    with pytest.raises(ValidationError):
        Brief.model_validate_json(json.dumps({"headline": "h", "stance": "s", "debrief": "d", "signals": [
            {"market": "CL", "direction": "long", "horizon": "d", "conviction": 9, "why": "w", "invalidation": "i"}]}))


# ---------------------------------------------------------------- chat storage and API


def test_chat_storage(tmp_home):
    from energylab.ai import chat

    c = chat.new_conversation()
    assert chat.load(c["id"])["title"] == "New chat"
    assert chat.list_conversations()[0]["id"] == c["id"]
    with pytest.raises(ValueError):
        chat.load("../etc")
    chat.delete(c["id"])
    assert chat.list_conversations() == []


def test_agent_endpoints(tmp_home, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from energylab.api import server

    monkeypatch.setattr(server, "_ai_available", lambda: False)
    c = TestClient(server.app)
    assert "provider" in c.get("/api/ai/status").json()
    assert c.get("/api/desk/runs").json()["runs"] == []
    assert len(c.get("/api/desk/runs").json()["analysts"]) == 4
    assert c.get("/api/desk/latest").json()["run"] is None
    assert c.get("/api/desk/runs/nope").status_code == 404
    assert c.post("/api/desk/run", json={"mode": "flash"}).status_code == 503
    conv = c.post("/api/chat").json()
    assert c.get(f"/api/chat/{conv['id']}").json()["display"] == []
    assert c.post(f"/api/chat/{conv['id']}/message", json={"text": "hi"}).status_code == 503
    assert c.delete(f"/api/chat/{conv['id']}").json()["ok"]
    assert c.get(f"/api/chat/{conv['id']}").status_code == 404
