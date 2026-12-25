"""Where returns have come from: a research screen of the documented sources of return in commodity futures,
measured on each instrument in the lab.

Sources (each with the paper that documents it):

* Time-series momentum, 12-1 month (Moskowitz, Ooi & Pedersen 2012): long when the past year's return,
  skipping the last month, is positive, short otherwise.
* Short-term trend, 3 months (Hurst, Ooi & Pedersen 2017 'A century of evidence on trend-following').
* Carry / roll yield (Koijen, Moskowitz, Pedersen & Vrugt 2018; Szymanowska et al. 2014): long backwardated,
  short contango futures. The current value comes from the live curve. Its history uses the roll gap of the
  continuous series as a proxy: on each roll day the return of the continuous series is roughly
  ln(F_next / F_expiring), minus that day's market move, so its negative is the monthly carry.
* Seasonality (Sorensen 2002 for gas; Keloharju, Linnainmaa & Nyberg 2016 'Return seasonalities'): the
  average return of the same calendar month in previous years, estimated only on past years.
* Mean reversion of spreads (Gatev, Goetzmann & Rouwenhorst 2006 pairs trading; Avellaneda & Lee 2010):
  short a spread above its one-year mean, long below, sized by the z-score.

For each source the screen reports today's signal and the historical performance of the rule on that
instrument: annualised Sharpe ratio over the full history and the last three years, hit rate and number of
years. Returns are daily, gross of costs and slippage, on Yahoo's continuous front-month series with
roll-day returns removed; positions are taken at the close after the signal (no look-ahead) and scaled to
constant volatility. A historical Sharpe ratio is a description of the past on one instrument, with wide
error bands (about +/- 2 / sqrt(years)), not a forecast.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from energylab.contracts import future_expiry
from energylab.stochastic import clean_returns

DAYS = 252
TARGET_VOL = 0.10


def _sharpe(pnl: pd.Series) -> float | None:
    x = pnl.dropna()
    if len(x) < 120 or x.std() == 0:
        return None
    return float(x.mean() / x.std() * math.sqrt(DAYS))


def _perf(pnl: pd.Series) -> dict:
    x = pnl.dropna()
    x = x[x != 0]
    recent = x[x.index >= x.index[-1] - pd.DateOffset(years=3)] if len(x) else x
    years = len(x) / DAYS
    sr = _sharpe(x)
    return {"sharpe": sr, "sharpe_3y": _sharpe(recent), "hit": float((x > 0).mean()) if len(x) else None,
            "years": years, "se": 1 / math.sqrt(years) if years > 0 else None,
            "t_stat": sr * math.sqrt(years) if sr is not None else None,
            "equity": (x.cumsum()).resample("W").last().dropna()}


def _vol_scale(r: pd.Series) -> pd.Series:
    """Position multiplier for constant ``TARGET_VOL``, from an EWMA vol known at the previous close."""
    v = r.pow(2).ewm(span=60, min_periods=40).mean().pow(0.5) * math.sqrt(DAYS)
    return (TARGET_VOL / v).clip(upper=5).shift(1)


def roll_returns(px: pd.Series, symbol: str) -> pd.Series:
    """Return of the continuous series on each roll day (first trading day after a futures expiry)."""
    p = px.dropna()
    p = p[p > 0]
    r = np.log(p).diff().dropna()
    idx = r.index
    out = {}
    for y in range(idx[0].year, idx[-1].year + 2):
        for m in range(1, 13):
            pos = idx.searchsorted(pd.Timestamp(future_expiry(symbol, y, m))) + 1
            if 0 <= pos < len(idx):
                out[idx[pos]] = r.iloc[pos]
    return pd.Series(out).sort_index()


def outright_sources(px: pd.Series, symbol: str, carry_now: float | None) -> list[dict]:
    """Trend 12-1, trend 3m, carry and seasonality for one product. ``carry_now`` is the annualised roll
    yield from today's curve, ln(F1 / F2) / (T2 - T1)."""
    r = clean_returns(px, symbol)
    scale = _vol_scale(r)
    rows = []

    # cumulative clean return is the right momentum input: price levels include roll gaps
    cum = r.cumsum()
    for key, label, look, skip, ref in (("tsmom_12_1", "Trend 12-1m", 252, 21, "Moskowitz, Ooi & Pedersen (2012)"),
                                        ("trend_3m", "Trend 3m", 63, 0, "Hurst, Ooi & Pedersen (2017)")):
        sig = cum.shift(skip) - cum.shift(look)
        pos = np.sign(sig).shift(1) * scale
        perf = _perf(pos * r)
        now = float(sig.iloc[-1]) if len(sig) and pd.notna(sig.iloc[-1]) else None
        rows.append({"source": key, "label": label, "ref": ref, "signal": now,
                     "signal_text": f"{now * 100:+.1f}% past return" if now is not None else "—",
                     "side": None if now is None else ("long" if now > 0 else "short"),
                     "strength": None if now is None else float(np.tanh(now / (r.std() * math.sqrt(look)))),
                     **perf})

    # carry: monthly proxy from roll gaps, applied over the following month
    rr = roll_returns(px, symbol)
    if len(rr) > 24:
        c = -rr * 12
        carry_hist = c.reindex(r.index.union(c.index)).ffill(limit=30).reindex(r.index)
        pos = np.sign(carry_hist).shift(1) * scale
        perf = _perf(pos * r)
    else:
        perf = _perf(pd.Series(dtype=float))
    rows.append({"source": "carry", "label": "Carry (roll yield)", "ref": "Koijen et al. (2018)",
                 "signal": carry_now,
                 "signal_text": f"{carry_now * 100:+.1f}%/yr roll yield" if carry_now is not None else "—",
                 "side": None if carry_now is None else ("long" if carry_now > 0 else "short"),
                 "strength": None if carry_now is None else float(np.tanh(carry_now / 0.15)),
                 **perf})

    # seasonality: same-calendar-month mean of previous years only
    monthly = r.groupby([r.index.year, r.index.month]).sum()
    monthly.index.names = ["y", "m"]
    mframe = monthly.unstack("m")
    exp_mean = mframe.expanding(min_periods=5).mean().shift(1)  # by year: uses years strictly before
    day_sig = pd.Series([exp_mean.at[d.year, d.month] if d.year in exp_mean.index and d.month in exp_mean.columns
                         else np.nan for d in r.index], index=r.index)
    pos = np.sign(day_sig) * scale
    perf = _perf(pos * r)
    nxt = (r.index[-1] + pd.offsets.MonthBegin(1)).month
    cur = r.index[-1].month
    hist = mframe.loc[mframe.index < r.index[-1].year]
    m_now = hist[cur].dropna() if cur in hist else pd.Series(dtype=float)
    m_next = hist[nxt].dropna() if nxt in hist else pd.Series(dtype=float)

    def tstat(x: pd.Series) -> float | None:
        return float(x.mean() / (x.std() / math.sqrt(len(x)))) if len(x) > 3 and x.std() > 0 else None

    rows.append({"source": "seasonal", "label": "Seasonality", "ref": "Keloharju et al. (2016)",
                 "signal": float(m_now.mean()) if len(m_now) else None,
                 "signal_text": (f"{pd.Timestamp(2000, cur, 1):%b} avg {m_now.mean() * 100:+.1f}% (t {tstat(m_now) or 0:.1f}),"
                                 f" {pd.Timestamp(2000, nxt, 1):%b} {m_next.mean() * 100:+.1f}%") if len(m_now) and len(m_next) else "—",
                 "side": None if not len(m_now) else ("long" if m_now.mean() > 0 else "short"),
                 "strength": tstat(m_now) / 3 if tstat(m_now) is not None else None,
                 "months": {int(k): {"mean": float(v.mean()), "hit": float((v > 0).mean()), "t": tstat(v), "n": int(len(v))}
                            for k, v in hist.items() if len(v.dropna())},
                 **perf})
    return rows


def spread_source(s: pd.Series, window: int = 252) -> dict:
    """Mean reversion of a spread: position -z/2 capped at +/-1 (in units of spread change volatility),
    from the 1-year rolling z-score at the previous close."""
    s = s.dropna()
    d = s.diff()
    mean = s.rolling(window, min_periods=120).mean()
    sd = s.rolling(window, min_periods=120).std()
    z = (s - mean) / sd
    unit = d.rolling(60, min_periods=40).std().shift(1) * math.sqrt(DAYS)
    pos = (-(z / 2).clip(-1, 1)).shift(1) * (TARGET_VOL / unit)
    perf = _perf((pos * d).replace([np.inf, -np.inf], np.nan))
    zn = float(z.iloc[-1]) if len(z) and pd.notna(z.iloc[-1]) else None
    trend = s.diff(63).iloc[-1] if len(s) > 63 else np.nan
    tpos = np.sign(s.diff(63)).shift(1) * (TARGET_VOL / unit)
    tperf = _perf((tpos * d).replace([np.inf, -np.inf], np.nan))
    return {
        "mr": {"source": "mean_reversion", "label": "Mean reversion", "ref": "Gatev et al. (2006)", "signal": zn,
               "signal_text": f"z {zn:+.2f} vs 1y" if zn is not None else "—",
               "side": None if zn is None or abs(zn) < 1 else ("short" if zn > 0 else "long"),
               "strength": None if zn is None else float(np.tanh(-zn / 2)), **perf},
        "trend": {"source": "spread_trend", "label": "Spread trend 3m", "ref": "Hurst et al. (2017)",
                  "signal": float(trend) if pd.notna(trend) else None,
                  "signal_text": f"{trend:+.2f} over 3m" if pd.notna(trend) else "—",
                  "side": None if pd.isna(trend) else ("long" if trend > 0 else "short"),
                  "strength": None if pd.isna(trend) or d.std() == 0 else float(np.tanh(trend / (d.std() * math.sqrt(63)))),
                  **tperf},
    }


def score(row: dict) -> float:
    """Ranking score: today's signal strength times the historical Sharpe ratio when it was positive."""
    sr = row.get("sharpe") or 0.0
    st = abs(row.get("strength") or 0.0)
    return float(st * max(sr, 0.0))
