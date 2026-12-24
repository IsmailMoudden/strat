"""Offline tests of energylab.data: the HTTP layer and yfinance are always faked."""
from __future__ import annotations

import datetime as dt
import io
import logging
import math
import os
import time
import zipfile
from types import SimpleNamespace

import httpx
import numpy as np
import pandas as pd
import pytest

from energylab.contracts import front_months, yahoo_contract_ticker
from energylab.data import _http, cftc, eia, fred, news, options, refresh, snapshot, store, yahoo
from energylab.pricing import black76

HOUR = dt.timedelta(hours=1)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Private cache, no sleeping, and any un-faked network access fails loudly."""
    monkeypatch.setenv("ENERGYLAB_HOME", str(tmp_path))
    monkeypatch.delenv("ENERGYLAB_OFFLINE", raising=False)
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    monkeypatch.setattr(time, "sleep", lambda s: None)

    def boom(*a, **k):
        raise AssertionError("unexpected network access")

    monkeypatch.setattr(_http, "client", lambda: SimpleNamespace(get=boom))
    monkeypatch.setattr(yahoo.yf, "Ticker", boom)
    monkeypatch.setattr(yahoo.yf, "download", boom)


def frame(value: float = 1.0) -> pd.DataFrame:
    return pd.DataFrame({"x": [value]}, index=pd.DatetimeIndex(["2026-01-02"], name="date"))


def age_cache(name: str, seconds: float) -> None:
    path = store.cache_path(name)
    old = time.time() - seconds
    os.utime(path, (old, old))


def fake_http(monkeypatch, responder):
    """Route _http.client().get to `responder(url, params)`."""
    calls = []

    def get(url, params=None, timeout=None):
        calls.append(url)
        result = responder(url, params)
        if isinstance(result, Exception):
            raise result
        status, body = result
        return httpx.Response(status, content=body if isinstance(body, bytes) else body.encode())

    monkeypatch.setattr(_http, "client", lambda: SimpleNamespace(get=get))
    return calls


# ---- store and http -------------------------------------------------------------------------------
def test_cache_fresh_stale_and_fallback(caplog):
    calls = []

    def fetch():
        calls.append(1)
        return frame(len(calls))

    assert store.cached("a", fetch, HOUR)["x"].iloc[0] == 1
    assert store.cached("a", fetch, HOUR)["x"].iloc[0] == 1  # fresh: no refetch
    age_cache("a", 7200)
    assert store.cached("a", fetch, HOUR)["x"].iloc[0] == 2  # stale: refetch
    age_cache("a", 7200)

    def fail():
        raise _http.DataError("down")

    with caplog.at_level(logging.WARNING):
        out = store.cached("a", fail, HOUR)
    assert out["x"].iloc[0] == 2 and "stale" in caplog.text
    assert out.index.name == "date"
    with pytest.raises(_http.DataError):
        store.cached("never", fail, HOUR)


def test_offline_mode(monkeypatch):
    store.cached("a", frame, HOUR)
    age_cache("a", 7200)
    monkeypatch.setenv("ENERGYLAB_OFFLINE", "1")

    def fetch():
        raise AssertionError("fetch called offline")

    assert len(store.cached("a", fetch, HOUR)) == 1
    with pytest.raises(store.OfflineError):
        store.cached("b", fetch, HOUR)
    with pytest.raises(store.OfflineError):
        _http.get("https://example.invalid")
    with pytest.raises(store.OfflineError):
        yahoo.history("CL")
    assert news.fetch("oil").empty


def test_connect_views():
    store.cached("yahoo_history_CL=F_2015", frame, HOUR)
    con = store.connect()
    assert con.execute('SELECT x FROM "yahoo_history_CL_F_2015"').fetchone() == (1.0,)


def test_http_retries_then_succeeds(monkeypatch):
    answers = iter([httpx.ReadTimeout("slow"), (429, ""), (503, ""), (200, "ok")])
    calls = fake_http(monkeypatch, lambda u, p: next(answers))
    assert _http.get("https://x.test").text == "ok"
    assert len(calls) == 4


def test_http_gives_up_and_redacts(monkeypatch):
    calls = fake_http(monkeypatch, lambda u, p: (403, ""))
    with pytest.raises(_http.DataError, match=r"api_key=\*\*\*") as err:
        _http.get("https://x.test?api_key=SECRET")
    assert len(calls) == 1 and "SECRET" not in str(err.value)


# ---- yahoo ----------------------------------------------------------------------------------------
def test_history_parsing_and_cache(monkeypatch):
    idx = pd.DatetimeIndex(["2026-01-05", "2026-01-02"], tz="America/New_York", name="Date")
    raw = pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": [1.6, 1.5], "Volume": 10}, index=idx)
    calls = []

    def ticker(t):
        calls.append(t)
        return SimpleNamespace(history=lambda **k: raw)

    monkeypatch.setattr(yahoo.yf, "Ticker", ticker)
    df = yahoo.history("CL")
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert df.index.name == "date" and df.index.tz is None and df.index.is_monotonic_increasing
    assert df["close"].tolist() == [1.5, 1.6]
    yahoo.history("CL")
    assert calls == ["CL=F"]


def test_resolve_ticker():
    assert yahoo.resolve_ticker("CLH27") == "CLH27.NYM"
    assert yahoo.resolve_ticker("EURUSD=X") == "EURUSD=X"
    assert yahoo.resolve_ticker("TTF") == "TTF=F"
    with pytest.raises(_http.DataError):
        yahoo.contract_history("TTFH27")


def fake_download(monkeypatch, asof: dt.date, prices: dict[str, float]):
    requested = []

    def download(tickers, **kwargs):
        requested.extend(tickers)
        idx = pd.DatetimeIndex([asof - dt.timedelta(days=1), asof], name="Date")
        parts = {t: pd.DataFrame({"Close": [prices.get(t, np.nan)] * 2}, index=idx) for t in tickers}
        return pd.concat(parts, axis=1)

    monkeypatch.setattr(yahoo.yf, "download", download)
    return requested


def test_curve_skips_expired_and_unquoted(monkeypatch):
    asof = dt.date(2026, 12, 24)  # CL Jan-27 expired on ~22 Dec 2026
    months = front_months("CL", asof, 4)
    assert (2027, 1) not in months
    tickers = [yahoo_contract_ticker("CL", y, m) for y, m in months]
    requested = fake_download(monkeypatch, asof, {tickers[0]: 80.0, tickers[1]: 79.0, tickers[3]: 77.0})
    df = yahoo.curve("CL", asof=asof, n=4)
    assert "CLF27.NYM" not in requested
    assert df["contract"].tolist() == ["CLG27", "CLH27", "CLK27"]
    assert df["price"].tolist() == [80.0, 79.0, 77.0]
    assert any("CLJ27" in n for n in df.attrs["notes"])


def test_curve_stale_cache_drops_expired_contracts(monkeypatch):
    today = dt.date.today()
    cols = yahoo.CURVE_COLUMNS
    stale = pd.DataFrame(
        [["OLD", 2000, 1, pd.Timestamp(today - dt.timedelta(days=1)), 1.0, pd.Timestamp(today)],
         ["NEW", 2099, 1, pd.Timestamp(today + dt.timedelta(days=40)), 2.0, pd.Timestamp(today)]], columns=cols)
    store.cached("yahoo_curve_CL_latest_2", lambda: stale, HOUR)
    monkeypatch.setenv("ENERGYLAB_OFFLINE", "1")
    assert yahoo.curve("CL", n=2)["contract"].tolist() == ["NEW"]


def test_curve_ttf_front_only(monkeypatch):
    asof = dt.date(2026, 12, 24)
    fake_download(monkeypatch, asof, {"TTF=F": 28.0})
    df = yahoo.curve("TTF", asof=asof)
    assert len(df) == 1 and df["price"].iloc[0] == 28.0
    assert "continuous" in df.attrs["notes"][0]


# ---- fred / eia / cftc ----------------------------------------------------------------------------
def test_fred(monkeypatch):
    body = "observation_date,DCOILWTICO\n2026-01-02,70.5\n2026-01-05,.\n2026-01-06,71\n"
    fake_http(monkeypatch, lambda u, p: (200, body))
    s = fred.series("DCOILWTICO")
    assert s.tolist() == [70.5, 71.0] and s.index.name == "date" and s.name == "DCOILWTICO"
    with pytest.raises(_http.DataError):
        fred.parse_csv("<html></html>", "X")


HTML = """<table><tr><td class='B6'>&nbsp;&nbsp;2026-Dec</td><td class='B5'>12/04&nbsp;</td>
<td class='B3'>424,555&nbsp;&nbsp;</td><td class='B5'>12/11&nbsp;</td><td class='B3'>422,481&nbsp;</td>
<td class='B5'>&nbsp;</td><td class='B3'>&nbsp;</td></tr></table>"""


def test_eia_html_and_api(monkeypatch):
    calls = fake_http(monkeypatch, lambda u, p: (200, HTML))
    s = eia.weekly("crude_stocks")
    assert s.name == "WCESTUS1" and s.tolist() == [424555.0, 422481.0]
    assert s.index[0] == pd.Timestamp("2026-12-04")
    assert "s=WCESTUS1" in calls[0]
    assert eia._html_url(*eia._split_id("ng_storage")).endswith("nw2_epg0_swo_r48_bcfw.htm")

    monkeypatch.setenv("EIA_API_KEY", "k")
    payload = '{"response":{"data":[{"period":"2026-12-18","value":"3655"}]}}'
    calls = fake_http(monkeypatch, lambda u, p: (200, payload))
    assert eia.weekly("ng_storage").tolist() == [3655.0]
    assert "seriesid/NG.NW2_EPG0_SWO_R48_BCF.W" in calls[0]


def test_eia_api_failure_falls_back_to_html(monkeypatch):
    monkeypatch.setenv("EIA_API_KEY", "bad")
    fake_http(monkeypatch, lambda u, p: (403, "") if "api.eia.gov" in u else (200, HTML))
    assert len(eia.weekly("WCESTUS1")) == 2


def cftc_csv(date: str, code: str = "067651") -> str:
    headers = ["Market_and_Exchange_Names", "As_of", cftc._DATE_HEADER, cftc._CODE_HEADER]
    fields = [h for h, _ in cftc._FIELDS.values()]
    values = {"open_interest": 1000, "mm_long": 300, "mm_short": 100, "prod_long": 200, "prod_short": 400}
    row = ['"WTI"', "x", date, code] + [f"  {values.get(k, 0)}" for k in cftc._FIELDS]
    other = ['"WHEAT"', "x", date, "001602"] + ["1"] * len(fields)
    return "\n".join([",".join(headers + fields), ",".join(row), ",".join(other)]) + "\n"


def test_cftc_cot(monkeypatch):
    recent = (dt.date.today() - dt.timedelta(days=9)).isoformat()

    def responder(url, params):
        if str(dt.date.today().year) not in url and str(int(recent[:4])) not in url:
            return (404, "")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("f_year.txt", cftc_csv(recent))
        return (200, buf.getvalue())

    fake_http(monkeypatch, responder)
    df = cftc.cot("CL", years=1)
    assert len(df) == 1 and df.index.name == "date"
    row = df.iloc[0]
    assert (row["mm_net"], row["prod_net"], row["open_interest"]) == (200, -200, 1000)
    assert row["mm_net_pct_oi"] == pytest.approx(0.2)
    assert row["release_date"].weekday() == 4 and 0 <= (row["release_date"] - df.index[0]).days < 7
    with pytest.raises(_http.DataError):
        cftc.cot("TTF")


def test_cftc_headerless_current_file():
    row = ['"WTI-PHYSICAL"', "261221", "2026-12-21", "067651", "NYME", "01", "067"]
    row += [str(i) for i in range(7, 30)]
    df = cftc.parse(",".join(row), header=False)
    assert df["open_interest"].iloc[0] == 7 and df["mm_long"].iloc[0] == 13 and df["nonrept_short"].iloc[0] == 22


# ---- options / news -------------------------------------------------------------------------------
def test_build_chain_price_sources_and_iv():
    asof = dt.date(2026, 1, 2)
    expiry = asof + dt.timedelta(days=73)
    T, spot, r = 0.2, 100.0, 0.04
    fair = float(black76(spot * math.exp(r * T), 100.0, T, 0.35, r, "call"))
    raw = pd.DataFrame({
        "strike": [100.0, 100.0, 100.0], "bid": [fair - 0.05, 0.0, 0.0], "ask": [fair + 0.05, 0.0, np.nan],
        "lastPrice": [1.0, fair, 0.0], "openInterest": [5, np.nan, 1], "impliedVolatility": [9.0] * 3,
    })
    df = options.build_chain(raw, "call", expiry, spot, asof, r)
    assert df["price_source"].tolist() == ["mid", "last", "none"]
    assert df["iv"].iloc[0] == pytest.approx(0.35, abs=1e-6)
    assert df["iv"].iloc[1] == pytest.approx(0.35, abs=1e-6)
    assert math.isnan(df["iv"].iloc[2])


RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Oil rallies</title><link>https://a/1</link><pubDate>{d}</pubDate><description>&lt;p&gt;Crude up&lt;/p&gt;</description></item>
<item><title>Wind farm opens</title><link>https://a/2</link><pubDate>{d}</pubDate></item>
<item><title>Old oil story</title><link>https://a/3</link><pubDate>Mon, 01 Jan 2001 00:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_news_filters_dedups_and_degrades(monkeypatch):
    stamp = (dt.datetime.now(dt.UTC) - dt.timedelta(days=1)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    fake_http(monkeypatch, lambda u, p: (429, "") if "gdelt" in u else (200, RSS.format(d=stamp)))
    df = news.fetch("oil", days=7)
    assert list(df.columns) == news.COLUMNS
    assert df["title"].tolist() == ["Oil rallies"]  # non-matching, old and duplicate items removed
    assert df["summary"].iloc[0] == "Crude up"


def test_news_all_sources_down_returns_empty(monkeypatch, caplog):
    fake_http(monkeypatch, lambda u, p: httpx.ConnectError("no route"))
    with caplog.at_level(logging.WARNING):
        df = news.fetch("lng")
    assert df.empty and list(df.columns) == news.COLUMNS and "unavailable" in caplog.text


def test_gdelt_query():
    assert news.gdelt_query("oil OR gas", lang=None) == "(oil OR gas)"
    assert news.gdelt_query("(oil OR gas) opec", lang=None) == "(oil OR gas) opec"
    assert news.gdelt_query("crude oil", lang=None) == "crude oil"
    assert news.gdelt_query("crude oil OR OPEC") == '("crude oil" OR OPEC) sourcelang:english'
    assert news.gdelt_query("opec sourcelang:french") == "opec sourcelang:french"


def test_parse_gdelt():
    rows = news.parse_gdelt({"articles": [
        {"seendate": "20261223T101500Z", "title": "T", "url": "u", "domain": "d.com"}, {"title": "no date"}]})
    assert rows == [{"published": dt.datetime(2026, 12, 23, 10, 15), "source": "d.com", "title": "T",
                     "url": "u", "summary": ""}]


# ---- snapshot -------------------------------------------------------------------------------------
def price_history(end: dt.date, n: int = 600) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    idx = pd.bdate_range(end=end, periods=n, name="date")
    return pd.DataFrame({"close": 80 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))}, index=idx)


def test_har_lite_math():
    r = pd.Series([0.01] * 230 + [0.02] * 44 + [0.03] * 22)
    rv = lambda w: math.sqrt(252 * float((r.iloc[-w:] ** 2).mean()))  # noqa: E731
    assert snapshot.har_lite_vol(r) == pytest.approx(0.5 * rv(22) + 0.3 * rv(66) + 0.2 * rv(252))
    assert snapshot.realized_vol(r, 22) == pytest.approx(0.03 * math.sqrt(252))
    assert snapshot.term_vol(0.5, 0.3, 0.0) == 0.5
    assert snapshot.term_vol(0.5, 0.3, 1.0) == pytest.approx(0.3 + 0.2 / math.e)
    assert len(snapshot.log_returns(pd.Series([10.0, -5.0, 10.0, 11.0]))) == 1


def test_market_snapshot(monkeypatch):
    asof = dt.date(2026, 6, 15)
    months = front_months("CL", asof, 3)
    fake_download(monkeypatch, asof, {yahoo_contract_ticker("CL", y, m): 80.0 - i
                                      for i, (y, m) in enumerate(months)})
    hist = price_history(asof + dt.timedelta(days=60))  # includes "future" bars that must be ignored
    monkeypatch.setattr(yahoo, "history", lambda s, start: hist)
    snap = snapshot.market_snapshot(["cl"], asof=asof, n=3)
    assert snap.asof == asof and list(snap.forwards.values()) == [80.0, 79.0, 78.0]
    past = snapshot.log_returns(hist["close"][hist.index <= pd.Timestamp(asof)])
    front = snapshot.har_lite_vol(past) * 1.10
    long_run = snapshot.realized_vol(past) * 1.10
    v = list(snap.atm_vols.values())
    assert v[0] == pytest.approx(front)
    assert abs(v[2] - long_run) < abs(v[1] - long_run) < abs(v[0] - long_run)
    text = " ".join(snap.notes)
    assert "proxies" in text and "1.10" in text and "delayed" in snap.source


def test_market_snapshot_partial_and_total_failure(monkeypatch):
    def curve(symbol, asof=None, n=12):
        if symbol == "NG":
            raise _http.DataError("boom")
        return pd.DataFrame([["CLH27", 2027, 3, pd.Timestamp("2027-02-19"), 80.0, pd.Timestamp("2026-12-23")]],
                            columns=yahoo.CURVE_COLUMNS)

    monkeypatch.setattr(yahoo, "curve", curve)
    monkeypatch.setattr(yahoo, "history", lambda s, start: price_history(dt.date(2026, 12, 23), 10))
    snap = snapshot.market_snapshot(["NG", "CL"], asof=dt.date(2026, 12, 24))
    assert snap.forwards == {"CLH27": 80.0} and snap.atm_vols == {}
    text = " ".join(snap.notes)
    assert "NG: no forwards" in text and "need 22" in text and "2026-12-23" in text
    with pytest.raises(_http.DataError):
        snapshot.market_snapshot(["NG"])


def test_etf_proxy_override(monkeypatch):
    today = dt.date.today()
    chain = pd.DataFrame({"T": [0.01, 2.0], "strike": [100.0, 100.0], "spot": [100.0, 100.0],
                          "price_source": ["mid", "mid"], "iv": [0.5, 0.5]})
    monkeypatch.setattr(options, "etf_option_chain", lambda t: chain)
    vols, notes = {"A": 0.3, "B": 0.3}, []
    snapshot._apply_etf_proxy("CL", None, today, {"A": 0.5, "B": 3.0}, vols, notes)
    assert vols == {"A": 0.5, "B": 0.3} and "USO" in notes[0]


def test_refresh_reports_failures(monkeypatch):
    store.cached("yahoo_history_CL=F_2015-01-01", frame, HOUR)
    monkeypatch.setenv("ENERGYLAB_OFFLINE", "1")
    report = refresh.refresh_all(["CL"], include_news=False)
    assert report["history:CL"] == {"ok": True, "rows": 1, "error": None}
    assert not report["fred:DCOILWTICO"]["ok"] and "offline" in report["fred:DCOILWTICO"]["error"]
