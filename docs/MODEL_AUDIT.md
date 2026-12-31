# Models removed from the platform

These models were taken off every screen after the walk-forward audit in `research/model_audit.py`.
The full numbers are in `research/results/model_audit.json`.

The audit covered 9 roll-adjusted spreads and 5 products (CL, BZ, HO, RB, NG) over 2017-2026. Every
forecast was fitted only on data available before the date it predicts. A model stayed on screen only if
it beat the obvious benchmark out of sample: no change for a spread, a random walk for a price, or 20-day
realized vol for vol.

The code stays in the repo so the audit can be rerun and the models reused in research. None of them
appears in the UI, the monitor cards, the API responses or the agents' tools.

| Model | Claim | Out-of-sample result | Code |
|---|---|---|---|
| Ornstein-Uhlenbeck fit, 20-day projection and s-score | Where a spread drifts and how fast | R² of -9% against a zero forecast, right sign 50% of the time; worse than saying nothing on every spread | `energylab/monitor/models.py` (`ou_fit`) |
| "Mean-reverting" label from ADF (p < 0.10) or variance ratio (< 0.9) | Which stretched spreads will revert | Stretched spreads with that label moved -0.05 sd towards the mean over 20 days (t -0.3): no reversion | `energylab/monitor/stats.py` (`adf`, `engle_granger`) |
| Variance ratio VR(10) and Hurst exponent | Whether to fade or follow a move | The next 10 days continued the last 10 by about +0.08 sd whatever they said (VR < 0.9: +0.09, VR > 1.1: +0.08) | `energylab/monitor/models.py` (`variance_ratio`, `hurst`) |
| Gaussian-mixture vol regimes | Calm, normal or stressed market | Adding the stressed-state probability to 20-day realized vol made next-month vol forecasts worse on all 5 products (R² -1% to -3%) | `energylab/monitor/ml.py` |
| Isolation Forest anomaly score | Whether today is unusual | No information on next-month vol beyond realized vol (R² -1% to -9%); its data-quality role is gone since roll days are removed | `energylab/monitor/models.py`, `energylab/monitor/ml.py` |
| AR(1) mean reversion on log prices, and its Monte Carlo | Where the outright price reverts to | Its 21-day forecast lost to a random walk on all 5 products (R² -4% to -7%) | `energylab/stochastic.py` (`fit_ou_log`) |
| Markov switching, 2 regimes | Probability of the stressed regime and its persistence | Inconclusive: 33 walk-forward fits on CL, Diebold-Mariano t -0.6. Removed because it was not shown to be useful | `energylab/stochastic.py` (`fit_markov`) |

## What stayed

Descriptive readings are still on screen: z-scores, the 5-year seasonal range, half-life, the Kalman hedge
ratio, GARCH, Student-t and Merton fits with their AIC ranking, Monte Carlo, and the Schwartz curve fit.
These describe where things stand; none of them claims to forecast.

## Leads from the audit that did not hold

On spreads, a 10-day move tended to continue over the next 10 days (t ≈ 2.5 to 3). The guarded signal
tester (`energylab/agents/signals.py`) then tested it with costs: on the 3-2-1 crack, the Sharpe went from
+0.15 gross to -0.11 net, so the lead does not survive costs.

## Research results that were rejected

These are in `docs/research_agents/05_resultats.md` and are not on any screen:

- Gasoline-to-diesel seasonal rotation: the futures curve already prices 65 to 95% of the move at entry.
- Spikes in the oil geopolitical risk index (AI-GPR): no effect on prices (|t| < 0.8), and no gain for the
  vol forecast once the OVX is known.
- Short vol filtered on "OVX high and falling": the filter does not work.
