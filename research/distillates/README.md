# Distillates research: NYH ULSD volatility and diesel–WTI signals

**Decision:** use log-HAR as a candidate risk indicator, not as a directional trading strategy. Keep the spot crack signals in research. No strategy, order flow, model installation, or deployment is enabled by this research.

## Volatility forecast

Daily [New York Harbor ULSD spot](https://fred.stlouisfed.org/series/DDFUELNYH) (EIA via FRED); 5,145 observed prints from June 2006 through December 15, 2026. The forecast is of the next five prints' mean squared log return, not option implied volatility. Rolling 22-print variance and EWMA (lambda .94) are benchmarks. The log-HAR-style model uses lagged 1/5/22-print realized-variance features, expanding OLS, and a past-only retransformation correction. For each forecast date, the fit excludes any label whose last observation was unavailable at the assumed five-print information cutoff.

| Model | QLIKE (lower is better) | Annualized vol MAE (pp) |
| --- | ---: | ---: |
| 22-print rolling variance | -6.06070 | 16.42 |
| EWMA .94 | -6.09478 | 16.18 |
| Log-HAR-style | **-6.14550** | **15.13** |

1,734 forecast dates from January 2020 to December 8, 2026. QLIKE here is ln(predicted variance) + actual/predicted variance, so negative values are normal. The HAR difference versus the rolling benchmark is negative in each calendar year but much smaller after 2022. The QLIKE advantage survives 7- and 10-print delays with nonoverlapping five-print labels (347 forecasts, differences -0.0974 and -0.1093 versus rolling variance). This is a historical holdout with latest-vintage data and mechanical delays, not a verified vintage-by-vintage replay. No intraday realized vol, executable futures prices, option prices, or profit prediction.

## Directional signals on the spot crack

One matched barrel per leg; spread = 42 × ULSD USD/gallon – [Cushing WTI](https://fred.stlouisfed.org/series/DCOILWTICO) USD/barrel. Paper mark-to-mark P&L, with flat book at entry/exit boundaries and round-trip turnover costs; not a futures backtest. Pretend fills omit roll, margin, basis, real bid/ask, and capacity.

- On 1,737 common daily marks in the evaluation, 5-print signal delay, $0.15 per unit of turnover across both legs: 20-print trend +$27.12 per one-barrel leg, Sharpe 0.07; 60-print z-score reversal +$7.09, Sharpe 0.03; static long +$31.19, Sharpe 0.08. The same trend and reversal lose money at 2- and 10-print lags, and doubling costs makes all active price-only versions negative across delays. The 20-print momentum's 2026 gain was more than its cumulative P&L.
- Physical-data variant: weekly changes in [East Coast PADD 1 stocks](https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=WDISTP11&f=W) and [total US distillate stocks](https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=WDISTUS1&f=W), relative to the prior five years' same-season changes, scaled using past residuals. Draws larger than the historical norm go long, builds go short, neutral inside ±0.5 standard deviation. For each week's actual last common price date, only inventory prints dated at least 14 calendar days earlier are eligible; stress 21 days. These are intentionally conservative modeled lags, not archived release timestamps. [EIA release schedule](https://www.eia.gov/petroleum/supply/weekly/schedule.php).
- At 14 days and $0.15 friction (362 weekly intervals), PADD 1 returned **−$97.38/barrel-unit**; US total **−$126.10**; static long **+$33.01**. At 21 days PADD 1 flipped to **+$235.82**, with 2022 and 2026 contributing +$283.12 combined (all other years combined −$47.29); US total was −$0.84. The change in sign with one week's delay, geographic mismatch and concentration prevent a robust directional conclusion. Inventories here are published levels, not market-consensus surprises.

## Reproduce

Python 3.11+, NumPy, pandas and xlrd:

```sh
python -m pip install numpy pandas xlrd
python volatility.py
python spot_signals.py
python inventory_signal.py
```

Scripts download public series by default. Pin input data by passing local copies via the CLI flags and confirm the published `*_metrics.json`. Evaluation ends at December 15, 2026; releases may revise historic data. Thirty or fewer historical parameter combinations are not independent experiments; the sensitivity runs are diagnostics and not additional holdouts. Do not use the displayed P&Ls as realizable returns.

Next: replay historical vintage data from fixed publication times and test the volatility forecast on actual ULSD futures settlements, with explicit contract rolls. The first live-facing use, if verified, would be as a read-only risk input.
