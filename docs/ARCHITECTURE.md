# energylab: architecture and module contracts

`energylab` is a research lab for energy futures and options-on-futures. It is **not** a trading system: no
broker connectivity, no order routing, no signal service. Every number is research output on free, delayed data.

```
energylab/
  contracts.py      product specs, month codes, approximate expiry calendars, Yahoo tickers   [core, done]
  instruments.py    Leg / Trade / MarketSnapshot pydantic models                               [core, done]
  pricing.py        Black-76, Bachelier, greeks (incl. vanna/volga/charm), implied vol          [core, done]
  volsurface.py     Flat / parametric / SVI surfaces, smile & skew metrics, ETF-chain proxy     [module A]
  analytics.py      trade valuation, greek aggregation, payoff & scenario grids, breakevens     [module A]
  data/             store (DuckDB/Parquet cache), yahoo, fred, eia, cftc, options, news, snapshot [module B]
  monitor/          spreads registry, statistics, flags, HAR vol forecast (regimes/anomalies kept for research only, see docs/MODEL_AUDIT.md) [module C]
  rolled.py         roll-clean futures series (EIA contract 1-4 settlements, Yahoo after 2024-04)
  volforecast.py    debiased OVX forecast of next-month WTI realized vol
  evaluation.py     HAC t, OOS R2, Diebold-Mariano, causal walk-forward OLS, Holm
  backtest/         structure replay engine (model-priced options), signal backtests, stats     [module D]
  ai/               Claude trade parser + analyst (tool runner) + tool registry                 [module E]
  mcp_server.py     MCP server exposing the same tools to any MCP client                        [module E]
  cli.py            `energylab refresh | snapshot | analyze | monitor`                          [module E]
app/                Streamlit lab: Data Lab, Trade Analyzer, Monitor                            [module E]
research/           original reproducible distillates research (untouched)
```

## Conventions (all modules)
- Prices in the product's quote unit (`contracts.PRODUCTS[...].unit`); money = price x quantity x multiplier.
- Dates are `datetime.date`; time series are `pandas.DataFrame` / `Series` with a `DatetimeIndex` named `date`, sorted ascending.
- Vols are decimals (0.35 = 35%). Black vegas are per vol point (0.01).
- **No look-ahead**: any statistic used at date t uses data <= t only. Backtests apply an explicit signal lag.
- Network calls: timeout, 3 retries with exponential backoff, results cached through `energylab.data.store`.
  Modules other than `data/` never touch the network directly.
- Unit tests must run offline (use synthetic data / fixtures). Tests needing the internet are marked `@pytest.mark.network`.
- Public functions have type hints and a one-paragraph docstring. No print in library code (use `logging`).

## Module contracts

### A. `volsurface.py`
```python
class VolSurface(Protocol):
    def vol(self, F: float, K: float | np.ndarray, T: float) -> float | np.ndarray: ...
    def describe(self) -> dict: ...           # source, params, caveats
class FlatSurface(atm: float)
class ParametricSurface(atm: dict[float, float] | float, skew: float = -0.10, curvature: float = 0.25, floor: float = 0.05)
    # sigma(k) = atm(T) * (1 + skew*k + curvature*k^2), k = ln(K/F)/sqrt(T) (moneyness scaled), atm(T) interpolated
class SVISurface.fit(quotes: pd.DataFrame)    # columns: T, k (=ln K/F), iv  -> raw SVI per expiry, linear in total variance across T
def fit_svi(k: np.ndarray, iv: np.ndarray, T: float) -> dict   # raw SVI a,b,rho,m,sigma with butterfly-arb penalty
def smile_table(surface, F, T, n=41, width=0.4) -> pd.DataFrame # strike, k, vol, delta
def skew_metrics(surface, F, T) -> dict          # atm, rr25, bf25, rr10, bf10, skew slope
def proxy_surface_from_chain(chain: pd.DataFrame, spot: float, asof: date) -> SVISurface
    # chain from data.options.etf_option_chain (USO/UNG): uses OTM mids, drops zero-bid quotes
```

### A. `analytics.py`
```python
def value_trade(trade, snap: MarketSnapshot, surface: VolSurface | dict[str, VolSurface] | None = None,
                model: Literal["black76","bachelier"]="black76") -> pd.DataFrame
    # one row per leg + "TOTAL": forward, strike, T, vol, price, value($), delta/gamma/vega/theta/vanna/volga/charm in $ and lots
    # leg.vol overrides surface; surface falls back to snap.atm_vols[contract] FlatSurface
def scenario_grid(trade, snap, surface=None, spot_shifts=np.linspace(-.3,.3,61), vol_shifts=(0,), days_forward=(0,)) -> pd.DataFrame
    # long format: spot_shift, vol_shift, days, pnl ($ vs current value). Shifts are relative, applied to all forwards.
def payoff_at_expiry(trade, snap, spot_shifts=...) -> pd.DataFrame   # spot_shift, underlying_price (first leg contract), pnl
def trade_summary(trade, snap, surface=None) -> dict
    # premium, max_profit, max_loss (on grid, flag if unbounded), breakevens, totals of greeks, probability ITM-ish (lognormal)
def greek_ladder(trade, snap, surface=None, spot_shifts=...) -> pd.DataFrame
```

### B. `data/`
```python
store.cached(name: str, fetch: Callable[[], pd.DataFrame], max_age: timedelta) -> pd.DataFrame  # parquet in $ENERGYLAB_HOME (~/.energylab)
store.connect() -> duckdb.DuckDBPyConnection                     # views over the parquet cache
yahoo.history(symbol_or_ticker: str, start: str="2015-01-01") -> DataFrame[open,high,low,close,volume]
yahoo.curve(symbol: str, asof: date | None = None, n: int = 12) -> DataFrame[contract, year, month, expiry, price]
yahoo.contract_history(contract: str, start=...) -> DataFrame
fred.series(series_id: str, start=...) -> pd.Series
eia.weekly(series_id: str) -> pd.Series      # API v2 if EIA_API_KEY, HTML-table fallback otherwise
cftc.cot(symbol: str, years: int = 5) -> DataFrame[open_interest, mm_long, mm_short, mm_net, prod_net, swap_net, ...]
options.etf_option_chain(ticker: str) -> DataFrame[expiry, T, strike, kind, bid, ask, mid, last, iv, open_interest]
news.fetch(query: str, days: int = 7, max_items: int = 50) -> DataFrame[published, source, title, url, summary]
snapshot.market_snapshot(symbols: list[str], asof: date | None = None) -> MarketSnapshot
    # forwards from yahoo.curve; atm_vols from realized-vol (HAR-lite) of front series x configurable IV/RV ratio,
    # optionally overridden by ETF proxy ATM vol; notes describe exactly what is a proxy
refresh.refresh_all(symbols=...) -> dict   # warm the cache
```

### C. `monitor/`
```python
spreads.SPREADS: dict[str, SpreadDef]            # crack_321, ho_crack, rb_crack, brent_wti, cl_m1m2, ng_m1m2, ttf_hh
spreads.compute(prices: pd.DataFrame, fx: pd.Series | None = None) -> pd.DataFrame  # columns per spread, USD units
stats.rolling_z(s, window), stats.seasonal_z(s, years=5, halfwidth_days=14), stats.percentile_rank(s, window)
stats.half_life(s), stats.adf(s), stats.engle_granger(y, x), stats.realized_vol(s, window, annualize=252)
flags.scan(spread_df, config=None) -> list[Flag]   # Flag(name, severity: info|warn|alert, metric, value, message, date)
ml.regimes(returns: pd.Series, n_states=3, train_window=750) -> pd.DataFrame  # causal GaussianMixture labels + probs
ml.anomalies(features: pd.DataFrame, contamination=.02, train_window=750) -> pd.Series  # causal IsolationForest score
ml.har_forecast(prices: pd.Series, horizon=5) -> pd.DataFrame  # forecast vs RV22/EWMA baselines, QLIKE
```

### D. `backtest/`
```python
StructureTemplate.from_trade(trade, snap) -> StructureTemplate  # legs as (kind, months_ahead, moneyness K/F, qty)
backtest_structure(template, underlying: pd.Series, vol_model: VolModel, entry_every: str = "M",
                   hold_days: int | None = None, cost_per_lot: float = 0.0, start=None, end=None) -> BacktestResult
    # replays the structure at each entry date on historical front-month prices; options priced with Black-76
    # using vol_model (realized-vol forecast x iv_rv_ratio + skew). Results are MODEL-PRICED, labelled as such.
backtest_signal(prices: pd.Series | DataFrame, position: pd.Series, lag: int = 1, cost: float = 0.0, multiplier=1) -> BacktestResult
BacktestResult: equity (Series), trades (DataFrame), stats (dict), assumptions (list[str])
stats.summary(pnl: pd.Series, periods_per_year) -> dict  # total, sharpe, sortino, max_dd, hit_rate, profit_factor, VaR95, ES95, skew
```

### E. `ai/`, app, CLI, MCP
The analyst uses the Claude API (Python SDK tool runner) with tools that wrap A-D. Without credentials the lab
still runs; the AI panels explain how to sign in.
