"""P&L statistics. Every value is a plain float/int or None (undefined), ready for json.dumps.

Sign convention: figures are signed P&L, so max_drawdown, VaR95 and ES95 are negative for a loss.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _num(x) -> float | None:
    x = float(x)
    return x if np.isfinite(x) else None


def summary(pnl: pd.Series, periods_per_year: int = 252) -> dict:
    """Statistics of a per-period P&L series (money, not returns).

    mean is per period; vol, sharpe and sortino are annualised with a zero risk-free rate; calmar is
    annualised mean P&L / |max_drawdown|; hit_rate counts only non-zero periods; kurtosis is excess.
    """
    s = pd.Series(pnl, dtype=float).dropna()
    x = s.to_numpy()
    n = len(x)
    keys = ("total", "mean", "vol", "sharpe", "sortino", "max_drawdown", "calmar", "hit_rate",
            "profit_factor", "VaR95", "ES95", "skew", "kurtosis")
    if n == 0:
        return {**dict.fromkeys(keys), "total": 0.0, "n": 0}
    ann = np.sqrt(periods_per_year)
    mean = x.mean()
    std = x.std(ddof=1) if n > 1 else np.nan
    if n > 1 and np.ptp(x) == 0:
        std = 0.0
    downside = np.sqrt(np.mean(np.minimum(x, 0.0) ** 2))
    equity = np.cumsum(x)
    max_dd = float(np.min(equity - np.maximum.accumulate(np.maximum(equity, 0.0))))
    gains, losses = x[x > 0].sum(), -x[x < 0].sum()
    active = x[x != 0]
    var = np.quantile(x, 0.05)
    values = {
        "total": x.sum(),
        "mean": mean,
        "vol": std * ann,
        "sharpe": mean / std * ann if std > 0 else np.nan,
        "sortino": mean / downside * ann if downside > 0 else np.nan,
        "max_drawdown": max_dd,
        "calmar": mean * periods_per_year / -max_dd if max_dd < 0 else np.nan,
        "hit_rate": np.mean(active > 0) if len(active) else np.nan,
        "profit_factor": gains / losses if losses > 0 else np.nan,
        "VaR95": var,
        "ES95": x[x <= var].mean(),
        "skew": s.skew() if std > 0 else np.nan,
        "kurtosis": s.kurt() if std > 0 else np.nan,
    }
    return {**{k: _num(values[k]) for k in keys}, "n": int(n)}


def trade_stats(trades: pd.DataFrame) -> dict:
    """Per-trade statistics from a DataFrame with a `pnl` column."""
    x = trades["pnl"].dropna().to_numpy(dtype=float) if "pnl" in trades else np.array([])
    pct = (5, 25, 50, 75, 95)
    if len(x) == 0:
        keys = ("hit_rate", "avg_win", "avg_loss", "mean", "worst", "best", *(f"p{p}" for p in pct))
        return {"n": 0, "total": 0.0, **dict.fromkeys(keys)}
    wins, losses = x[x > 0], x[x < 0]
    return {
        "n": int(len(x)),
        "total": float(x.sum()),
        "hit_rate": float(np.mean(x > 0)),
        "avg_win": float(wins.mean()) if len(wins) else None,
        "avg_loss": float(losses.mean()) if len(losses) else None,
        "mean": float(x.mean()),
        "worst": float(x.min()),
        "best": float(x.max()),
        **{f"p{p}": float(np.percentile(x, p)) for p in pct},
    }
