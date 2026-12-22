"""Hypothetical price-only signals on paired NYH ULSD and Cushing WTI spot."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
END = "2026-12-15"
START = "2020-01-01"


def series(file, code):
    f = pd.read_csv(file)
    d = pd.to_datetime(f.iloc[:, 0])
    s = pd.Series(pd.to_numeric(f[code], errors="coerce").to_numpy(), index=d, name=code)
    return s.sort_index().dropna().loc[:END]


def measure(px, pos, per_turn):
    change = px.diff().shift(-1)
    pnl = pd.concat([pos.rename("pos"), change.rename("change")], axis=1).loc[START:].dropna()
    turn = pnl.pos.diff().abs()
    turn.iloc[0] = abs(pnl.pos.iloc[0])
    turn.iloc[-1] += abs(pnl.pos.iloc[-1])
    net = pnl.pos * pnl.change - per_turn * turn
    equity = np.r_[0, net.cumsum().to_numpy()]
    return {"n": len(net), "net_usd_per_bbl_unit": round(float(net.sum()), 5),
            "annualized_sharpe": round(float(np.sqrt(252) * net.mean() / net.std()), 5),
            "worst_drawdown_usd_per_bbl_unit": round(float((equity - np.maximum.accumulate(equity)).min()), 5),
            "net_by_year": net.groupby(net.index.year).sum().round(5).to_dict()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--diesel", default=FRED + "DDFUELNYH")
    p.add_argument("--wti", default=FRED + "DCOILWTICO")
    p.add_argument("--out", type=Path, default=Path("spot_signals_metrics.json"))
    args = p.parse_args()
    joint = pd.concat([series(args.diesel, "DDFUELNYH"), series(args.wti, "DCOILWTICO")], axis=1).dropna()
    q = 42 * joint.DDFUELNYH - joint.DCOILWTICO
    z = (q - q.rolling(60).mean()) / q.rolling(60).std()
    signals = {"long_crack": pd.Series(1., index=q.index), "trend20": np.sign(q.diff(20)),
               "trend60": np.sign(q.diff(60)), "reversal60": -np.sign(z) * (z.abs() > 1.5)}
    out = [{"lag_prints": lag, "cost_usd_per_position_unit_turnover": cost, "strategies":
            {k: measure(q, pos.shift(lag), cost) for k, pos in signals.items()}}
           for lag in [2,5,10] for cost in [.15,.30]]
    args.out.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
