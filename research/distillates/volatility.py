"""Causal forecasting of 1- and 5-print realized variance from NYH ULSD spot."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

SERIES = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DDFUELNYH"
END = "2026-12-15"
START = "2020-01-01"
EPS = 1e-10


def trailing(x, w):
    return np.convolve(x, np.ones(w) / w, "full")[:len(x)]


def forecast(dates, prices, horizon, lag, stride=1):
    v = np.r_[0, np.diff(np.log(prices)) ** 2]
    rv22 = trailing(v, 22)
    ewma = np.zeros(len(v))
    for i in range(1, len(v)):
        ewma[i] = .94 * ewma[i-1] + .06 * v[i]
    y = trailing(v, horizon)[horizon:]
    trailing_features = np.stack([v, trailing(v, 5), rv22], axis=1)
    observed = np.maximum(np.arange(len(y)) - lag, 0)
    X = np.column_stack([np.ones(len(y)), np.log(trailing_features[observed] + EPS)])
    rows = []
    origins = np.flatnonzero(dates[:len(y)] >= pd.Timestamp(START))[::stride]
    for i in origins:
        cutoff = i - lag
        train = np.arange(30, cutoff - horizon + 1)
        assert train[-1] + horizon <= cutoff
        z = np.log(y[train] + EPS)
        b = np.linalg.lstsq(X[train], z, rcond=None)[0]
        correction = np.exp(z - X[train] @ b).mean()
        preds = [rv22[cutoff], ewma[cutoff], np.exp(X[i] @ b) * correction]
        rows.extend((dates[i], name, max(p, EPS), y[i])
                    for name, p in zip(["RV22", "EWMA94", "log-HAR"], preds))
    f = pd.DataFrame(rows, columns=["origin", "model", "forecast", "target"])
    f["qlike"] = np.log(f.forecast) + f.target / f.forecast
    f["vol_mae_pp"] = 100 * np.abs(np.sqrt(252 * f.forecast) - np.sqrt(252 * f.target))
    return f


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv", default=SERIES)
    p.add_argument("--out", default="volatility_metrics.json", type=Path)
    args = p.parse_args()
    data = pd.read_csv(args.csv)
    dates = data.columns[0]
    data[dates] = pd.to_datetime(data[dates])
    data["DDFUELNYH"] = pd.to_numeric(data["DDFUELNYH"], errors="coerce")
    data = data.dropna().sort_values(dates).drop_duplicates(dates)
    data = data[(data[dates] <= END) & (data.DDFUELNYH > 0)]
    d, x = pd.DatetimeIndex(data[dates]), data.DDFUELNYH.to_numpy()
    out = {"source": "FRED DDFUELNYH (EIA), latest revision, fixed end date", "observations": len(x),
           "first_print": str(d[0].date()), "last_print": str(d[-1].date()), "experiments": []}
    for h, l, stride in [(5,5,1), (5,0,1), (1,5,1), (5,7,5), (5,10,5)]:
        f = forecast(d, x, h, l, stride)
        paired = f.pivot(index="origin", columns="model", values="qlike")
        diff = paired["log-HAR"] - paired["RV22"]
        means = f.groupby("model")[["qlike", "vol_mae_pp"]].mean()
        out["experiments"].append({"horizon_prints": h, "delay_prints": l, "stride": stride,
            "n": len(paired), "first_origin": str(paired.index[0].date()), "last_origin": str(paired.index[-1].date()),
            "means": means.round(6).to_dict("index"),
            "har_minus_rv22_by_year": diff.groupby(diff.index.year).mean().round(6).to_dict()})
    args.out.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
