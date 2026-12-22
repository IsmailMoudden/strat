# From a volatility forecast to two distinct decisions

## Tested: adjustable exposure on NYH ULSD spot

Use forecast variance strictly to size an independently specified direction.
For the proof of concept, direction is always long, and the allocation is
`min(1, 0.20 / forecast annualized vol)`. Hold for five observed prints
and rebalance, without leverage. The forecast sees data through five prints
before entry. The evaluation uses 347 nonoverlapping windows in 2020–2026,
10 bps of trading friction per unit of turnover, zero cash rate and assumed
spot marks. Start/end turnover included. Drawdown is sampled at the
five-print frequency, so intra-window losses may be larger.

| Allocation | Mean exposure | Annualized realized vol | Sharpe (zero cash rate) | Sampled drawdown |
| --- | ---: | ---: | ---: | ---: |
| Constant exposure matched to HAR (diagnostic, fitted ex post) | 55.3% | 27.9% | 0.39 | -46.5% |
| Log-HAR sizing | 55.3% | 23.3% | 0.38 | -43.1% |
| EWMA sizing | 56.1% | 23.7% | 0.42 | -44.2% |

Changing the assumed data lag changes the Sharpe ranking. Results at
5/7/10 prints and 10/25 bps are in risk_signal_metrics.json. This is evidence
that reducing size during expected high-volatility regimes can dampen risk,
not that HAR adds stable trading alpha or that a 20% target is achieved.
As a baseline for this research, prefer the simpler EWMA when measuring
strategy performance; keep HAR as a challenger. No spot mark is an
executable futures return.

```sh
python risk_signal.py
```

## Not backtested: buying or selling volatility relative to option prices

Define a research feature `spread = forecast_realized_variance - implied_variance`,
both annualized over the **same horizon and underlying futures contract**.
An ATM option's implied variance is a practical proxy, not a model-free
variance quote nor a complete straddle valuation. For a long-vol candidate,
test the call-and-put cost at the ask (same expiration, near-ATM strikes),
then test delta-hedged P&L with executable hedge prices, sell at the bid,
and include fees and exercise/roll rules. Compare to buying unconditionally
and to a simpler realized-volatility forecast. Require a buffer calibrated
using only prior observations; narrow/absent signals yield no trade.
A negative variance gap is not a short recommendation: it can compensate
for jump and liquidity risk. Begin with long/flat and monitor premium at risk.
A directional forecast is a separate model, not something a high variance
forecast provides.

### Matching products and data

- [ICE Heating Oil American-Style Options](https://www.ice.com/products/5029407/Heating-Oil-American-Style-Option):
  NYH hub; 1,000 barrels; underlying/hedge is the ICE Heating Oil Future
  (UHO). This is geographically closer than European gasoil but the spot
  and futures series remain distinct. [CME NY Harbor ULSD options](https://www.cmegroup.com/markets/energy/refined-products/heating-oil.settlements.options.html)
  are a second US comparison, and CME lists a 30-day Heating Oil CVOL.
  For CVOL comparisons refit over the corresponding horizon and compare
  against matching futures, not the 5-print spot forecast.
- [ICE Low Sulphur Gasoil American options](https://www.ice.com/products/225/Low-Sulphur-Gasoil):
  100 metric tonnes, separate European underlying; refit on the equivalent
  ICE contract-level settlement history. [ICE Micro Average Price Option](https://www.ice.com/products/82461697/Gasoil-Outright-Low-Sulphur-Gasoil-Micro-Average-Price-Option):
  10 tonnes, with payoff on an average, not a miniature vanilla option.
  Model realized and remaining fixings before trying to value its payoff.
- [ICE Report Center](https://www.ice.com/report-center) lists reports for
  settlements and volume/OI. [ICE commodity data product](https://developer.ice.com/fixed-income-data-services/catalog/ice-data-derivatives-commodity-energy-data)
  includes historical data and surfaces, some theoretical. Need licensed or
  otherwise authorized dated futures settlements and options bids/asks or
  trades by expiry/strike, plus volume/OI and fees. Contract listing does
  not establish tradable liquidity; settlement-only tests cannot validate
  executable fills. We have not verified chain coverage or bid/ask history
  and have not manufactured prices, an IV edge, or options performance.
