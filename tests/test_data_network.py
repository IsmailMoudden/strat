"""Smoke tests against the real free sources (deselect with -m 'not network')."""
from __future__ import annotations

import logging

import pytest

from energylab.data import cftc, eia, fred, news, options, snapshot, yahoo

pytestmark = pytest.mark.network


@pytest.fixture(autouse=True, scope="module")
def private_cache(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setenv("ENERGYLAB_HOME", str(tmp_path_factory.mktemp("energylab")))
    mp.delenv("ENERGYLAB_OFFLINE", raising=False)
    yield
    mp.undo()


def test_yahoo():
    assert len(yahoo.history("CL", start="2026-01-01")) > 50
    assert len(yahoo.curve("CL", n=6)) >= 4
    assert len(yahoo.curve("TTF")) == 1
    assert len(yahoo.history("EURUSD=X", start="2026-01-01")) > 50


def test_fred():
    assert fred.series("DCOILWTICO", start="2026-01-01").iloc[-1] > 0


@pytest.mark.parametrize("alias", sorted(eia.SERIES))
def test_eia(alias):
    s = eia.weekly(alias)
    assert len(s) > 200 and s.index[-1].year >= 2026


@pytest.mark.parametrize("symbol", sorted(cftc.CODES))
def test_cftc(symbol):
    df = cftc.cot(symbol, years=1)
    assert len(df) > 30 and (df["open_interest"] > 0).all()


def test_options():
    df = options.etf_option_chain("USO", max_expiries=3)
    assert len(df) > 20 and df["iv"].notna().any()


def test_news(caplog):
    with caplog.at_level(logging.WARNING):
        df = news.fetch("oil OR gas", days=7)
    if df.empty:
        pytest.skip("all news sources unavailable or rate limited")
    assert df["published"].is_monotonic_decreasing


def test_snapshot():
    snap = snapshot.market_snapshot(["CL", "NG", "TTF"], n=4)
    assert snap.forwards and set(snap.atm_vols) == set(snap.forwards)
