"""Offline tests of the UI's HTTP API: market data is replaced by a synthetic snapshot and price history."""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from energylab.api import server  # noqa: E402
from energylab.instruments import MarketSnapshot  # noqa: E402

ASOF = dt.date(2026, 12, 24)


def _closes(seed: int, start: float, n: int = 1500) -> pd.Series:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=pd.Timestamp(ASOF), periods=n)
    return pd.Series(start * np.exp(np.cumsum(rng.normal(0, 0.02, n))), index=idx)


@pytest.fixture()
def client(monkeypatch):
    snap = MarketSnapshot(asof=ASOF, forwards={"CLH27": 80.0, "CLJ27": 79.0, "NGH27": 3.5},
                          atm_vols={"CLH27": 0.40, "CLJ27": 0.39, "NGH27": 0.70}, source="test")
    from energylab.lab import default_surfaces

    surfaces = default_surfaces(snap)

    def front(symbol):
        c = _closes(hash(symbol) % 1000, 80.0)
        return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c})

    spreads = pd.DataFrame({"crack_321": _closes(1, 25.0), "brent_wti": _closes(2, 5.0)})
    monkeypatch.setattr(server, "_snapshot", lambda: snap)
    monkeypatch.setattr(server, "_surfaces", lambda: surfaces)
    monkeypatch.setattr(server, "_front", front)
    prices = pd.DataFrame({"CL": _closes(3, 70.0), "BZ": _closes(4, 75.0), "RB": _closes(5, 2.2), "HO": _closes(6, 2.5)})
    monkeypatch.setattr(server, "_spreads", lambda: spreads)
    monkeypatch.setattr(server, "_prices", lambda: (prices, None))
    server.cache.clear()
    yield TestClient(server.app)
    server.cache.clear()


CALL_SPREAD = [
    {"kind": "call", "contract": "CLH27", "quantity": 10, "strike": 80},
    {"kind": "call", "contract": "CLH27", "quantity": -10, "strike": 90},
]


def test_market(client):
    m = client.get("/api/market").json()
    cl = next(p for p in m["products"] if p["symbol"] == "CL")
    assert [c["contract"] for c in cl["contracts"]] == ["CLH27", "CLJ27"]
    assert cl["front"]["last"] > 0 and len(cl["front"]["spark"]) == 60


def test_analyze_call_spread(client):
    r = client.post("/api/trade/analyze", json={"legs": CALL_SPREAD, "days": 10})
    assert r.status_code == 200, r.text
    a = r.json()
    s = a["summary"]
    assert 0 < s["net_premium"] < 10 * 1000 * 10  # debit below the strike width
    assert s["max_profit"] + s["net_premium"] == pytest.approx(100_000, rel=1e-6)
    assert len(a["payoff"]["x"]) == len(a["payoff"]["expiry"]) == len(a["payoff"]["today"])
    assert a["payoff"]["mid"] is not None
    assert len(a["scenarios"]["pnl"]) == 7 and len(a["scenarios"]["pnl"][0]) == 11
    assert a["scenarios"]["days"] == 10 and a["scenarios"]["pnl"][3][5] != 0  # no move, flat vol: only decay
    assert a["smiles"][0]["contract"] == "CLH27" and a["smiles"][0]["metrics"]["rr25"] < 0
    assert len(a["legs"]) == 2 and a["legs"][0]["multiplier"] == 1000


def test_scenario_now_is_zero_at_center(client):
    a = client.post("/api/trade/analyze", json={"legs": CALL_SPREAD, "days": 0}).json()
    assert a["scenarios"]["pnl"][3][5] == pytest.approx(0.0, abs=1e-6)


def test_unknown_contract_is_422(client):
    r = client.post("/api/trade/analyze", json={"legs": [{"kind": "future", "contract": "CLZ29", "quantity": 1}]})
    assert r.status_code == 422


def test_backtest(client):
    r = client.post("/api/trade/backtest", json={"legs": CALL_SPREAD, "years": 3})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["trades"] and b["equity"] and b["template"].startswith("CL ·")


def test_monitor(client):
    m = client.get("/api/monitor").json()
    assert {s["name"] for s in m["spreads"]} == {"crack_321", "brent_wti"}
    card = m["spreads"][0]["model"]
    assert card["state"]["level"] in {"extreme", "stretched", "elevated", "normal"}
    assert {"z_1y", "z_seasonal", "half_life", "rv_pct"} <= set(card)
    assert not {"ou", "vr", "hurst", "regime", "anomaly"} & set(card)  # retired after the model audit
    d = client.get("/api/monitor/crack_321?years=2").json()
    assert d["series"] and d["z"]
    assert len(d["seasonal"]["doy"]) == 365
    assert d["kalman"] and d["kalman"]["beta"]
    assert client.get("/api/monitor/nope").status_code == 404


def test_monitor_vol_and_curve(client):
    v = client.get("/api/monitor/vol").json()["products"]
    assert {p["symbol"] for p in v} >= {"CL", "NG"}
    assert all(p["rv_20"] > 0 for p in v)
    c = client.get("/api/monitor/curve").json()["products"]
    cl = next(p for p in c if p["symbol"] == "CL")
    assert cl["m1m2"]["value"] == pytest.approx(1.0) and cl["shape"].startswith("backwardation")


def test_ai_status(client):
    s = client.get("/api/ai/status").json()
    assert set(s) == {"available", "model", "provider", "hosting", "web"}


def test_models_and_simulation(client):
    m = client.get("/api/models/CL").json()
    assert m["ranking"][0]["d_aic"] == 0 and {r["key"] for r in m["ranking"]} >= {"gbm", "t", "merton", "garch"}
    assert m["garch"]["term"]["days"][-1] == 252 and m["curve"] is None  # two contracts: too few to fit
    s = client.get("/api/models/CL/simulate?model=merton&horizon=21&levels=90,70&paths=1000").json()
    assert len(s["days"]) == 22 and len(s["levels"]) == 2
    assert client.get("/api/models/CL/simulate?model=nope").status_code == 422
    assert client.get("/api/models/XX").status_code == 404


def test_edge(client):
    rows = client.get("/api/edge").json()["rows"]
    sources = {r["source"] for r in rows}
    assert {"tsmom_12_1", "carry", "seasonal", "mean_reversion"} <= sources
    assert rows == sorted(rows, key=lambda r: -r["score"])
