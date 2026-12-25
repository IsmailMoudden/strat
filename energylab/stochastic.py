"""Stochastic price models for energy futures: estimation, Monte Carlo simulation and model comparison.

Models (daily data, annualised outputs):

* GBM / Black-76 dynamics: constant volatility lognormal returns. The benchmark every option desk quotes in.
* Student-t returns: fat tails without dynamics.
* Mean-reverting log price (Schwartz 1997, model 1): d ln S = kappa (theta - ln S) dt + sigma dW, estimated as
  an AR(1) on log prices. Commodity prices revert because high prices bring supply and cut demand.
* Merton (1976) jump-diffusion: diffusion plus Poisson jumps with normal sizes, by maximum likelihood on the
  mixture density. Gas and power show jumps (weather, outages) that a diffusion cannot.
* GARCH(1,1) (Bollerslev 1986): volatility clustering and mean-reverting variance, by maximum likelihood.
  Gives a volatility term structure from today's conditional variance to the long-run level.
* Two-state Markov switching (Hamilton 1989): calm and stressed regimes with their own mean and volatility,
  and the probability of being in each, filtered only on past data.
* Schwartz one-factor curve fit: the futures curve implied by a mean-reverting spot,
  ln F(T) = e^{-kT} ln S + (1 - e^{-kT}) a + sigma^2 / (4k) (1 - e^{-2kT}). Fitting it to today's curve gives the
  curve-implied speed of mean reversion and long-run price.

Simulation (``simulate``) draws paths from any fitted model, including filtered historical simulation
(GARCH variance with bootstrapped standardised residuals, Barone-Adesi et al. 1999) and a block bootstrap.
Paths are martingales by default (zero drift, like a futures price under the pricing measure), so
percentiles show the spread of outcomes, not a forecast of direction.

``vol_horse_race`` compares one-day-ahead variance forecasts (EWMA, GARCH, 22-day realised, HAR) out of sample
with the QLIKE loss (Patton 2011), the robust loss for ranking volatility forecasts with a noisy proxy.

Continuous front-month series jump when the contract rolls; ``clean_returns`` drops the return on the first
trading day after each contract's last trading day so that rolls are not mistaken for jumps.
"""
from __future__ import annotations

import math
import warnings

import numpy as np
import pandas as pd
from scipy import optimize, stats

from energylab.contracts import future_expiry

DAYS = 252


def _f(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


# ---------------------------------------------------------------- data


def clean_returns(px: pd.Series, symbol: str | None = None) -> pd.Series:
    """Daily log returns of a positive price series. With a product ``symbol``, the return on the first
    trading day after each futures expiry (where Yahoo's continuous series rolls) is dropped."""
    p = px.dropna()
    p = p[p > 0]
    r = np.log(p).diff().dropna()
    if symbol is None or r.empty:
        return r
    idx = r.index
    roll = set()
    for y in range(idx[0].year, idx[-1].year + 2):
        for m in range(1, 13):
            try:
                e = pd.Timestamp(future_expiry(symbol, y, m))
            except KeyError:
                return r
            pos = idx.searchsorted(e) + 1
            if 0 <= pos < len(idx):
                roll.add(idx[pos])
    return r[~idx.isin(list(roll))]


# ---------------------------------------------------------------- distributional fits


def _aic(ll: float, k: int, n: int) -> dict:
    return {"loglik": ll, "aic": 2 * k - 2 * ll, "bic": k * math.log(n) - 2 * ll, "k": k}


def fit_gbm(r: pd.Series) -> dict:
    x = r.dropna().to_numpy(float)
    mu, sd = x.mean(), x.std(ddof=1)
    ll = float(stats.norm.logpdf(x, mu, sd).sum())
    return {"mu": mu * DAYS, "sigma": sd * math.sqrt(DAYS), **_aic(ll, 2, len(x))}


def fit_student_t(r: pd.Series) -> dict:
    x = r.dropna().to_numpy(float)
    nu, loc, scale = stats.t.fit(x)
    ll = float(stats.t.logpdf(x, nu, loc, scale).sum())
    vol = scale * math.sqrt(nu / (nu - 2)) * math.sqrt(DAYS) if nu > 2 else float("nan")
    return {"nu": nu, "sigma": vol, "kurtosis": float(stats.kurtosis(x)), "skew": float(stats.skew(x)),
            **_aic(ll, 3, len(x))}


def fit_ou_log(px: pd.Series, window: int | None = 756) -> dict:
    """AR(1) on log prices -> kappa (per year), theta (price level), sigma (annualised) and half-life in
    trading days. NaN parameters when the AR coefficient is not in (0, 1) (no mean reversion detected)."""
    p = px.dropna()
    p = p[p > 0]
    if window:
        p = p.tail(window)
    x = np.log(p.to_numpy(float))
    if len(x) < 60:
        return {"kappa": None, "theta": None, "sigma": None, "half_life": None, "b": None, "n": len(x)}
    b, a = np.polyfit(x[:-1], x[1:], 1)
    e = x[1:] - (a + b * x[:-1])
    out = {"b": float(b), "n": len(x), "last": float(p.iloc[-1])}
    if 0 < b < 1:
        k = -math.log(b)
        out.update(kappa=k * DAYS, theta=math.exp(a / (1 - b)), half_life=math.log(2) / k,
                   sigma=float(e.std(ddof=2)) * math.sqrt(2 * k / (1 - b * b)) * math.sqrt(DAYS))
    else:
        out.update(kappa=None, theta=None, half_life=None, sigma=float(e.std(ddof=2)) * math.sqrt(DAYS))
    return out


def _merton_nll(theta, x, kmax=6):
    mu, ls, ll, mj, lsj = theta
    s2, lam, sj2 = math.exp(2 * ls), math.exp(ll), math.exp(2 * lsj)
    k = np.arange(kmax + 1)
    w = stats.poisson.pmf(k, lam)
    var = s2 + k * sj2
    dens = (w / np.sqrt(2 * np.pi * var))[None, :] * np.exp(-((x[:, None] - mu - k * mj) ** 2) / (2 * var))
    return -np.log(dens.sum(axis=1) + 1e-300).sum()


def fit_merton(r: pd.Series) -> dict:
    """Merton jump-diffusion by maximum likelihood (daily step). Starting values from a 3-MAD threshold
    split of returns into diffusion and jumps."""
    x = r.dropna().to_numpy(float)
    med = np.median(x)
    mad = 1.4826 * np.median(np.abs(x - med))
    jumps = np.abs(x - med) > 3 * mad
    lam0 = max(jumps.mean(), 2 / len(x))
    sj0 = x[jumps].std() if jumps.sum() > 2 else 3 * mad
    mj0 = x[jumps].mean() if jumps.sum() > 2 else 0.0
    start = [float(x[~jumps].mean()), math.log(max(x[~jumps].std(), 1e-4)), math.log(lam0), float(mj0),
             math.log(max(sj0, 1e-4))]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = optimize.minimize(_merton_nll, start, args=(x,), method="Nelder-Mead",
                                options={"maxiter": 4000, "xatol": 1e-6, "fatol": 1e-6})
    mu, ls, llam, mj, lsj = res.x
    s, lam, sj = math.exp(ls), math.exp(llam), math.exp(lsj)
    jump_var = lam * (sj ** 2 + mj ** 2)
    total = s ** 2 + jump_var
    return {
        "mu": mu * DAYS, "sigma": s * math.sqrt(DAYS), "lambda": lam * DAYS, "jump_mean": mj, "jump_std": sj,
        "jump_share": jump_var / total, "total_vol": math.sqrt(total * DAYS),
        "daily": {"mu": mu, "sigma": s, "lambda": lam, "jump_mean": mj, "jump_std": sj},
        **_aic(-float(res.fun), 5, len(x)),
    }


# ---------------------------------------------------------------- GARCH


def _garch_var(params, x):
    omega, alpha, beta = params
    h = np.empty_like(x)
    h[0] = x.var()
    for t in range(1, len(x)):
        h[t] = omega + alpha * x[t - 1] ** 2 + beta * h[t - 1]
    return h


def _garch_nll(theta, x, v):
    alpha, beta = theta
    if alpha < 0 or beta < 0 or alpha + beta >= 0.999:
        return 1e12
    h = _garch_var((v * (1 - alpha - beta), alpha, beta), x)
    return 0.5 * np.sum(np.log(2 * np.pi * h) + x ** 2 / h)


def fit_garch(r: pd.Series, horizon: int = 252) -> dict:
    """GARCH(1,1) with normal innovations on demeaned returns (in percent for numerical stability), with
    variance targeting (Engle & Mezrich 1996): omega is set so the long-run variance equals the sample
    variance, which keeps the long-run level sensible when the likelihood pushes persistence towards one.
    Returns parameters, persistence, the half-life of a variance shock, long-run and current conditional
    vol, the forecast term structure of annualised vol (instantaneous and average to each horizon), the
    conditional vol series and the standardised residuals."""
    s = r.dropna()
    mu = s.mean()
    x = (s.to_numpy(float) - mu) * 100
    v = x.var()
    best = None
    for a0, b0 in ((0.05, 0.90), (0.10, 0.85), (0.03, 0.95)):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = optimize.minimize(_garch_nll, [a0, b0], args=(x, v), method="Nelder-Mead",
                                    options={"maxiter": 3000, "xatol": 1e-8, "fatol": 1e-8})
        if best is None or res.fun < best.fun:
            best = res
    alpha, beta = best.x
    omega = v * (1 - alpha - beta)
    best.x = np.array([omega, alpha, beta])
    h = _garch_var(best.x, x)
    pers = alpha + beta
    vl = omega / (1 - pers)
    h_next = omega + alpha * x[-1] ** 2 + beta * h[-1]
    steps = np.arange(1, horizon + 1)
    path = vl + pers ** (steps - 1) * (h_next - vl)
    avg = np.cumsum(path) / steps
    ann = lambda var: np.sqrt(var * DAYS) / 100  # noqa: E731
    return {
        "omega": omega, "alpha": alpha, "beta": beta, "persistence": pers,
        "half_life": math.log(0.5) / math.log(pers) if 0 < pers < 1 else None,
        "long_run_vol": float(ann(vl)), "current_vol": float(ann(h_next)),
        "term": {"days": steps.tolist(), "inst": ann(path).tolist(), "avg": ann(avg).tolist()},
        "cond_vol": pd.Series(ann(h), index=s.index),
        "std_resid": pd.Series(x / np.sqrt(h), index=s.index),
        "mu_daily": float(mu), "h_next_daily": float(h_next) / 1e4,
        **_aic(-float(best.fun) + len(x) * math.log(100), 3, len(x)),  # loglik in return units
    }


# ---------------------------------------------------------------- Markov switching


def fit_markov(r: pd.Series, window: int | None = 2520) -> dict:
    """Two-regime Markov-switching mean and variance (Hamilton 1989) via statsmodels. Regime 0 is the
    low-volatility one. ``filtered`` probabilities use only data up to each date; ``smoothed`` use the
    whole sample and are for reading history only."""
    from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression

    s = r.dropna()
    if window:
        s = s.tail(window)
    y = s * 100
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        mod = MarkovRegression(y, k_regimes=2, trend="c", switching_variance=True)
        res = mod.fit(disp=False, search_reps=5)
    p = res.params
    names = list(p.index)

    def pick(prefix: str, i: int) -> float:
        for n in names:
            if n.startswith(prefix) and n.endswith(f"[{i}]"):
                return float(p[n])
        raise KeyError(prefix)

    sig = [math.sqrt(pick("sigma2", i)) for i in (0, 1)]
    order = [0, 1] if sig[0] <= sig[1] else [1, 0]
    P = np.asarray(res.regime_transition)[:, :, -1] if np.ndim(res.regime_transition) == 3 else np.asarray(res.regime_transition)
    # statsmodels: P[i, j] = Pr(S_t = i | S_{t-1} = j)
    stay = [float(P[i, i]) for i in (0, 1)]
    filt = np.asarray(res.filtered_marginal_probabilities)
    smth = np.asarray(res.smoothed_marginal_probabilities)
    regimes = []
    for i in order:
        regimes.append({"mean": pick("const", i) / 100 * DAYS, "vol": sig[i] / 100 * math.sqrt(DAYS),
                        "stay": stay[i], "duration": 1 / (1 - stay[i]) if stay[i] < 1 else None})
    hi = order[1]
    return {
        "regimes": regimes,
        "p_stressed": float(filt[-1, hi]),
        "filtered": pd.Series(filt[:, hi], index=s.index),
        "smoothed": pd.Series(smth[:, hi], index=s.index),
        "share_stressed": float((smth[:, hi] > 0.5).mean()),
        **_aic(float(res.llf) + len(y) * math.log(100), len(p), len(y)),
    }


# ---------------------------------------------------------------- Schwartz curve


def curve_model(T, lnS, kappa, a, c=0.0, d=0.0, phase=None):
    """Log futures price of the one-factor mean-reverting model with a deterministic seasonal term
    (Schwartz 1997 model 1; seasonality as in Sorensen 2002): ln F(T) = e^{-kT} ln S + (1 - e^{-kT}) a
    + c cos(2 pi u) + d sin(2 pi u), with u the delivery date as a fraction of the year. The convexity term
    sigma^2 / 4k (1 - e^{-2kT}) is absorbed into a, so a is the risk-neutral long-run log level."""
    T = np.asarray(T, float)
    e = np.exp(-kappa * T)
    out = e * lnS + (1 - e) * a
    if phase is not None:
        u = np.asarray(phase, float)
        out = out + c * np.cos(2 * np.pi * u) + d * np.sin(2 * np.pi * u)
    return out


def fit_schwartz_curve(T: list[float], F: list[float], phase: list[float] | None = None) -> dict | None:
    """Fit the mean-reverting curve model to one futures curve. ``T`` is years to expiry; ``phase`` the
    delivery month as a fraction of the calendar year (pass it for seasonal products: gas, distillates,
    gasoline). Returns the implied spot, speed of mean reversion and its half-life, the long-run price,
    the seasonal amplitude (peak-to-trough, % of price), the fit error and the fitted curve."""
    T = np.asarray(T, float)
    F = np.asarray(F, float)
    ok = (T > 0) & (F > 0)
    ph = None if phase is None else np.asarray(phase, float)[ok]
    T, F = T[ok], F[ok]
    if len(T) < (6 if ph is not None else 4):
        return None
    y = np.log(F)
    seasonal = ph is not None

    def unpack(th):
        lnS, lk, a = th[:3]
        c, d = (th[3], th[4]) if seasonal else (0.0, 0.0)
        return lnS, math.exp(lk), a, c, d

    def resid(th):
        lnS, k, a, c, d = unpack(th)
        return curve_model(T, lnS, k, a, c, d, ph) - y

    lo = [y[0] - 2, math.log(0.05), y.min() - 3] + ([-1, -1] if seasonal else [])
    hi = [y[0] + 2, math.log(20.0), y.max() + 3] + ([1, 1] if seasonal else [])
    best = None
    for k0 in (0.3, 1.0, 3.0):
        x0 = [y[0], math.log(k0), y[-1]] + ([0.0, 0.0] if seasonal else [])
        r = optimize.least_squares(resid, x0, bounds=(lo, hi))
        if best is None or r.cost < best.cost:
            best = r
    lnS, k, a, c, d = unpack(best.x)
    grid = np.linspace(T.min(), T.max() * 1.25, 72)
    gph = None if ph is None else (ph[0] + (grid - T[0])) % 1.0
    amp = 2 * math.hypot(c, d) * 100
    return {
        "spot": math.exp(lnS), "kappa": k, "half_life_years": math.log(2) / k,
        "long_run": math.exp(a) if k >= 0.1 else None, "seasonal_amp_pct": amp if seasonal else None,
        "rmse_pct": float(np.sqrt(np.mean(resid(best.x) ** 2)) * 100),
        "T": T.tolist(), "market": F.tolist(), "fit": np.exp(curve_model(T, lnS, k, a, c, d, ph)).tolist(),
        "grid": grid.tolist(), "grid_fit": np.exp(curve_model(grid, lnS, k, a, c, d, gph)).tolist(),
    }


# ---------------------------------------------------------------- simulation

MODELS = ("gbm", "ou", "merton", "garch_fhs", "bootstrap")


def simulate(model: str, s0: float, horizon: int, fits: dict, r: pd.Series, n_paths: int = 4000,
             seed: int = 7, levels: list[float] | None = None, drift: bool = False) -> dict:
    """Simulate ``n_paths`` daily paths over ``horizon`` trading days. ``fits`` holds the outputs of the
    fit_* functions (keys gbm, ou, merton, garch). With ``drift=False`` log-returns are compensated so the
    simulated price is a martingale (except ``ou``, whose reversion towards theta is the model)."""
    rng = np.random.default_rng(seed)
    n, H = n_paths, horizon
    lr = np.zeros((n, H))
    if model == "gbm":
        sd = fits["gbm"]["sigma"] / math.sqrt(DAYS)
        mu = fits["gbm"]["mu"] / DAYS if drift else -0.5 * sd ** 2
        lr = mu + sd * rng.standard_normal((n, H))
    elif model == "ou":
        ou = fits["ou"]
        if ou.get("kappa") is None:
            raise ValueError("no mean reversion detected in this window; use another model")
        k, th, sg = ou["kappa"] / DAYS, math.log(ou["theta"]), ou["sigma"] / math.sqrt(DAYS)
        b = math.exp(-k)
        sd = sg * math.sqrt((1 - b * b) / (2 * k))
        x = np.full(n, math.log(s0))
        for t in range(H):
            nx = th + (x - th) * b + sd * rng.standard_normal(n)
            lr[:, t] = nx - x
            x = nx
    elif model == "merton":
        d = fits["merton"]["daily"]
        cnt = rng.poisson(d["lambda"], (n, H))
        jumps = d["jump_mean"] * cnt + d["jump_std"] * np.sqrt(cnt) * rng.standard_normal((n, H))
        comp = d["lambda"] * (math.exp(d["jump_mean"] + 0.5 * d["jump_std"] ** 2) - 1)
        mu = d["mu"] if drift else -0.5 * d["sigma"] ** 2 - comp
        lr = mu + d["sigma"] * rng.standard_normal((n, H)) + jumps
    elif model == "garch_fhs":
        g = fits["garch"]
        z = g["std_resid"].dropna().to_numpy(float)
        z = (z - z.mean()) / z.std()
        om, al, be = g["omega"] / 1e4, g["alpha"], g["beta"]
        h = np.full(n, g["h_next_daily"])
        for t in range(H):
            e = np.sqrt(h) * z[rng.integers(0, len(z), n)]
            lr[:, t] = e + (g["mu_daily"] if drift else -0.5 * h)
            h = om + al * e ** 2 + be * h
    elif model == "bootstrap":
        x = r.dropna().to_numpy(float)
        x = x if drift else x - x.mean()
        block = 5
        nb = math.ceil(H / block)
        starts = rng.integers(0, len(x) - block, (n, nb))
        lr = x[(starts[:, :, None] + np.arange(block)).reshape(n, -1)[:, :H]]
        if not drift:
            lr = lr - 0.5 * x.var()
    else:
        raise ValueError(f"unknown model {model!r}; choose from {MODELS}")

    paths = s0 * np.exp(np.cumsum(lr, axis=1))
    term = paths[:, -1]
    q = [5, 25, 50, 75, 95]
    pct = np.percentile(paths, q, axis=0)
    ret = term / s0 - 1
    var95 = -np.percentile(ret, 5)
    es95 = -ret[ret <= np.percentile(ret, 5)].mean()
    hist, edges = np.histogram(term, bins=50, range=tuple(np.percentile(term, [0.5, 99.5])))
    levels = levels or []
    hi_touch = paths.max(axis=1)
    lo_touch = paths.min(axis=1)
    lv = []
    for L in levels:
        above = L >= s0
        lv.append({"level": L, "p_end_beyond": float((term >= L).mean() if above else (term <= L).mean()),
                   "p_touch": float((hi_touch >= L).mean() if above else (lo_touch <= L).mean()),
                   "side": "above" if above else "below"})
    return {
        "model": model, "s0": s0, "horizon": H, "n_paths": n,
        "days": list(range(0, H + 1)),
        "bands": {f"p{k}": [s0] + v.tolist() for k, v in zip(q, pct, strict=True)},
        "sample": [[s0] + p.tolist() for p in paths[:24]],
        "hist": {"edges": edges.tolist(), "counts": hist.tolist()},
        "terminal": {"mean": float(term.mean()), "std": float(term.std()), "p5": float(pct[0, -1]),
                     "p95": float(pct[-1, -1]), "var95": float(var95), "es95": float(es95),
                     "vol_realised": float(np.std(lr) * math.sqrt(DAYS)),
                     "skew": float(stats.skew(np.log(term / s0))), "kurt": float(stats.kurtosis(np.log(term / s0)))},
        "levels": lv,
    }


# ---------------------------------------------------------------- volatility forecast horse race


def vol_horse_race(r: pd.Series, test_days: int = 750) -> dict:
    """One-day-ahead variance forecasts over the last ``test_days`` returns. GARCH parameters are estimated
    on the data before the test window only, then filtered forward; HAR is re-estimated every 21 days on
    data available at the time. Losses: mean QLIKE (ln h + r^2/h, lower is better) relative to EWMA, and the
    Mincer-Zarnowitz R^2 of r^2 on the forecast."""
    s = r.dropna()
    x = s.to_numpy(float) - s.mean()
    n = len(x)
    if n < test_days + 500:
        test_days = max(250, n - 500)
    split = n - test_days
    r2 = x ** 2
    fc: dict[str, np.ndarray] = {}
    # EWMA(0.94), RiskMetrics
    e = np.empty(n)
    e[0] = r2[:50].mean()
    for t in range(1, n):
        e[t] = 0.94 * e[t - 1] + 0.06 * r2[t - 1]
    fc["EWMA 0.94"] = e
    # rolling 22-day realised variance
    fc["RV 22d"] = pd.Series(r2).rolling(22).mean().shift(1).to_numpy()
    # GARCH fit on the training window, filtered over everything
    g = fit_garch(pd.Series(x[:split], index=s.index[:split]))
    om, al, be = g["omega"] / 1e4, g["alpha"], g["beta"]
    h = np.empty(n)
    h[0] = r2[:split].mean()
    for t in range(1, n):
        h[t] = om + al * r2[t - 1] + be * h[t - 1]
    fc["GARCH(1,1)"] = h
    # HAR-RV on squared returns (Corsi 2009), refit every 21 days
    rs = pd.Series(r2)
    feats = pd.DataFrame({"d": rs, "w": rs.rolling(5).mean(), "m": rs.rolling(22).mean()}).shift(1)
    har = np.full(n, np.nan)
    for start in range(split, n, 21):
        tr = feats.iloc[22:start].dropna()
        yv = rs.loc[tr.index]
        X = np.column_stack([np.ones(len(tr)), tr.to_numpy()])
        beta, *_ = np.linalg.lstsq(X, yv.to_numpy(), rcond=None)
        te = feats.iloc[start:min(start + 21, n)]
        har[start:start + len(te)] = np.column_stack([np.ones(len(te)), te.to_numpy()]) @ beta
    floor = r2[:split].mean() * 0.05
    fc["HAR-RV"] = np.maximum(har, floor)

    rows = []
    y = r2[split:]
    base = None
    for name, f in fc.items():
        hh = np.maximum(f[split:], 1e-12)
        ok = np.isfinite(hh)
        ql = float(np.mean(np.log(hh[ok]) + y[ok] / hh[ok]))
        mz = np.corrcoef(hh[ok], y[ok])[0, 1] ** 2 if ok.sum() > 10 else float("nan")
        rows.append({"model": name, "qlike": ql, "mz_r2": float(mz),
                     "mean_vol": float(np.sqrt(np.mean(hh[ok]) * DAYS))})
        if name.startswith("EWMA"):
            base = ql
    for row in rows:
        row["vs_ewma"] = row["qlike"] - base if base is not None else None
    rows.sort(key=lambda r_: r_["qlike"])
    idx = s.index[split:]
    return {"test_start": idx[0].strftime("%Y-%m-%d"), "n": len(idx), "rows": rows,
            "series": {k: pd.Series(np.sqrt(np.maximum(v[split:], 0) * DAYS), index=idx) for k, v in fc.items()},
            "realised": pd.Series(np.sqrt(pd.Series(y).rolling(5).mean().to_numpy() * DAYS), index=idx)}


# ---------------------------------------------------------------- everything for one product


def analyse(px: pd.Series, symbol: str | None = None) -> dict:
    """Fit every model to one price series and rank the return distributions by AIC."""
    r = clean_returns(px, symbol)
    r10 = r.tail(2520)
    fits = {"gbm": fit_gbm(r10), "t": fit_student_t(r10), "ou": fit_ou_log(px), "merton": fit_merton(r10),
            "garch": fit_garch(r10)}
    try:
        fits["markov"] = fit_markov(r10)
    except Exception as exc:  # noqa: BLE001 - optimiser failures should not hide the other models
        fits["markov"] = {"error": str(exc)}
    names = {"gbm": "Normal (GBM)", "t": "Student-t", "merton": "Merton jump-diffusion", "garch": "GARCH(1,1)",
             "markov": "Markov switching (2 states)"}
    table = [{"model": names[k], "key": k, "loglik": fits[k]["loglik"], "aic": fits[k]["aic"],
              "bic": fits[k]["bic"], "k": fits[k]["k"]}
             for k in names if "aic" in fits[k]]
    best = min(t["aic"] for t in table)
    for t in table:
        t["d_aic"] = t["aic"] - best
    table.sort(key=lambda t: t["aic"])
    return {"returns": r, "fits": fits, "ranking": table, "n": len(r10),
            "start": r10.index[0].strftime("%Y-%m-%d")}
