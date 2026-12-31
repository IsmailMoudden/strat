"""Test 4: oil geopolitical-risk spikes: do prices fade after threats and hold after acts? Is vol overpriced?

Claim (research card 04-f3/f4): geopolitical news moves oil on impact but does not drift, unless supply is
actually hit; the AI-GPR oil index splits coverage into threats and acts.

Events: the 5-day mean of GPR_OIL (lagged one trading day, so it is known before the close) rises above its
trailing one-year 95th percentile, at most one event per 21 trading days. An event is "threat" if the 5-day
GPR_OIL_THREATS exceeds GPR_OIL_ACTS, else "act". Around each event, on the roll-clean front CL position:
  run-up   log return over the 5 days up to the event
  post_h   log return over t+1 .. t+h, h = 1, 5, 10, 21, minus the sample's mean h-day return
  rv       21-day realized vol after vs before the event
From 2007 also the 21-day variance-swap P&L sold at OVX (as in research/vrp_conditional.py) on event days
vs all days. Events do not overlap (21-day gap), so plain t-stats; Holm across the tests listed in `res`.

Run: python -m research.gpr_oil   (writes research/results/gpr_oil.json)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from energylab import evaluation as ev
from energylab.data.gpr import ai_gpr_daily
from energylab.rolled import realized_vol, rolled
from research.vrp_conditional import build as vrp_build

HORIZONS = (1, 5, 10, 21)
GAP = 21
OUT = Path(__file__).resolve().parent / "results" / "gpr_oil.json"


def events(cl: pd.DataFrame, gpr: pd.DataFrame) -> pd.DataFrame:
    g = gpr[["GPR_OIL", "GPR_OIL_THREATS", "GPR_OIL_ACTS"]].rolling(5, min_periods=3).mean()
    g = g.reindex(cl.index, method="ffill").shift(1)  # known before the close of t
    thr = g["GPR_OIL"].rolling(252, min_periods=200).quantile(0.95).shift(1)
    hot = (g["GPR_OIL"] > thr).to_numpy()
    rows, last = [], -10**9
    for i in np.flatnonzero(hot):
        if i - last >= GAP:
            kind = "threat" if g["GPR_OIL_THREATS"].iloc[i] > g["GPR_OIL_ACTS"].iloc[i] else "act"
            rows.append((cl.index[i], i, kind, float(g["GPR_OIL"].iloc[i])))
            last = i
    return pd.DataFrame(rows, columns=["date", "pos", "kind", "gpr5"])


def main() -> dict:
    cl = rolled("CL")
    gpr = ai_gpr_daily()
    lr = np.log1p(cl["ret"].fillna(0.0)).to_numpy()
    cum = np.r_[0.0, np.cumsum(lr)]  # cum[i+1] = sum of lr[0..i]
    rv = realized_vol(cl["ret"], 21).to_numpy() * 100
    ev_df = events(cl, gpr)
    ev_df = ev_df[ev_df["pos"] + max(HORIZONS) < len(cl)]
    mean_h = {h: (cum[h:] - cum[:-h]).mean() for h in HORIZONS}
    p = ev_df["pos"].to_numpy()
    ev_df["runup5"] = cum[p + 1] - cum[p - 4]
    for h in HORIZONS:
        ev_df[f"post{h}"] = (cum[p + 1 + h] - cum[p + 1]) - mean_h[h]
    ev_df["rv_before"] = rv[p]
    ev_df["rv_after"] = rv[p + 21]
    vrp = vrp_build()["pnl"]
    ev_df["vrp_pnl"] = vrp.reindex(ev_df["date"]).to_numpy()

    res, tests = {"n_events": {}, "by_kind": {}}, []
    for kind in ("threat", "act", "all"):
        sub = ev_df if kind == "all" else ev_df[ev_df["kind"] == kind]
        res["n_events"][kind] = len(sub)
        row = {"runup5_pct": round(100 * sub["runup5"].mean(), 2)}
        for h in HORIZONS:
            m = ev.mean_test(sub[f"post{h}"])
            row[f"post{h}_pct"] = {"mean": round(100 * m["mean"], 2), "t": round(m["t"], 2), "p": m["p"],
                                   "pos": round(m.get("pos", float("nan")), 2)}
            if kind != "all":
                tests.append((kind, f"post{h}_pct", m["p"]))
        d = (sub["rv_after"] - sub["rv_before"]).dropna()
        row["rv_change_pts"] = round(float(d.mean()), 2)
        v = sub["vrp_pnl"].dropna()
        mv = ev.mean_test(v)
        row["vrp_pnl_on_events"] = {"n": len(v), "mean": round(mv["mean"], 2), "median": round(mv.get("median", 0), 2),
                                    "t": round(mv["t"], 2), "p": mv["p"]}
        if kind != "all":
            tests.append((kind, "vrp_pnl_on_events", mv["p"]))
        res["by_kind"][kind] = row
    adj = ev.holm([t[2] for t in tests])
    res["holm"] = {f"{k}:{name}": round(a, 4) for (k, name, _), a in zip(tests, adj, strict=True)}
    allv = vrp.dropna()
    res["vrp_pnl_all_days"] = {"mean": round(float(allv.mean()), 2), "median": round(float(allv.median()), 2)}
    res["sample"] = [str(cl.index[0].date()), str(min(cl.index[-1], gpr.index[-1]).date())]
    res["events"] = [{"date": str(r.date.date()), "kind": r.kind, "gpr5": round(r.gpr5),
                      "runup5": round(100 * r.runup5, 1), "post21": round(100 * r.post21, 1)}
                     for r in ev_df.itertuples()]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=2, default=float))
    return res


if __name__ == "__main__":
    r = main()
    print("events", r["n_events"], "sample", r["sample"])
    for k, row in r["by_kind"].items():
        print(f"\n{k}: runup5 {row['runup5_pct']:+.2f}%  rv change {row['rv_change_pts']:+.2f} pts  "
              f"vrp on events {row['vrp_pnl_on_events']}")
        for h in HORIZONS:
            x = row[f"post{h}_pct"]
            print(f"   post{h:2d} excess {x['mean']:+.2f}%  t {x['t']:+.2f}  up {x['pos']}")
    print("\nall-days vrp", r["vrp_pnl_all_days"])
    print("holm", r["holm"])
