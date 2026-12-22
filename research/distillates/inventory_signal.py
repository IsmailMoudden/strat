"""Test lagged seasonal inventory-change signals on weekly NYH ULSD–WTI."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from spot_signals import END, FRED, START, series

EIA = "https://www.eia.gov/dnav/pet/hist_xls/"


def inventory(file):
    d = pd.read_excel(file, sheet_name="Data 1", skiprows=2).dropna()
    return pd.Series(d.iloc[:, 1].astype(float).to_numpy(),
                     index=pd.DatetimeIndex(d.iloc[:, 0])).sort_index().loc[:END]


def standardized_change(stocks):
    change = stocks.diff()
    # Compare each weekly print with its corresponding season in five past years.
    residual = pd.Series(np.nan, index=stocks.index)
    for d in stocks.index:
        neighbours = []
        for yr in range(1, 6):
            past = d - pd.DateOffset(years=yr)
            neighbours.extend(change.loc[past-pd.Timedelta(days=14):past+pd.Timedelta(days=14)].dropna())
        if len(neighbours) >= 20:
            residual.loc[d] = change.loc[d] - np.median(neighbours)
    scale = residual.rolling(52, min_periods=52).std().shift(1)
    return residual / scale.replace(0, np.nan)


def estimate(marks, z, lag, cost):
    # Relative to actual execution mark, not a Friday label on a holiday.
    asof = marks.index - pd.Timedelta(days=lag)
    used = z.reindex(asof, method="ffill")
    pos = -np.sign(used.to_numpy()) * (np.abs(used.to_numpy()) > .5)
    frame = pd.DataFrame({"pos": pos, "move": marks.diff().shift(-1)}, index=marks.index)
    frame = frame.loc[START:].dropna()
    turnover = frame.pos.diff().abs()
    turnover.iloc[0] = abs(frame.pos.iloc[0])
    turnover.iloc[-1] += abs(frame.pos.iloc[-1])
    gross = frame.pos * frame.move
    net = gross - cost * turnover
    eq = np.r_[0, net.cumsum()]
    return {"n": len(net), "first_mark": str(net.index[0].date()), "last_entry_mark": str(net.index[-1].date()),
            "gross_usd_per_bbl_unit": round(float(gross.sum()), 5), "net_usd_per_bbl_unit": round(float(net.sum()), 5),
            "sharpe": round(float(np.sqrt(52)*net.mean()/net.std()), 5),
            "always_long_net_usd_per_bbl_unit": round(float(frame.move.sum() - 2 * cost), 5),
            "max_dd_usd_per_bbl_unit": round(float((eq-np.maximum.accumulate(eq)).min()),5),
            "nonflat_fraction": round(float((frame.pos != 0).mean()),5),
            "net_by_year": net.groupby(net.index.year).sum().round(5).to_dict()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--diesel", default=FRED+"DDFUELNYH")
    p.add_argument("--wti", default=FRED+"DCOILWTICO")
    p.add_argument("--us", default=EIA+"WDISTUS1w.xls")
    p.add_argument("--east", default=EIA+"WDISTP11w.xls")
    p.add_argument("--out", type=Path, default=Path("inventory_metrics.json"))
    a = p.parse_args()
    joined = pd.concat([series(a.diesel,"DDFUELNYH"),series(a.wti,"DCOILWTICO")],axis=1).dropna()
    q = 42*joined.DDFUELNYH-joined.DCOILWTICO
    # Keep only complete calendar weeks, and retain the actual last common price date.
    q = q[q.index.to_period("W-FRI").end_time.normalize() <= pd.Timestamp(END)]
    marks = q.groupby(q.index.to_period("W-FRI")).tail(1)
    scenarios = []
    for source, path in [("PADD1", a.east), ("US", a.us)]:
        z = standardized_change(inventory(path))
        for lag in [14,21]:
            for c in [.15,.30]:
                scenarios.append({"source":source,"publication_delay_calendar_days":lag,
                                  "cost_usd_per_turnover_unit":c,**estimate(marks,z,lag,c)})
    a.out.write_text(json.dumps(scenarios,indent=2)+"\n")


if __name__ == "__main__":
    main()
