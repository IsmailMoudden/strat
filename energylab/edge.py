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
instrument, net of costs: annualised Sharpe ratio over the full history, the last three years and each half
of the sample, hit rate, turnover and the Sharpe lost to costs. Returns are daily on Yahoo's continuous
front-month series. Roll days are removed from every leg: the jump of a continuous series when the front
contract changes is not a return anyone earns, and on spreads it is large enough to fake an edge (the
mean-reversion rule on cracks looked like a 0.7 Sharpe until roll days were taken out). Positions are taken
at the close after the signal (no look-ahead) and scaled to constant volatility. Costs are one-way, as a
fraction of price (half spread, fees and slippage on a liquid front month, ``COST``), charged on every change
of position and on every roll. With dozens of rules tested at once, a few |t| > 2 are expected by chance,
so the server also reports a Holm-adjusted p-value across all rows. A historical Sharpe ratio is a
description of the past on one instrument, with wide error bands (about +/- 2 / sqrt(years)), not a forecast.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from energylab.contracts import future_expiry
from energylab.stochastic import clean_returns

DAYS = 252
TARGET_VOL = 0.10

# one-way trading cost as a fraction of price: half the bid-ask, exchange and broker fees and some slippage
# for a few lots in the front month (CL trades a 1-cent market on ~$75, so ~1.3bp half spread + fees).
COST = {"CL": 2e-4, "BZ": 2.5e-4, "HO": 3e-4, "RB": 3e-4, "NG": 5e-4, "TTF": 8e-4}
DEFAULT_COST = 4e-4


def roll_days(index: pd.DatetimeIndex, symbols) -> pd.DatetimeIndex:
    """First trading day after each futures expiry of any of ``symbols``: the days a continuous front series
    jumps from one contract to the next."""
    idx = pd.DatetimeIndex(index)
    if not len(idx):
        return idx
    out = set()
    for sym in symbols:
        for y in range(idx[0].year - 1, idx[-1].year + 2):
            for m in range(1, 13):
                try:
                    e = pd.Timestamp(future_expiry(sym, y, m))
                except Exception:  # noqa: BLE001 - unknown product: no roll calendar
                    continue
                pos = idx.searchsorted(e, side="right")
                if 0 < pos < len(idx):
                    out.add(idx[pos])
    return pd.DatetimeIndex(sorted(out))


def front_month(index: pd.DatetimeIndex, symbol: str) -> pd.Series:
    """Delivery month (year * 12 + month - 1) of the front contract of ``symbol`` on each date: the first
    contract whose last trading day is on or after the date (a continuous series rolls the day after)."""
    idx = pd.DatetimeIndex(index)
    exp = []
    for y in range(idx[0].year - 1, idx[-1].year + 3):
        for m in range(1, 13):
            exp.append((pd.Timestamp(future_expiry(symbol, y, m)), y * 12 + m - 1))
    exp.sort()
    days = np.array([e[0].value for e in exp])
    months = np.array([e[1] for e in exp])
    pos = np.searchsorted(days, idx.values.astype("datetime64[ns]").astype(np.int64), side="left")
    return pd.Series(months[np.clip(pos, 0, len(months) - 1)], index=idx)


def leg_fronts(index: pd.DatetimeIndex, symbols) -> pd.DataFrame:
    """Front delivery month of each leg (columns) on each date; legs without an expiry calendar are left out."""
    idx = pd.DatetimeIndex(index)
    cols = {}
    for sym in symbols:
        try:
            cols[sym] = front_month(idx, sym)
        except Exception:  # noqa: BLE001 - no expiry calendar for this product
            continue
    return pd.DataFrame(cols, index=idx)


def comparable_days(index: pd.DatetimeIndex, symbols) -> tuple[pd.Series, dict[str, int]]:
    """Dates when a spread of continuous front series compares its legs at their usual delivery-month
    offset, and that offset (months after the first leg). Front contracts roll on different days, so for
    part of each month the legs drift to another offset (late in the month WTI has rolled to the next
    month while RBOB and ULSD have not); on those days the level is not comparable with the rest."""
    f = leg_fronts(index, symbols)
    if f.shape[1] < 2:
        return pd.Series(True, index=pd.DatetimeIndex(index)), {c: 0 for c in f.columns}
    off = f.sub(f.iloc[:, 0], axis=0)
    key = off.astype(str).agg(",".join, axis=1)
    mode = key.mode().iloc[0]
    offsets = dict(zip(f.columns, (int(v) for v in mode.split(",")), strict=True))
    return key.eq(mode), offsets


def roll_adjust(s: pd.Series, symbols) -> pd.Series:
    """Back-adjusted spread: the change on roll days of any leg is set to zero and the level rebuilt so that
    the last value is today's actual spread. Signals and P&L computed on it see no roll jumps."""
    s = s.dropna()
    d = s.diff().fillna(0.0)
    d[d.index.isin(roll_days(s.index, symbols))] = 0.0
    adj = d.cumsum()
    return adj - adj.iloc[-1] + s.iloc[-1] if len(adj) else adj


def _sharpe(pnl: pd.Series) -> float | None:
    x = pnl.dropna()
    if len(x) < 120 or x.std() == 0:
        return None
    return float(x.mean() / x.std() * math.sqrt(DAYS))


def _perf(gross: pd.Series, cost: pd.Series | None = None, pos: pd.Series | None = None) -> dict:
    """Performance of a daily P&L stream, net of ``cost`` (same index), with the gross Sharpe for reference."""
    g = gross.replace([np.inf, -np.inf], np.nan)
    c = (cost if cost is not None else pd.Series(0.0, index=g.index)).reindex(g.index).fillna(0.0)
    live = g.notna() & (g != 0)
    x = (g - c)[live]
    recent = x[x.index >= x.index[-1] - pd.DateOffset(years=3)] if len(x) else x
    years = len(x) / DAYS
    sr = _sharpe(x)
    half = len(x) // 2
    turnover = None
    if pos is not None:
        p = pos.replace([np.inf, -np.inf], np.nan).reindex(x.index)
        lev = p.abs().mean()
        turnover = float(p.diff().abs().sum() / lev / years) if years > 0 and lev and lev > 0 else None
    sg = _sharpe(g[live])
    return {"sharpe": sr, "sharpe_gross": sg, "cost_drag": (sg - sr) if sr is not None and sg is not None else None,
            "sharpe_3y": _sharpe(recent), "sharpe_h1": _sharpe(x.iloc[:half]), "sharpe_h2": _sharpe(x.iloc[half:]),
            "hit": float((x > 0).mean()) if len(x) else None, "turnover": turnover,
            "years": years, "se": 1 / math.sqrt(years) if years > 0 else None,
            "t_stat": sr * math.sqrt(years) if sr is not None else None,
            "equity": (x.cumsum()).resample("W").last().dropna() if len(x) else pd.Series(dtype=float)}


def _costs(pos: pd.Series, unit_cost, rolls: pd.DatetimeIndex) -> pd.Series:
    """Cost of trading ``pos``: |change| x one-way cost every day, plus |position| x cost on roll days
    (rolling is a calendar-spread trade, roughly one one-way cost)."""
    p = pos.replace([np.inf, -np.inf], np.nan).fillna(0.0)
    uc = unit_cost if isinstance(unit_cost, pd.Series) else pd.Series(unit_cost, index=p.index)
    uc = uc.reindex(p.index).ffill().bfill()
    roll = pd.Series(p.index.isin(rolls), index=p.index).astype(float)
    return (p.diff().abs().fillna(0.0) + p.abs() * roll) * uc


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
    cost = COST.get(symbol, DEFAULT_COST)
    rolls = roll_days(r.index, [symbol])
    rows = []

    def perf(pos: pd.Series) -> dict:
        return _perf(pos * r, _costs(pos, cost, rolls), pos)

    # cumulative clean return is the right momentum input: price levels include roll gaps
    cum = r.cumsum()
    for key, label, look, skip, ref in (("tsmom_12_1", "Trend 12-1m", 252, 21, "Moskowitz, Ooi & Pedersen (2012)"),
                                        ("trend_3m", "Trend 3m", 63, 0, "Hurst, Ooi & Pedersen (2017)")):
        sig = cum.shift(skip) - cum.shift(look)
        pos = np.sign(sig).shift(1) * scale
        stats = perf(pos)
        now = float(sig.iloc[-1]) if len(sig) and pd.notna(sig.iloc[-1]) else None
        rows.append({"source": key, "label": label, "ref": ref, "signal": now,
                     "signal_text": f"{now * 100:+.1f}% past return" if now is not None else "—",
                     "side": None if now is None else ("long" if now > 0 else "short"),
                     "strength": None if now is None else float(np.tanh(now / (r.std() * math.sqrt(look)))),
                     **stats})

    # carry: monthly proxy from roll gaps, applied over the following month
    rr = roll_returns(px, symbol)
    if len(rr) > 24:
        c = -rr * 12
        carry_hist = c.reindex(r.index.union(c.index)).ffill(limit=30).reindex(r.index)
        stats = perf(np.sign(carry_hist).shift(1) * scale)
    else:
        stats = _perf(pd.Series(dtype=float))
    rows.append({"source": "carry", "label": "Carry (roll yield)", "ref": "Koijen et al. (2018)",
                 "signal": carry_now,
                 "signal_text": f"{carry_now * 100:+.1f}%/yr roll yield" if carry_now is not None else "—",
                 "side": None if carry_now is None else ("long" if carry_now > 0 else "short"),
                 "strength": None if carry_now is None else float(np.tanh(carry_now / 0.15)),
                 **stats})

    # seasonality: same-calendar-month mean of previous years only
    monthly = r.groupby([r.index.year, r.index.month]).sum()
    monthly.index.names = ["y", "m"]
    mframe = monthly.unstack("m")
    exp_mean = mframe.expanding(min_periods=5).mean().shift(1)  # by year: uses years strictly before
    day_sig = pd.Series([exp_mean.at[d.year, d.month] if d.year in exp_mean.index and d.month in exp_mean.columns
                         else np.nan for d in r.index], index=r.index)
    stats = perf(np.sign(day_sig) * scale)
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
                 **stats})
    return rows


def spread_source(s: pd.Series, window: int = 252, symbols=(), unit_cost: pd.Series | float = 0.0) -> dict:
    """Mean reversion and 3-month trend of a spread. ``symbols`` are the legs' products: their roll days are
    taken out of the series first (see ``roll_adjust``). ``unit_cost`` is the one-way cost of trading one
    unit of the spread, in spread price units (sum over legs of |coefficient| x cost x price).

    Mean reversion: position -z/2 capped at +/-1 (in units of spread change volatility), from the 1-year
    rolling z-score at the previous close. Trend: sign of the 3-month change."""
    raw = s.dropna()
    s = roll_adjust(raw, symbols) if symbols else raw
    rolls = roll_days(s.index, symbols) if symbols else pd.DatetimeIndex([])
    d = s.diff()
    mean = s.rolling(window, min_periods=120).mean()
    sd = s.rolling(window, min_periods=120).std()
    z = (s - mean) / sd
    unit = d.rolling(60, min_periods=40).std().shift(1) * math.sqrt(DAYS)
    pos = ((-(z / 2).clip(-1, 1)).shift(1) * (TARGET_VOL / unit)).replace([np.inf, -np.inf], np.nan)
    perf = _perf(pos * d, _costs(pos, unit_cost, rolls), pos)
    zn = float(z.iloc[-1]) if len(z) and pd.notna(z.iloc[-1]) else None
    trend = s.diff(63).iloc[-1] if len(s) > 63 else np.nan
    tpos = (np.sign(s.diff(63)).shift(1) * (TARGET_VOL / unit)).replace([np.inf, -np.inf], np.nan)
    tperf = _perf(tpos * d, _costs(tpos, unit_cost, rolls), tpos)
    return {
        "mr": {"source": "mean_reversion", "label": "Mean reversion", "ref": "Gatev et al. (2006)", "signal": zn,
               "signal_text": f"z {zn:+.2f} vs 1y (roll-adjusted)" if zn is not None else "—",
               "side": None if zn is None or abs(zn) < 1 else ("short" if zn > 0 else "long"),
               "strength": None if zn is None else float(np.tanh(-zn / 2)), **perf},
        "trend": {"source": "spread_trend", "label": "Spread trend 3m", "ref": "Hurst et al. (2017)",
                  "signal": float(trend) if pd.notna(trend) else None,
                  "signal_text": f"{trend:+.2f} over 3m" if pd.notna(trend) else "—",
                  "side": None if pd.isna(trend) else ("long" if trend > 0 else "short"),
                  "strength": None if pd.isna(trend) or d.std() == 0 else float(np.tanh(trend / (d.std() * math.sqrt(63)))),
                  **tperf},
    }


def holm(rows: list[dict]) -> None:
    """Two-sided p-value of each row's net t-stat and its Holm-Bonferroni adjustment across all rows (in place).
    ``significant`` means it survives the adjustment at 5%."""
    ps = []
    for i, r in enumerate(rows):
        t = r.get("t_stat")
        if t is not None and np.isfinite(t):
            p = math.erfc(abs(t) / math.sqrt(2))
            r["p_value"] = p
            ps.append((p, i))
        else:
            r["p_value"] = r["p_adj"] = None
            r["significant"] = False
    ps.sort()
    m, run = len(ps), 0.0
    for k, (p, i) in enumerate(ps):
        run = max(run, min(1.0, (m - k) * p))
        rows[i]["p_adj"] = run
        rows[i]["significant"] = bool(run < 0.05 and (rows[i].get("sharpe") or 0) > 0)


def score(row: dict) -> float:
    """Ranking score: today's signal strength times the net historical Sharpe ratio when it was positive,
    halved unless the rule paid in both halves of the sample."""
    sr = row.get("sharpe") or 0.0
    st = abs(row.get("strength") or 0.0)
    stable = (row.get("sharpe_h1") or 0) > 0 and (row.get("sharpe_h2") or 0) > 0
    return float(st * max(sr, 0.0) * (1.0 if stable else 0.5))
