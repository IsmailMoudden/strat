"""energylab Streamlit app.   Run:  streamlit run app/lab.py"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from energylab.contracts import PRODUCTS, get_product
from energylab.instruments import Leg, Trade

st.set_page_config(page_title="energylab", layout="wide")
SYMBOLS = ["CL", "BZ", "HO", "RB", "NG", "TTF"]
DISCLAIMER = ("Research lab on free, delayed data. Option vols are proxies (realized-vol / ETF), backtests are "
              "model-priced. Not investment advice.")


# ---------------------------------------------------------------- cached loaders

@st.cache_data(ttl=900, show_spinner="Loading market snapshot...")
def load_snapshot(symbols: tuple[str, ...]):
    from energylab.data.snapshot import market_snapshot

    return market_snapshot(list(symbols))


@st.cache_data(ttl=3600, show_spinner="Loading history...")
def load_history(ticker: str, start: str = "2015-01-01") -> pd.DataFrame:
    from energylab.data import yahoo

    return yahoo.history(ticker, start=start)


@st.cache_data(ttl=3600, show_spinner="Loading spreads...")
def load_spreads() -> pd.DataFrame:
    from energylab.lab import spread_frame

    return spread_frame()


@st.cache_data(ttl=6 * 3600, show_spinner="Loading CFTC COT...")
def load_cot(symbol: str) -> pd.DataFrame:
    from energylab.data import cftc

    return cftc.cot(symbol, years=5)


@st.cache_data(ttl=1800, show_spinner="Loading news...")
def load_news(query: str) -> pd.DataFrame:
    from energylab.data import news

    return news.fetch(query, days=7, max_items=40)


def ai_available() -> bool:
    import os
    from pathlib import Path

    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or (Path.home() / ".config" / "anthropic").exists())


def line(df: pd.DataFrame | pd.Series, title: str, height: int = 320) -> go.Figure:
    fig = go.Figure()
    if isinstance(df, pd.Series):
        df = df.to_frame(df.name or "value")
    for c in df.columns:
        fig.add_trace(go.Scatter(x=df.index, y=df[c], name=str(c), mode="lines"))
    fig.update_layout(title=title, height=height, margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h"))
    return fig


# ---------------------------------------------------------------- Data lab

def page_data():
    st.subheader("Data lab")
    c1, c2 = st.columns([1, 3])
    sym = c1.selectbox("Product", SYMBOLS, index=0)
    p = get_product(sym)
    c1.caption(f"{p.name} · {p.unit} · {p.multiplier:g} per lot")
    try:
        hist = load_history(p.yahoo_continuous)
        c2.plotly_chart(line(hist["close"].rename(sym), f"{sym} front-month (continuous)"), use_container_width=True)
        r = np.log(hist["close"]).diff()
        rv = pd.DataFrame({f"RV{n}": r.rolling(n).std() * np.sqrt(252) for n in (22, 66, 252)})
        c2.plotly_chart(line(rv.tail(756), "Realized vol (annualised)", 260), use_container_width=True)
    except Exception as e:
        c2.error(f"history unavailable: {e}")
    try:
        snap = load_snapshot((sym,))
        curve = pd.Series({c: v for c, v in snap.forwards.items() if c[:-3] == sym})
        if len(curve):
            fig = go.Figure(go.Scatter(x=list(curve.index), y=curve.values, mode="lines+markers", name="forward"))
            if snap.atm_vols:
                vols = pd.Series({c: snap.atm_vols.get(c) for c in curve.index}).astype(float)
                fig.add_trace(go.Scatter(x=list(vols.index), y=vols.values * 100, name="ATM vol % (proxy)",
                                         yaxis="y2", mode="lines+markers"))
                fig.update_layout(yaxis2=dict(overlaying="y", side="right", title="vol %"))
            fig.update_layout(title=f"{sym} forward curve · {snap.asof}", height=320)
            c1.plotly_chart(fig, use_container_width=True)
            with c1.expander("Snapshot notes"):
                for n in snap.notes:
                    st.write("·", n)
    except Exception as e:
        c1.error(f"snapshot unavailable: {e}")
    try:
        cot = load_cot(sym)
        cols = [c for c in ("mm_net", "prod_net", "swap_net") if c in cot]
        if cols:
            st.plotly_chart(line(cot[cols], f"{sym} CFTC positioning (net lots)", 280), use_container_width=True)
    except Exception as e:
        st.info(f"COT unavailable for {sym}: {e}")
    with st.expander("News"):
        try:
            nd = load_news(p.name.split(" (")[0])
            for _, row in nd.head(20).iterrows():
                st.markdown(f"- {str(row['published'])[:16]} · **{row['source']}** · [{row['title']}]({row['url']})")
            if nd.empty:
                st.write("No news returned (source rate-limited or offline).")
        except Exception as e:
            st.write(f"news unavailable: {e}")


# ---------------------------------------------------------------- Trade analyzer

DEFAULT_LEGS = pd.DataFrame([
    {"kind": "call", "contract": "", "quantity": 1.0, "strike": None, "vol": None},
    {"kind": "call", "contract": "", "quantity": -1.0, "strike": None, "vol": None},
])


def legs_to_trade(df: pd.DataFrame, name: str) -> Trade:
    legs = []
    for _, r in df.dropna(subset=["contract"]).iterrows():
        if not str(r["contract"]).strip():
            continue
        legs.append(Leg(kind=r["kind"], contract=str(r["contract"]), quantity=float(r["quantity"]),
                        strike=None if r["kind"] == "future" or pd.isna(r["strike"]) else float(r["strike"]),
                        vol=None if pd.isna(r.get("vol")) else float(r["vol"]) / (100 if r["vol"] > 3 else 1)))
    return Trade(name=name, legs=legs)


def page_trade():
    st.subheader("Trade analyzer")
    snap = load_snapshot(tuple(s for s in SYMBOLS))
    ss = st.session_state
    left, right = st.columns([2, 3])
    with left:
        text = st.text_area("Describe the trade (AI parsing)", placeholder="Buy CL March 80/90 call spread, "
                            "sell the 70 put, 10 lots each. View: OPEC cuts tighten Q1.", height=90)
        if st.button("Parse with Claude", disabled=not text or not ai_available()):
            from energylab.ai.analyst import parse_trade

            with st.spinner("Parsing..."):
                try:
                    trade, parsed = parse_trade(text, snap)
                    ss["trade"], ss["assumptions"] = trade, parsed.assumptions
                    ss["legs_df"] = pd.DataFrame([{"kind": lg.kind, "contract": lg.contract, "quantity": lg.quantity,
                                                   "strike": lg.strike, "vol": lg.vol} for lg in trade.legs])
                except Exception as e:
                    st.error(str(e))
        if not ai_available():
            st.caption("AI off: run `ant auth login` (or set ANTHROPIC_API_KEY). Manual legs below work without it.")
        for a in ss.get("assumptions", []):
            st.caption(f"assumption: {a}")
        st.caption("Contracts available: " + ", ".join(sorted(snap.forwards)[:40]))
        legs_df = st.data_editor(ss.get("legs_df", DEFAULT_LEGS), num_rows="dynamic", use_container_width=True,
                                 column_config={"kind": st.column_config.SelectboxColumn(options=["call", "put", "future"]),
                                                "vol": st.column_config.NumberColumn(help="optional implied vol override, %")})
        name = st.text_input("Name", value=getattr(ss.get("trade"), "name", "my trade"))
        if st.button("Analyze structure", type="primary"):
            try:
                ss["trade"] = legs_to_trade(legs_df, name)
                ss["legs_df"] = legs_df
                ss.pop("report", None)
            except Exception as e:
                st.error(f"invalid trade: {e}")
    trade: Trade | None = ss.get("trade")
    if trade is None:
        right.info("Describe a trade or enter legs, then Analyze.")
        return
    from energylab.analytics import greek_ladder, payoff_at_expiry, scenario_grid, trade_summary, value_trade

    try:
        table = value_trade(trade, snap)
        summ = trade_summary(trade, snap)
    except Exception as e:
        right.error(f"valuation failed: {e}")
        return
    with right:
        st.markdown(f"**{trade.describe()}** · as of {snap.asof}")
        m = st.columns(5)
        m[0].metric("Net premium $", f"{summ.get('net_premium', float('nan')):,.0f}")
        m[1].metric("Max profit $", "unbounded" if summ.get("unbounded_upside") else f"{summ.get('max_profit', 0):,.0f}")
        m[2].metric("Max loss $", "unbounded" if summ.get("unbounded_downside") else f"{summ.get('max_loss', 0):,.0f}")
        m[3].metric("Breakevens", ", ".join(f"{b:.2f}" for b in summ.get("breakevens", [])) or "-")
        pop = summ.get("prob_profit")
        m[4].metric("P(profit) lognormal", f"{pop:.0%}" if pop is not None else "-")
        st.dataframe(table.round(4), use_container_width=True)

    tabs = st.tabs(["Payoff", "Scenarios", "Greeks", "Vol smile", "Backtest", "AI analyst"])
    shifts = np.linspace(-0.3, 0.3, 121)
    with tabs[0]:
        pe = payoff_at_expiry(trade, snap, spot_shifts=shifts)
        days_mid = max((trade.first_expiry - snap.asof).days // 2, 1)
        g = scenario_grid(trade, snap, spot_shifts=shifts, days_forward=(0, days_mid))
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=pe["underlying_price"], y=pe["pnl_vs_mark"], name="at expiry", line=dict(width=3)))
        F0 = snap.forwards[trade.legs[0].contract]
        for d in (0, days_mid):
            sub = g[g["days"] == d]
            fig.add_trace(go.Scatter(x=F0 * (1 + sub["spot_shift"]), y=sub["pnl"], name=f"T+{d}d", line=dict(dash="dot")))
        fig.add_hline(y=0, line_color="grey")
        fig.add_vline(x=F0, line_dash="dash", annotation_text="F")
        fig.update_layout(height=430, xaxis_title=f"{trade.legs[0].contract} price", yaxis_title="P&L $")
        st.plotly_chart(fig, use_container_width=True)
    with tabs[1]:
        vols = np.array([-0.10, -0.05, 0.0, 0.05, 0.10])
        sg = scenario_grid(trade, snap, spot_shifts=np.linspace(-0.2, 0.2, 17), vol_shifts=vols, days_forward=(0,))
        hm = sg.pivot_table(index="vol_shift", columns="spot_shift", values="pnl")
        fig = go.Figure(go.Heatmap(z=hm.values, x=[f"{c:+.0%}" for c in hm.columns], y=[f"{v * 100:+.0f}pt" for v in hm.index],
                                   colorscale="RdYlGn", zmid=0, text=np.round(hm.values / 1000, 1), texttemplate="%{text}k"))
        fig.update_layout(height=420, xaxis_title="futures move", yaxis_title="vol shift")
        st.plotly_chart(fig, use_container_width=True)
        dd = st.slider("Days forward", 0, max((trade.last_expiry - snap.asof).days, 1), 0)
        tg = scenario_grid(trade, snap, spot_shifts=np.linspace(-0.2, 0.2, 9), vol_shifts=vols, days_forward=(dd,))
        st.dataframe(tg.pivot_table(index="vol_shift", columns="spot_shift", values="pnl").round(0), use_container_width=True)
    with tabs[2]:
        gl = greek_ladder(trade, snap, spot_shifts=np.linspace(-0.25, 0.25, 51))
        greek = st.selectbox("Greek", [c for c in gl.columns if c not in ("spot_shift", "underlying_price")])
        xcol = "underlying_price" if "underlying_price" in gl else "spot_shift"
        st.plotly_chart(line(gl.set_index(xcol)[[greek]], f"{greek} ladder ($)"), use_container_width=True)
    with tabs[3]:
        from energylab.contracts import year_fraction
        from energylab.volsurface import FlatSurface, skew_metrics, smile_table

        contract = st.selectbox("Contract", trade.contracts)
        F = snap.forwards[contract]
        opt_legs = [lg for lg in trade.legs if lg.contract == contract and lg.kind != "future"]
        T = max(year_fraction(snap.asof, (opt_legs or trade.legs)[0].expiry), 1 / 365)
        surf = ss.get("surfaces", {}).get(contract) or FlatSurface(snap.atm_vols.get(contract, 0.3))
        sm = smile_table(surf, F, T, n=41, width=0.4)
        fig = go.Figure(go.Scatter(x=sm["strike"], y=sm["vol"] * 100, mode="lines", name="smile"))
        for lg in opt_legs:
            fig.add_vline(x=lg.strike, line_dash="dot", annotation_text=lg.label())
        fig.update_layout(height=380, xaxis_title="strike", yaxis_title="vol %", title=surf.describe().get("source", ""))
        st.plotly_chart(fig, use_container_width=True)
        st.json(skew_metrics(surf, F, T))
        st.caption("Exchange options-on-futures quotes are not free: the smile is a parametric proxy around the "
                   "proxy ATM vol unless you enter vols per leg.")
    with tabs[4]:
        c = st.columns(4)
        years = c[0].slider("Years", 2, 20, 10)
        hold = c[1].number_input("Hold days (0 = to expiry)", 0, 365, 0)
        ivrv = c[2].slider("IV / RV ratio", 0.7, 1.6, 1.10, 0.05)
        if c[3].button("Run backtest"):
            from energylab.backtest import RealizedVolModel, StructureTemplate, backtest_structure

            px = load_history(get_product(trade.legs[0].symbol).yahoo_continuous)["close"].dropna()
            tpl = StructureTemplate.from_trade(trade, snap)
            res = backtest_structure(tpl, px, RealizedVolModel(px, iv_rv_ratio=ivrv), hold_days=hold or None,
                                     start=px.index[-1] - pd.DateOffset(years=years))
            ss["bt"] = res
        res = ss.get("bt")
        if res is not None:
            st.plotly_chart(line(res.equity.cumsum() if res.equity.abs().max() > 0 else res.equity,
                                 "Cumulative model P&L ($)"), use_container_width=True)
            if len(res.trades):
                st.plotly_chart(go.Figure(go.Histogram(x=res.trades["pnl"], nbinsx=40)).update_layout(
                    title="P&L per entry ($)", height=300), use_container_width=True)
            st.json(res.stats)
            for a in res.assumptions:
                st.caption("· " + a)
    with tabs[5]:
        if not ai_available():
            st.info("Sign in to use the analyst: `ant auth login` (or set ANTHROPIC_API_KEY), then restart.")
        q = st.text_input("Question for the analyst (optional)", placeholder="Is this a good way to express a Q1 squeeze?")
        lang = st.selectbox("Language", ["English", "Français"])
        if st.button("Run AI analysis", disabled=not ai_available()):
            from energylab.ai.analyst import analyze
            from energylab.ai.tools import LabSession

            status = st.status("Analyst working...", expanded=True)

            def on_msg(msg):
                for b in msg.content:
                    if getattr(b, "type", None) == "tool_use":
                        status.write(f"→ {b.name}({', '.join(f'{k}={v}' for k, v in (b.input or {}).items())})")

            try:
                result = analyze(LabSession.build(trade, snap), q or None, language=lang, on_message=on_msg)
                ss["report"] = result
                status.update(label=f"Done · {len(result.tool_calls)} tool calls", state="complete")
            except Exception as e:
                status.update(label="Failed", state="error")
                st.error(str(e))
        if ss.get("report"):
            st.markdown(ss["report"].report)


# ---------------------------------------------------------------- Monitor

def page_monitor():
    st.subheader("Monitor: cracks, spreads, stats, ML")
    try:
        sp = load_spreads()
    except Exception as e:
        st.error(f"spreads unavailable: {e}")
        return
    if sp.empty:
        st.warning("No data.")
        return
    from energylab.monitor import ml, scan, stats

    flags = scan(sp)
    sev = {"alert": "🔴", "warn": "🟠", "info": "🔵"}
    with st.expander(f"Flags ({len(flags)})", expanded=True):
        for f in sorted(flags, key=lambda f: ["alert", "warn", "info"].index(f.severity)):
            st.write(f"{sev.get(f.severity, '')} **{f.name}** · {f.message}")
    col = st.selectbox("Spread", list(sp.columns))
    s = sp[col].dropna()
    c1, c2 = st.columns(2)
    c1.plotly_chart(line(s.tail(1500), col), use_container_width=True)
    z = pd.DataFrame({"rolling z (252d)": stats.rolling_z(s, 252), "seasonal z (5y)": stats.seasonal_z(s)})
    c2.plotly_chart(line(z.tail(1500), "z-scores"), use_container_width=True)
    m = st.columns(4)
    hl = stats.half_life(s.tail(756))
    m[0].metric("Half-life (3y)", f"{hl:.0f} d" if np.isfinite(hl) else "n/a")
    adf = stats.adf(s.tail(756))
    m[1].metric("ADF p-value (3y)", f"{adf.get('pvalue', float('nan')):.3f}")
    m[2].metric("Percentile (1y)", f"{stats.percentile_rank(s, 252).iloc[-1]:.0%}")
    m[3].metric("Last", f"{s.iloc[-1]:.2f}")
    st.markdown("##### ML diagnostics (descriptive, not forecasts of returns)")
    base = st.selectbox("Series for ML", list(load_spreads().columns) + SYMBOLS, index=len(sp.columns))
    series = sp[base].dropna() if base in sp else load_history(PRODUCTS[base].yahoo_continuous)["close"].dropna()
    if st.button("Run regimes / anomalies / HAR vol"):
        rets = series.diff() if base in sp else np.log(series).diff()
        rg = ml.regimes(rets.dropna())
        fig = go.Figure(go.Scatter(x=series.index, y=series.values, mode="lines", name=base))
        lab = rg.iloc[:, 0].reindex(series.index)
        for k in sorted(lab.dropna().unique()):
            idx = lab[lab == k].index
            fig.add_trace(go.Scatter(x=idx, y=series.reindex(idx), mode="markers", marker=dict(size=3), name=f"regime {int(k)}"))
        fig.update_layout(title="Volatility regimes (causal GMM)", height=360)
        st.plotly_chart(fig, use_container_width=True)
        feats = pd.DataFrame({"ret": rets, "absret": rets.abs(), "vol20": rets.rolling(20).std()}).dropna()
        an = ml.anomalies(feats)
        st.plotly_chart(line(an.tail(1000).rename("anomaly score"), "Anomaly score (causal IsolationForest)", 260),
                        use_container_width=True)
        if base not in sp:
            hf = ml.har_forecast(series)
            st.json(hf.attrs.get("summary", {}))


# ---------------------------------------------------------------- layout

st.title("energylab")
st.caption(DISCLAIMER + f" · {dt.date.today()}")
page = st.sidebar.radio("Lab", ["Trade analyzer", "Data lab", "Monitor"])
{"Trade analyzer": page_trade, "Data lab": page_data, "Monitor": page_monitor}[page]()
