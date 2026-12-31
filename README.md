# strat

Quantitative research on commodity relative value and volatility, and **energylab**: an open research lab for
energy futures and options-on-futures. Not a broker-connected trading system, not a signal service.

## energylab (v1)

Propose a trade; the lab structures it, prices it, shows every greek, the smile and skew, stresses it across
spot x vol x time, replays it historically, and an AI analyst (Claude) writes a research note using all of it.
In parallel, a monitor tracks cracks and spreads with causal statistics and ML diagnostics.

| Pillar | What it does | Code |
|---|---|---|
| Data lab | free data with a local cache: continuous and per-contract NYMEX futures (CL, BZ, HO, RB, NG), TTF, EURUSD, FRED, EIA, CFTC COT, ETF option chains (USO/UNG), energy news | `energylab/data/` |
| Pricing | Black-76 and Bachelier, greeks incl. vanna, volga, charm; implied vol | `energylab/pricing.py` |
| Vol | flat / parametric / SVI surfaces, smile tables, 25d/10d risk reversals and butterflies, ETF-chain proxy | `energylab/volsurface.py` |
| Trade analytics | leg valuation, money greeks, payoff at expiry and before, scenario grids, breakevens, P(profit) | `energylab/analytics.py` |
| Backtest | model-priced monthly replay of an option structure, signal backtests, P&L statistics | `energylab/backtest/` |
| Monitor | 3-2-1 / HO / RB cracks, Brent-WTI, TTF-HH, calendars; z-scores, seasonal z, half-life, flags, log-HAR vol (models removed after the audit: `docs/MODEL_AUDIT.md`) | `energylab/monitor/` |
| AI analyst | Claude parses free-text trades (structured outputs) and runs an analyst loop over the lab's tools | `energylab/ai/` |
| Interfaces | Streamlit app, CLI, MCP server (use the lab from Claude Code / Desktop) | `app/`, `energylab/cli.py`, `energylab/mcp_server.py` |

### Quick start

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e ".[all]"
(cd web && npm ci && npm run build)      # build the trading UI once (Node 20+)
energylab ui                             # trading UI on http://127.0.0.1:8600
energylab snapshot CL NG                 # curves + proxy vols
energylab monitor                        # spreads + flags
```

The trading UI (`web/`, React + TypeScript, served by the FastAPI app in `energylab/api/`) has five screens:

- **Struct**: a ticket line (`b 10 CLH27 85c`, `cs CLH27 80 90 x10`, `straddle h27 atm x10`, `? free text` via Claude),
  structure templates, an editable leg blotter with money greeks, a risk panel, and tabs for payoff (expiry / T+mid /
  today), spot × vol scenario matrix by horizon, greeks vs spot, smile with legs marked, backtest and the AI analyst.
- **Curves**: forward curves, ATM vol term structure, contract table, front-month candles.
- **Monitor**: cracks and spreads with z-scores, seasonal z, half-life and flags. What each model tells you: `docs/MODELS.md`. Models that failed the walk-forward audit are listed in `docs/MODEL_AUDIT.md`, not on screen.
- **News**: energy headlines from RSS and GDELT. **Data**: snapshot notes, method and limits, keyboard shortcuts.

Front-end development: `energylab ui --no-browser` in one terminal, `cd web && npm run dev` in another (Vite proxies
`/api` to port 8600). The older Streamlit page (`streamlit run app/lab.py`) still works.

AI features (optional; everything else works without them):

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
energylab analyze "buy CL March 80/90 call spread, sell the 70 put" -l Français
claude mcp add energylab -- "$(pwd)/.venv/bin/energylab" mcp   # expose the lab's tools to Claude Code
```

Model: `ENERGYLAB_MODEL` (default `claude-opus-5-6`), effort: `ENERGYLAB_EFFORT` (default `high`). Server-side refusal
fallbacks are enabled. Optional keys: `EIA_API_KEY` (EIA API v2). Cache: `$ENERGYLAB_HOME` (default `~/.energylab`),
`ENERGYLAB_OFFLINE=1` to use the cache only.

### Honest limits

- Free data is delayed and end-of-day; exchange options-on-futures quotes are **not** free. Vol surfaces are proxies
  (realized-vol HAR blend x IV/RV ratio, parametric skew, or USO/UNG ETF chains) unless you enter vols per leg.
- Backtests of option structures are **model-priced** on the continuous front month: no historical option quotes,
  calendar-spread risk not captured, roll jumps booked as P&L. They show how a *kind* of trade behaved, not fills.
- Expiry calendars are approximations without holiday calendars.
- The AI analyst can be wrong; it is instructed to cite tool numbers and state data limits. Research only.

Architecture and module contracts: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## Research findings: 22 December 2026

We explore whether economically related energy products show persistent price relationships that can support a systematic relative-value rule. Results use public EIA/FRED data, artificial execution delays and illustrative costs. No claim of executable returns, investable alpha, or live trading.

### 1. Seasonal diesel–gasoline relative value

Let the spread be `42 × (NY Harbor ULSD − conventional gasoline)` in USD per barrel. Estimate its seasonal baseline using the same week ±2 weeks of each of the previous five years. Use a contrarian target of ±1 when the seasonal z-score exceeds ±1, and zero otherwise. Evaluate weekly marks after a one-, two-, or three-week signal lag. Cost is $0.15 per matched barrel per unit of position turnover (across both legs); double-cost sensitivity doubles this assumption.

| Market / lag | Net USD/bbl | Annualized Sharpe | Maximum drawdown USD/bbl |
|---|---:|---:|---:|
| NYH diesel vs gasoline spot, 1 week | 87.30 | 0.286 | — |
| NYH diesel vs gasoline spot, 2 weeks | 129.26 | 0.431 | -71.36 |
| NYH diesel vs gasoline spot, 3 weeks | 103.89 | 0.344 | — |
| NYH diesel vs US Gulf diesel spot, 1 week | 144.04 | 0.628 | — |
| NYH diesel vs US Gulf diesel spot, 2 weeks | -73.35 | -0.320 | — |
| NYH diesel vs US Gulf diesel spot, 3 weeks | -114.01 | -0.485 | — |

Spot evaluation: 362 weekly return intervals beginning in 2020 and ending with the complete week of December 11, 2026. An earlier result included the incomplete terminal week and is superseded. At two weeks, the gasoline result is positive in 2020–2025 but negative in 2026 (−$3.08/bbl); at doubled costs cumulative P&L is +$119.96/bbl. The Gulf result is a useful negative control because its sign changes with lag. These are cumulative dollars per fixed matched barrel, not percentages or annualized returns.

### 2. Transfer to historical futures, HO vs RB

Use the EIA archive of nearby NYMEX heating oil/ULSD and RBOB futures settlements (ranks 1 and 2). Both legs have the same delivery month. Roll to the second nearby together in the final third of each calendar month; mark the old contract before rolling and charge exit/re-entry friction. Do not count a jump between two different contract prices as profit. The futures implementation uses sample standard deviation in its seasonal z-score, versus population standard deviation in the spot implementation. These and the differing date windows mean the comparison is directional, not a like-for-like performance attribution.

| Execution lag | Net USD/bbl | Sharpe | Max drawdown USD/bbl |
|---|---:|---:|---:|
| 1 week | 6.19 | 0.053 | -37.57 |
| 2 weeks | 20.51 | 0.178 | -37.57 |
| 3 weeks | 5.15 | 0.046 | -45.47 |

Evaluation covers 223 weeks, Jan 2020–Apr 5 2024 (end of public EIA archive). At two weeks, gross is $32.51/bbl, net falls to $8.51 at double costs, and 17 entries were recorded. The 2013–2019 diagnostic has a $23.40/bbl net result and Sharpe 0.369 for that rule. Settlement-based P&L is not proof of an attainable fill; the archive cannot validate 2025–26. This is weak evidence, not a deployment candidate.

### 3. Dynamic crude hedge

Fit a rolling 126-observation OLS regression of NYH ULSD (USD/bbl) on WTI or Brent with an intercept, and compare residual z-scores to the fixed physical 1:1 crack. Open at ±2 sigma, exit at zero, freeze hedge ratio at entry, and optionally veto entries when recent residual volatility exceeds 1.5 times longer-run residual volatility. Use signals lagged five joint observations. Cost: 10 bps of each leg's absolute execution notional each time it trades.

| Pair / model | P&L (USD, 250 diesel bbl; $100k illustrative starting cash) | Sharpe | Max DD |
|---|---:|---:|---:|
| WTI 1:1 | -378 | -0.005 | -25.44% |
| WTI OLS | 5,779 | 0.073 | -20.09% |
| WTI OLS + veto | 2,937 | 0.046 | -14.24% |
| Brent 1:1 | 12,200 | 0.160 | -20.78% |
| Brent OLS | 3,108 | 0.040 | -22.13% |
| Brent OLS + veto | 5,250 | 0.088 | -16.15% |

2020–Dec 15 2026 test. Brent 1:1 gains are concentrated in 2022; removing 2022 and 2026 leaves roughly $587, and the analogous WTI OLS result leaves roughly $108. WTI OLS loses money at 50 bps costs. A changing hedge ratio is not evidence of cointegration. None is robust enough for deployment.

### 4. Volatility forecasts

A separate open-data log-HAR forecasts five subsequent observed prints' average squared returns using daily, weekly and monthly variance features. Benchmarks are EWMA and rolling 22-print variance; this model does not use OVX or any proprietary data. See [volatility methodology](research/distillates/README.md) and [position-sizing experiments](research/distillates/VOL_SIGNALS.md). Forecasting volatility does not forecast returns. The risk-sizing overlay lowered sampled drawdown but failed to demonstrate stable risk-adjusted trading alpha.

### 5. Next research: transatlantic distillates spread

NYMEX HO is New York Harbor ULSD (42,000 gallons; US specification ≤15 ppm sulfur), while ICE Low Sulphur Gasoil is 10 ppm diesel in the Amsterdam–Rotterdam–Antwerp delivery area (100 metric tonnes). Normalize the ICE quote from dollars per tonne by dividing by 312.9 for dollars per gallon (ICE conversion). ICE lists [HO/LSGO](https://www.ice.com/products/3545360/Heating-Oil-Low-Sulphur-Gasoil-Futures-Spread/specs), with three HO lots to four Gasoil lots, and a [cash-settled monthly spread future](https://www.ice.com/products/6753449/). The expiry dates, grade, freight and regional inventories matter. Full dated ICE settlement history and executable bid-ask data are not verified here, so this spread is **not backtested**. Do not substitute European retail diesel as an ARA wholesale proxy.

## Reproduce

Python 3.11 or newer. From the repository root:

```bash
python -m pip install -r requirements.txt
python research/seasonal_relative_value.py --pair gasoline
python research/seasonal_relative_value.py --pair gulf
python research/dynamic_hedge.py
python research/eia_futures_transfer.py
cd research/distillates
python volatility.py
python spot_signals.py
python inventory_signal.py
python risk_signal.py
```

Sources: [EIA petroleum prices](https://www.eia.gov/finance/markets/products/prices.php), [NYH diesel spot](https://fred.stlouisfed.org/series/DDFUELNYH), [NYH gasoline spot](https://fred.stlouisfed.org/series/DGASNYH), [Gulf ULSD](https://fred.stlouisfed.org/series/DDFUELUSGULF), [WTI](https://fred.stlouisfed.org/series/DCOILWTICO), [Brent](https://fred.stlouisfed.org/series/DCOILBRENTEU), [EIA futures archive](https://www.eia.gov/dnav/pet/pet_pri_fut_s1_d.htm), [EIA definitions](https://www.eia.gov/dnav/pet/TblDefs/pet_pri_fut_tbldef2.asp), [CME energy spreads](https://www.cmegroup.com/articles/2025/trade-energy-spreads-on-cme-direct.html).

**Limits:** latest-vintage observations, not verified archived release timestamps; missing prices and historical publication timing, regime changes and research selection risk; all fills and costs are hypothetical; no financing, empirical bid-ask, margin, market impact or full contract-specific delivery costs. The 2020–26 samples have already been explored, so a prospective freeze and new forward data are necessary. Only publicly obtainable inputs are used, downloaded on demand; no market-data archives, credentials, client information or order execution code are included.
