"""Test HAR as a risk-sizing signal, never as a directional predictor."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from spot_signals import series
from volatility import SERIES, forecast


def summarize(price_ret, position, cost):
    turn = np.abs(np.diff(np.r_[0, position]))
    turn[-1] += abs(position[-1])
    net = price_ret * position - cost * turn
    nav = np.r_[1., np.cumprod(1 + net)]
    drawdown = nav / np.maximum.accumulate(nav) - 1
    return {"n": len(net), "avg_exposure": round(float(np.mean(position)), 6),
            "total_return": round(float(nav[-1] - 1), 6),
            "ann_vol": round(float(np.std(net, ddof=1) * np.sqrt(252/5)), 6),
            "sharpe_zero_rf": round(float(np.mean(net) / np.std(net, ddof=1) * np.sqrt(252/5)), 6),
            "max_drawdown_sampled": round(float(drawdown.min()), 6),
            "total_turnover": round(float(turn.sum()), 6)}


def run(csv, lag, cost):
    p = series(csv, "DDFUELNYH")
    p = p[p > 0]
    var = forecast(p.index, p.to_numpy(), horizon=5, lag=lag, stride=5)
    var = var.pivot(index="origin", columns="model", values="forecast")
    r = (p.shift(-5) / p - 1).loc[var.index].to_numpy()
    signals = {"fixed_100pct": np.ones(len(r))}
    for label in ("log-HAR", "EWMA94", "RV22"):
        w = np.clip(.20 / np.sqrt(252 * var[label].to_numpy()), 0, 1)
        signals[label] = w
        # Ex-post comparison controls for average exposure; not a prospective benchmark.
        signals[f"constant_matched_{label}"] = np.full(len(r), w.mean())
    return {label: summarize(r, w, cost) for label,w in signals.items()}


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--csv", default=SERIES)
    a.add_argument("--out", type=Path, default=Path("risk_signal_metrics.json"))
    a = a.parse_args()
    data = [{"lag_prints": lag, "cost_rate": cost, "risk_target": .20, "results": run(a.csv, lag, cost)}
            for lag in [5,7,10] for cost in [.001,.0025]]
    a.out.write_text(json.dumps(data, indent=2)+"\n")


if __name__ == "__main__":
    main()
