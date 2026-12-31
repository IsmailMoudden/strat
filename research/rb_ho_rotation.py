"""Test 3: does the gasoline-vs-diesel seasonal rotation pay on futures, or is it already in the curve?

Spot finding (research agent, FRED spot 2008-2026): the gasoline crack minus the diesel crack falls from August
to November and rises from January to April. On spot that is partly mechanical (RBOB switches from summer to
winter grade in the autumn and back in spring) and the futures curve knows the calendar. The tradeable question
is whether a *fixed* contract's RB - HO spread moves in the season's direction between entry and expiry.

Spread S_M(t) = 42 x (RB_M - HO_M) in USD/bbl for delivery month M; RB and HO expire on the same day, so the
EIA ranks line up month by month (energylab.rolled.contract_prices). Each year:
  autumn  short S on the November contract (winter grade throughout) from the first trading day of August to
          the contract's last trading day; variants: December contract, entries mid-July and mid-August
  spring  long S on the May contract (summer grade throughout) from the first trading day of January to the
          contract's last trading day; variants: June contract from February, entries mid-January and February
          (EIA has ranks 1-4 only, so a contract enters the data four months before it expires)
For comparison, "front" is the same window measured on the rolling front contract (what a spot chart shows):
the gap front - fixed is the part of the seasonal move the curve had already priced at entry.
Cost: 0.10 USD/bbl per round trip of the spread. Years: EIA coverage (RB from Oct 2005 to Apr 2024).

Run: python -m research.rb_ho_rotation   (writes research/results/rb_ho_rotation.json)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from energylab import evaluation as ev
from energylab.rolled import contract_prices, month_label

COST = 0.10
OUT = Path(__file__).resolve().parent / "results" / "rb_ho_rotation.json"

# name: (sign of the trade, delivery month, delivery-year offset vs entry year, entry (month, day))
VARIANTS = {
    "autumn_nov_aug1": (-1, 11, 0, (8, 1)),
    "autumn_dec_aug1": (-1, 12, 0, (8, 1)),
    "autumn_nov_jul15": (-1, 11, 0, (7, 15)),
    "autumn_nov_aug15": (-1, 11, 0, (8, 15)),
    "spring_may_jan1": (+1, 5, 0, (1, 1)),
    "spring_jun_feb1": (+1, 6, 0, (2, 1)),
    "spring_may_feb1": (+1, 5, 0, (2, 1)),
    "spring_may_jan15": (+1, 5, 0, (1, 15)),
}
PRIMARY = ("autumn_nov_aug1", "spring_may_jan1")


def spreads() -> tuple[pd.DataFrame, pd.Series]:
    rb, ho = contract_prices("RB"), contract_prices("HO")
    cols = rb.columns.intersection(ho.columns)
    idx = rb.index.intersection(ho.index)
    s = 42.0 * (rb.loc[idx, cols] - ho.loc[idx, cols])
    front = s.apply(lambda row: row.dropna().iloc[0] if row.notna().any() else np.nan, axis=1)
    return s, front


def trades(s: pd.DataFrame, front: pd.Series, sign: int, month: int, year_off: int, entry_md) -> pd.DataFrame:
    rows = []
    for y in range(s.index[0].year, s.index[-1].year + 1):
        m = (y + year_off) * 12 + month - 1
        if m not in s.columns:
            continue
        col = s[m].dropna()
        entry_day = pd.Timestamp(y, *entry_md)
        after = col.index[col.index >= entry_day]
        if not len(after) or after[0] - entry_day > pd.Timedelta(days=7):
            continue
        t0, t1 = after[0], col.index[-1]  # last observation of the contract = its last trading day
        if t1 <= t0 or t1 - t0 < pd.Timedelta(days=30) or t1 >= s.index[-1] - pd.Timedelta(days=3):
            continue  # contract still trading at the end of the data: incomplete
        fixed = sign * (col.loc[t1] - col.loc[t0])
        fr = sign * (front.loc[t1] - front.loc[t0])
        rows.append({"year": y, "contract": month_label("RB", m), "entry": str(t0.date()), "exit": str(t1.date()),
                     "entry_spread": round(float(col.loc[t0]), 2), "entry_front": round(float(front.loc[t0]), 2),
                     "pnl": round(float(fixed - COST), 2), "front_move": round(float(fr), 2)})
    return pd.DataFrame(rows)


def summarize(t: pd.DataFrame) -> dict:
    p = t["pnl"].to_numpy()
    mt = ev.mean_test(p)
    signs = int((p > 0).sum())
    # exact two-sided sign test
    from math import comb
    n = len(p)
    k = max(signs, n - signs)
    sign_p = min(1.0, 2 * sum(comb(n, j) for j in range(k, n + 1)) / 2**n) if n else float("nan")
    return {"years": n, "mean": round(mt["mean"], 2), "median": round(mt["median"], 2), "t": round(mt["t"], 2),
            "p": round(mt["p"], 4), "wins": f"{signs}/{n}", "sign_test_p": round(sign_p, 4),
            "front_move_mean": round(float(t["front_move"].mean()), 2),
            "priced_in_share": round(float(1 - t["pnl"].add(COST).mean() / t["front_move"].mean()), 2)
            if t["front_move"].mean() else None,
            "worst": round(float(t["pnl"].min()), 2), "halves": [round(float(h.mean()), 2) for h in
                                                                  np.array_split(t["pnl"].to_numpy(), 2)]}


def main() -> dict:
    s, front = spreads()
    res = {"variants": {}, "trades": {}}
    for name, (sign, month, yoff, md) in VARIANTS.items():
        t = trades(s, front, sign, month, yoff, md)
        res["variants"][name] = summarize(t)
        res["trades"][name] = t.to_dict("records")
    names = list(res["variants"])
    for n, padj in zip(names, ev.holm([res["variants"][n]["p"] for n in names]), strict=True):
        res["variants"][n]["holm_p"] = round(padj, 4)
    res["primary"] = list(PRIMARY)
    res["notes"] = ("USD/bbl per spread (1 RB lot vs 1 HO lot = 42,000 gal each: x1000 for USD); P&L net of "
                    f"{COST} USD/bbl; HO is No. 2 heating oil before the 2013 ULSD respecification")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=2))
    return res


if __name__ == "__main__":
    r = main()
    for name, v in r["variants"].items():
        star = "*" if name in r["primary"] else " "
        print(f"{star}{name:18s} n {v['years']:2d} mean {v['mean']:+6.2f} med {v['median']:+6.2f} t {v['t']:+5.2f} "
              f"holm {v['holm_p']:.3f} wins {v['wins']:>5s} sign_p {v['sign_test_p']:.3f} | front move "
              f"{v['front_move_mean']:+6.2f} priced-in {v['priced_in_share']} worst {v['worst']:+6.2f} "
              f"halves {v['halves']}")
    print()
    for name in r["primary"]:
        print(name)
        print(pd.DataFrame(r["trades"][name])[["year", "contract", "entry", "exit", "entry_spread",
                                               "entry_front", "pnl", "front_move"]].to_string(index=False))
