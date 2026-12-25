// Stochastic models of one product: which return model fits, what each says, Monte Carlo of the price,
// volatility term structure and forecast race, regime probabilities and the curve model.
import { useEffect, useMemo, useState } from "react";
import { api, type ModelsOut, type SimOut } from "../lib/api";
import { fixed, volPct } from "../lib/format";
import { useAsync } from "../components/hooks";
import { XYChart } from "../components/XYChart";
import { TimeChart, type TPane } from "../components/TimeChart";

const PRODUCTS = ["CL", "BZ", "HO", "RB", "NG", "TTF"];
const SIM_MODELS: { id: string; label: string; note: string }[] = [
  { id: "gbm", label: "GBM", note: "constant vol, lognormal (Black-76 world)" },
  { id: "ou", label: "Mean-reverting", note: "OU on log price towards the 3y level" },
  { id: "merton", label: "Jump-diffusion", note: "Merton: diffusion + Poisson jumps" },
  { id: "garch_fhs", label: "GARCH-FHS", note: "GARCH vol from today + bootstrapped shocks" },
  { id: "bootstrap", label: "Bootstrap", note: "5-day blocks of historical returns" },
];
const HORIZONS = [[21, "1m"], [63, "3m"], [126, "6m"], [252, "1y"]] as const;
const num = (v: number | null | undefined): v is number => v != null && Number.isFinite(v);
const pc = (v: number | null | undefined, d = 1) => (num(v) ? `${(v * 100).toFixed(d)}%` : "—");

function Card({ title, tag, children, refText }: { title: string; tag?: string; children: React.ReactNode; refText: string }) {
  return (
    <div className="lcard" style={{ display: "flex", flexDirection: "column" }}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 8 }}>
        <span style={{ fontWeight: 600, fontSize: 13 }}>{title}</span>
        {tag && <span className="badge">{tag}</span>}
      </div>
      <div style={{ flex: 1, marginTop: 6 }}>{children}</div>
      <div className="refs">{refText}</div>
    </div>
  );
}

function P({ k, v, hint }: { k: string; v: string; hint?: string }) {
  return (
    <div title={hint} style={{ display: "flex", justifyContent: "space-between", gap: 10, lineHeight: 1.75 }}>
      <span className="dim">{k}</span><span className="mono">{v}</span>
    </div>
  );
}

function Say({ children }: { children: React.ReactNode }) {
  return <div style={{ marginTop: 8, fontSize: 11.5, lineHeight: 1.55, color: "var(--text-2)" }}>{children}</div>;
}

function Hist({ sim, levels }: { sim: SimOut; levels: number[] }) {
  const { edges, counts } = sim.hist;
  const W = 100, H = 100;
  const max = Math.max(...counts);
  const lo = edges[0], hi = edges[edges.length - 1];
  const X = (v: number) => ((v - lo) / (hi - lo)) * W;
  return (
    <div style={{ position: "relative" }}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" width="100%" height={130} style={{ display: "block" }}>
        {counts.map((c, i) => {
          const x0 = X(edges[i]), x1 = X(edges[i + 1]);
          const mid = (edges[i] + edges[i + 1]) / 2;
          return <rect key={i} x={x0 + 0.1} width={Math.max(x1 - x0 - 0.2, 0.1)} y={H - (c / max) * (H - 4)} height={(c / max) * (H - 4)}
            fill={mid >= sim.s0 ? "var(--series-1)" : "var(--series-2)"} opacity={0.75} />;
        })}
        <line x1={X(sim.s0)} x2={X(sim.s0)} y1={0} y2={H} stroke="var(--text)" strokeWidth={0.4} vectorEffect="non-scaling-stroke" />
        {levels.filter((l) => l > lo && l < hi).map((l) => <line key={l} x1={X(l)} x2={X(l)} y1={0} y2={H} stroke="var(--accent)" strokeDasharray="2 2" strokeWidth={1} vectorEffect="non-scaling-stroke" />)}
      </svg>
      <div className="mono dim" style={{ display: "flex", justifyContent: "space-between", fontSize: 10 }}>
        <span>{fixed(lo, 2)}</span><span>price at horizon (0.5–99.5%) · white = today · amber = levels</span><span>{fixed(hi, 2)}</span>
      </div>
    </div>
  );
}

export function Models({ product, setProduct }: { product: string; setProduct: (s: string) => void }) {
  const sym = PRODUCTS.includes(product) ? product : "CL";
  const m = useAsync(api.models);
  const [model, setModel] = useState("garch_fhs");
  const [horizon, setHorizon] = useState(63);
  const [levelsText, setLevelsText] = useState("");
  const [drift, setDrift] = useState(false);
  const [sims, setSims] = useState<Record<string, SimOut | string>>({});
  const [simBusy, setSimBusy] = useState(false);

  useEffect(() => { m.run(sym); setLevelsText(""); }, [sym]); // eslint-disable-line react-hooks/exhaustive-deps
  const d = m.data?.symbol === sym ? m.data : undefined;

  const levels = useMemo(() => {
    const typed = levelsText.split(/[,\s]+/).map(Number).filter((v) => Number.isFinite(v) && v > 0);
    if (typed.length || !d) return typed;
    const r = (v: number) => Number(v.toPrecision(3));
    return [r(d.last * 1.2), r(d.last * 1.1), r(d.last * 0.9), r(d.last * 0.8)];
  }, [levelsText, d]);

  useEffect(() => {
    if (!d) return;
    let live = true;
    setSimBusy(true);
    Promise.all(SIM_MODELS.map((s) => api.simulate(sym, { model: s.id, horizon, levels, drift }).then((r) => [s.id, r] as const).catch((e) => [s.id, (e as Error).message] as const)))
      .then((res) => { if (live) setSims(Object.fromEntries(res)); })
      .finally(() => live && setSimBusy(false));
    return () => { live = false; };
  }, [d, horizon, levels.join(","), drift]); // eslint-disable-line react-hooks/exhaustive-deps

  const sim = typeof sims[model] === "object" ? (sims[model] as SimOut) : undefined;

  return (
    <div className="view page">
      <section className="panel">
        <div className="sumstrip">
          <div style={{ minWidth: 230 }}>
            <div className="dim" style={{ fontSize: 10, textTransform: "uppercase", letterSpacing: "0.06em" }}>Stochastic models</div>
            <div style={{ fontSize: 15, fontWeight: 600, marginTop: 2 }}>{d?.name ?? sym}</div>
            <div className="dim" style={{ fontSize: 11, marginTop: 2 }}>{d ? `${fixed(d.last, sym === "HO" || sym === "RB" ? 4 : 2)} ${d.unit} · ${d.date} · fitted on ${d.n} days since ${d.start}` : "fitting…"}</div>
          </div>
          <div className="chips" style={{ alignSelf: "center" }}>
            {PRODUCTS.map((p) => <button key={p} className={`chip ${p === sym ? "on" : ""}`} onClick={() => setProduct(p)}>{p}</button>)}
          </div>
          {d && <>
            <div className="sumcell"><div className="mono" style={{ fontSize: 18 }}>{volPct(d.garch.current_vol)}</div><div className="dim kk">GARCH vol now</div></div>
            <div className="sumcell"><div className="mono" style={{ fontSize: 18 }}>{volPct(d.garch.long_run_vol)}</div><div className="dim kk">long-run vol</div></div>
            <div className="sumcell"><div className="mono" style={{ fontSize: 18 }}>{pc(d.merton.jump_share, 0)}</div><div className="dim kk">variance from jumps</div></div>
            <div className="sumcell"><div className="mono" style={{ fontSize: 18, color: num(d.markov.p_stressed) && d.markov.p_stressed > 0.5 ? "var(--warn)" : undefined }}>{pc(d.markov.p_stressed, 0)}</div><div className="dim kk">P(stressed regime)</div></div>
            <div className="sumcell"><div className="mono" style={{ fontSize: 18 }}>{num(d.ou.half_life) ? `${d.ou.half_life.toFixed(0)}d` : "—"}</div><div className="dim kk">price half-life (3y)</div></div>
          </>}
          {m.loading && <span className="spin" />}
        </div>
        {m.error && <div className="err">{m.error}</div>}
      </section>

      {d && <>
        {/* ---------------- model fit */}
        <div className="sec-h"><h2>Which model describes the returns</h2><span className="dim">daily returns, roll days removed, last {d.n} days · ranked by AIC (lower is better)</span></div>
        <div className="detail-grid">
          <section className="panel">
            <table className="grid">
              <thead><tr><th>Model</th><th className="num">Params</th><th className="num">Log-lik</th><th className="num">ΔAIC</th><th style={{ width: "40%" }} /></tr></thead>
              <tbody>
                {d.ranking.map((r, i) => {
                  const maxd = Math.max(...d.ranking.map((x) => x.d_aic), 1);
                  return (
                    <tr key={r.key}>
                      <td><b style={{ fontWeight: i === 0 ? 600 : 400 }}>{r.model}</b>{i === 0 && <span className="badge" style={{ marginLeft: 6, color: "var(--up)", borderColor: "var(--up)" }}>best</span>}</td>
                      <td className="num dim">{r.k}</td>
                      <td className="num">{r.loglik.toFixed(0)}</td>
                      <td className="num">{r.d_aic.toFixed(1)}</td>
                      <td><span className="pbar"><i style={{ width: `${Math.max(2, (r.d_aic / maxd) * 100)}%`, background: i === 0 ? "var(--up)" : "var(--text-3)" }} /></span></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </section>
          <section className="panel"><div className="interp">
            <p>ΔAIC above 10 means the data strongly prefer the better model (Burnham &amp; Anderson 2002). The ranking shows what matters for pricing and risk on {sym}:
              {" "}{d.ranking[0].key === "garch" ? "volatility clustering dominates, so a constant-vol model misprices both quiet and stressed periods." : d.ranking[0].key === "markov" ? "returns switch between distinct calm and stressed regimes." : "fat tails matter more than vol dynamics."}</p>
            <p>The normal model is last by a wide margin: Black-76 with one flat vol understates both the tails and the time variation of risk. That is why desks quote a smile and re-mark vol daily.</p>
          </div></section>
        </div>

        <div className="lgrid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(250px, 1fr))" }}>
          <Card title="Normal / GBM" tag="Black-76" refText="Black (1976); Samuelson (1965)">
            <P k="vol σ" v={volPct(d.gbm.sigma)} /><P k="drift μ" v={pc(d.gbm.mu)} hint="historical, not risk-neutral" />
            <Say>The benchmark for pricing. One number for risk at every horizon and every level.</Say>
          </Card>
          <Card title="Student-t returns" tag="fat tails" refText="Praetz (1972); Blattberg & Gonedes (1974)">
            <P k="degrees of freedom ν" v={fixed(d.t.nu, 2)} /><P k="excess kurtosis" v={fixed(d.t.kurtosis, 1)} /><P k="skew" v={fixed(d.t.skew, 2, true)} />
            <Say>{num(d.t.nu) && d.t.nu < 5 ? `ν ≈ ${d.t.nu.toFixed(1)}: tails far heavier than normal; a 4σ day is common, not rare.` : "Moderately heavy tails."}</Say>
          </Card>
          <Card title="Mean-reverting price" tag="Schwartz 1" refText="Schwartz (1997) model 1; Ornstein-Uhlenbeck on ln S">
            <P k="speed κ" v={num(d.ou.kappa) ? `${d.ou.kappa.toFixed(2)} /yr` : "none"} /><P k="half-life" v={num(d.ou.half_life) ? `${d.ou.half_life.toFixed(0)} trading days` : "—"} />
            <P k="level θ" v={fixed(d.ou.theta, 2)} /><P k="vol σ" v={volPct(d.ou.sigma)} />
            <Say>{num(d.ou.theta) ? `Over 3 years the price has pulled towards ${fixed(d.ou.theta, 2)}; today it is ${pc(d.ou.last / d.ou.theta - 1, 0)} ${d.ou.last > d.ou.theta ? "above" : "below"}. Estimates of κ are biased up in short samples: treat the half-life as a lower bound.` : "No mean reversion detected in the 3-year window."}</Say>
          </Card>
          <Card title="Merton jump-diffusion" tag="jumps" refText="Merton (1976); Clewlow & Strickland (2000)">
            <P k="diffusion vol" v={volPct(d.merton.sigma)} /><P k="jumps / year" v={fixed(d.merton.lambda, 1)} />
            <P k="jump size" v={`${pc(d.merton.jump_mean)} ± ${pc(d.merton.jump_std)}`} /><P k="variance from jumps" v={pc(d.merton.jump_share, 0)} />
            <Say>About {fixed(d.merton.lambda, 0)} jumps a year of typical size {pc(d.merton.jump_std)} carry {pc(d.merton.jump_share, 0)} of the variance: short-dated wings should be priced above a diffusion smile.</Say>
          </Card>
          <Card title="GARCH(1,1)" tag="vol clustering" refText="Bollerslev (1986); Engle & Mezrich (1996) variance targeting">
            <P k="α (shock)" v={fixed(d.garch.alpha, 3)} /><P k="β (memory)" v={fixed(d.garch.beta, 3)} />
            <P k="persistence α+β" v={fixed(d.garch.persistence, 3)} /><P k="shock half-life" v={num(d.garch.half_life) ? `${d.garch.half_life.toFixed(0)}d` : "—"} />
            <Say>Vol is {volPct(d.garch.current_vol)} now against {volPct(d.garch.long_run_vol)} long-run; half of any gap closes in about {num(d.garch.half_life) ? d.garch.half_life.toFixed(0) : "—"} trading days. {d.garch.current_vol < d.garch.long_run_vol ? "Short-dated vol is low against its own history." : "Short-dated vol is above its long-run level."}</Say>
          </Card>
          <Card title="Markov switching" tag="regimes" refText="Hamilton (1989); filtered probabilities">
            {d.markov.regimes ? <>
              <P k="calm vol / duration" v={`${volPct(d.markov.regimes[0].vol)} · ${fixed(d.markov.regimes[0].duration, 0)}d`} />
              <P k="stressed vol / duration" v={`${volPct(d.markov.regimes[1].vol)} · ${fixed(d.markov.regimes[1].duration, 0)}d`} />
              <P k="P(stressed) today" v={pc(d.markov.p_stressed, 0)} /><P k="time in stress" v={pc(d.markov.share_stressed, 0)} />
              <Say>{num(d.markov.p_stressed) && d.markov.p_stressed > 0.5 ? "The filter puts today in the stressed regime." : "The filter puts today in the calm regime."} Regimes last {fixed(d.markov.regimes[0].duration, 0)} and {fixed(d.markov.regimes[1].duration, 0)} days on average.</Say>
            </> : <div className="dim">Fit failed: {d.markov.error}</div>}
          </Card>
        </div>

        {/* ---------------- Monte Carlo */}
        <div className="sec-h">
          <h2>Monte Carlo</h2><span className="dim">4,000 paths · {drift ? "historical drift" : "martingale (no drift, like a futures price)"}</span>
          <span style={{ flex: 1 }} />
          {simBusy && <span className="spin" />}
          <div className="seg">{SIM_MODELS.map((s) => <button key={s.id} className={model === s.id ? "on" : ""} onClick={() => setModel(s.id)} title={s.note}>{s.label}</button>)}</div>
          <div className="seg">{HORIZONS.map(([h, l]) => <button key={h} className={horizon === h ? "on" : ""} onClick={() => setHorizon(h)}>{l}</button>)}</div>
          <input className="field" style={{ width: 150 }} placeholder={levels.join(", ")} value={levelsText} onChange={(e) => setLevelsText(e.target.value)} title="Price levels to test, comma separated" />
          <label className="dim" style={{ display: "flex", gap: 4, alignItems: "center", fontSize: 11 }}><input type="checkbox" checked={drift} onChange={(e) => setDrift(e.target.checked)} /> drift</label>
        </div>
        <div className="detail-grid">
          <section className="panel" style={{ height: 360 }}>
            <div className="panel-h"><span className="title">{SIM_MODELS.find((s) => s.id === model)?.label} paths</span><span className="spacer" /><span style={{ textTransform: "none" }}>{SIM_MODELS.find((s) => s.id === model)?.note} · bands 5–95% and 25–75%</span></div>
            {typeof sims[model] === "string" && <div className="err">{sims[model] as string}</div>}
            {sim && <div style={{ flex: 1, minHeight: 0 }}>
              <XYChart x={sim.days} zero={false}
                bands={[{ lo: sim.bands.p5, hi: sim.bands.p95, color: "var(--series-1)", opacity: 0.1 }, { lo: sim.bands.p25, hi: sim.bands.p75, color: "var(--series-1)", opacity: 0.18 }]}
                series={[
                  ...sim.sample.slice(0, 16).map((p, i) => ({ name: `path ${i}`, y: p, color: "#6f7883", width: 0.8, opacity: 0.35, noTip: true })),
                  { name: "95th", y: sim.bands.p95, color: "#4a535e", width: 1 },
                  { name: "median", y: sim.bands.p50, color: "var(--series-1)", width: 2 },
                  { name: "5th", y: sim.bands.p5, color: "#4a535e", width: 1 },
                ]}
                points={levels.map((l) => ({ x: sim.horizon, y: l, label: String(l), color: "var(--accent)", shape: l > sim.s0 ? "tri-down" as const : "tri-up" as const }))}
                xFormat={(v) => `${v.toFixed(0)}d`} tipX={(v) => `T+${v.toFixed(0)} trading days`} yFormat={(v) => v.toFixed(sym === "HO" || sym === "RB" ? 3 : 2)} />
            </div>}
          </section>
          <section className="panel">
            <div className="panel-h"><span className="title">At the horizon</span></div>
            {sim && <div style={{ padding: 10 }}>
              <Hist sim={sim} levels={levels} />
              <div className="kpis" style={{ marginTop: 8 }}>
                <div className="kpi"><div className="k">5% / 95%</div><div className="v">{fixed(sim.terminal.p5, 2)} / {fixed(sim.terminal.p95, 2)}</div></div>
                <div className="kpi"><div className="k">VaR 95 / ES 95</div><div className="v">{pc(sim.terminal.var95)} / {pc(sim.terminal.es95)}</div><div className="s">of price, long 1 unit</div></div>
                <div className="kpi"><div className="k">Path vol</div><div className="v">{volPct(sim.terminal.vol_realised)}</div></div>
                <div className="kpi"><div className="k">Skew / kurt (log)</div><div className="v">{fixed(sim.terminal.skew, 2, true)} / {fixed(sim.terminal.kurt, 1)}</div></div>
              </div>
            </div>}
          </section>
        </div>
        <section className="panel">
          <div className="panel-h"><span className="title">Model risk</span><span className="spacer" /><span style={{ textTransform: "none" }}>same horizon, same levels, five models · P(end beyond) / P(touch before horizon)</span></div>
          <div style={{ overflowX: "auto" }}>
            <table className="grid">
              <thead><tr><th>Model</th><th className="num">5%</th><th className="num">median</th><th className="num">95%</th><th className="num">VaR 95</th><th className="num">ES 95</th>
                {levels.map((l) => <th key={l} className="num">{l > (d.last) ? "≥" : "≤"} {l}</th>)}</tr></thead>
              <tbody>
                {SIM_MODELS.map((s) => {
                  const r = sims[s.id];
                  if (typeof r !== "object") return <tr key={s.id}><td>{s.label}</td><td colSpan={5 + levels.length} className="dim">{r ?? "…"}</td></tr>;
                  return (
                    <tr key={s.id} className={`click ${s.id === model ? "sel" : ""}`} onClick={() => setModel(s.id)}>
                      <td>{s.label}</td>
                      <td className="num">{fixed(r.terminal.p5, 2)}</td><td className="num">{fixed(r.bands.p50[r.bands.p50.length - 1], 2)}</td><td className="num">{fixed(r.terminal.p95, 2)}</td>
                      <td className="num">{pc(r.terminal.var95)}</td><td className="num">{pc(r.terminal.es95)}</td>
                      {r.levels.map((l) => <td key={l.level} className="num">{pc(l.p_end_beyond, 0)} <span className="dim">/ {pc(l.p_touch, 0)}</span></td>)}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="note" style={{ padding: "6px 10px" }}>The spread across rows is model risk: the same position looks safer or riskier depending on the dynamics assumed. A touch probability is roughly twice the end-beyond probability for a driftless diffusion (reflection principle); mean reversion lowers it for far levels.</div>
        </section>

        {/* ---------------- volatility */}
        <div className="sec-h"><h2>Volatility</h2><span className="dim">GARCH term structure from today · conditional vol against 20d realised · forecast race out of sample</span></div>
        <div className="three">
          <section className="panel" style={{ height: 300 }}>
            <div className="panel-h"><span className="title">GARCH vol term structure</span></div>
            <div style={{ flex: 1, minHeight: 0 }}>
              <XYChart x={d.garch.term.days} zero={false}
                series={[{ name: "average to horizon (option vol)", y: d.garch.term.avg.map((v) => v * 100), color: "var(--series-1)" },
                  { name: "instantaneous", y: d.garch.term.inst.map((v) => v * 100), color: "var(--series-2)", width: 1, dash: "4 3" },
                  { name: "long-run", y: d.garch.term.days.map(() => d.garch.long_run_vol * 100), color: "#4a535e", width: 1 }]}
                xFormat={(v) => `${v.toFixed(0)}d`} yFormat={(v) => `${v.toFixed(0)}%`} tipX={(v) => `${v.toFixed(0)} trading days`} />
            </div>
          </section>
          <section className="panel" style={{ height: 300 }}>
            <div className="panel-h"><span className="title">Conditional vs realised vol</span><span className="spacer" /><span style={{ textTransform: "none" }}>3y</span></div>
            <div style={{ flex: 1, minHeight: 0 }}>
              <TimeChart digits={1} panes={[{ series: [
                { type: "line", data: d.rv20.map(([t, v]) => [t, v * 100] as [string, number]), color: "#6f7883", width: 1, title: "RV 20d" },
                { type: "line", data: d.garch.cond_vol.map(([t, v]) => [t, v * 100] as [string, number]), color: "#338ced", width: 2, title: "GARCH" },
              ] }]} />
            </div>
          </section>
          <section className="panel" style={{ height: 300 }}>
            <div className="panel-h"><span className="title">Forecast race</span><span className="spacer" /><span style={{ textTransform: "none" }}>1-day ahead since {d.horse.test_start}</span></div>
            <table className="grid">
              <thead><tr><th>Model</th><th className="num" title="Mean QLIKE minus EWMA's; negative = better than RiskMetrics">ΔQLIKE</th><th className="num" title="Mincer-Zarnowitz R² of squared return on forecast">MZ R²</th><th className="num">avg vol</th></tr></thead>
              <tbody>{d.horse.rows.map((r, i) => (
                <tr key={r.model}><td>{i === 0 && <span style={{ color: "var(--up)" }}>● </span>}{r.model}</td>
                  <td className="num" style={{ color: num(r.vs_ewma) && r.vs_ewma < 0 ? "var(--up)" : num(r.vs_ewma) && r.vs_ewma > 0 ? "var(--down)" : undefined }}>{fixed(r.vs_ewma, 4, true)}</td>
                  <td className="num">{fixed(r.mz_r2, 3)}</td><td className="num">{volPct(r.mean_vol)}</td></tr>
              ))}</tbody>
            </table>
            <div className="note" style={{ padding: "8px 10px" }}>QLIKE (Patton 2011) ranks variance forecasts consistently even with a noisy proxy (squared returns). GARCH parameters come from data before the test window only; HAR is re-estimated monthly.</div>
          </section>
        </div>

        {/* ---------------- regimes + curve */}
        <div className="two">
          <section className="panel" style={{ height: 300 }}>
            <div className="panel-h"><span className="title">Probability of the stressed regime</span><span className="spacer" /><span style={{ textTransform: "none" }}>filtered (real time) and smoothed (hindsight)</span></div>
            {d.markov.filtered ? <div style={{ flex: 1, minHeight: 0 }}>
              <TimeChart digits={2} panes={[{ series: [
                { type: "area", data: d.markov.filtered, color: "#e76624", title: "filtered" },
                { type: "line", data: d.markov.smoothed ?? [], color: "#6f7883", width: 1, title: "smoothed" },
              ], hlines: [{ value: 0.5, color: "#4a535e" }] } as TPane]} />
            </div> : <div className="empty">{d.markov.error}</div>}
          </section>
          <CurvePanel d={d} />
        </div>

        <div className="note" style={{ padding: "4px 2px 16px" }}>
          Models are fitted by maximum likelihood (Merton, GARCH, Markov) or least squares (AR(1), curve) on Yahoo's continuous front-month series with the return on each roll day removed.
          Simulations are for sizing and risk, not forecasts: the martingale setting keeps the median near today's price on purpose. Parameter uncertainty is not shown and is large for jump and regime models.
        </div>
      </>}
    </div>
  );
}

function CurvePanel({ d }: { d: ModelsOut }) {
  const c = d.curve;
  return (
    <section className="panel" style={{ height: 300 }}>
      <div className="panel-h"><span className="title">Curve model</span><span className="spacer" /><span style={{ textTransform: "none" }}>Schwartz one-factor{c?.seasonal_amp_pct != null ? " + seasonal (Sørensen 2002)" : ""}</span></div>
      {c ? <div style={{ display: "flex", flex: 1, minHeight: 0 }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <XYChart x={c.grid} zero={false}
            series={[{ name: "model", y: c.grid_fit, color: "var(--series-1)" }]}
            points={c.T.map((t, i) => ({ x: t, y: c.market[i], color: "var(--text)" }))}
            xFormat={(v) => `${v.toFixed(1)}y`} tipX={(v) => `${v.toFixed(2)} years`} yFormat={(v) => v.toFixed(d.symbol === "HO" || d.symbol === "RB" ? 3 : 2)} />
        </div>
        <div className="kpis" style={{ gridTemplateColumns: "1fr", width: 150, alignContent: "start" }}>
          <div className="kpi"><div className="k">implied spot</div><div className="v">{fixed(c.spot, 2)}</div></div>
          <div className="kpi"><div className="k">κ · half-life</div><div className="v">{c.kappa.toFixed(2)} · {c.half_life_years.toFixed(1)}y</div></div>
          <div className="kpi"><div className="k">long-run price</div><div className="v">{c.long_run == null ? "—" : fixed(c.long_run, 2)}</div><div className="s">{c.long_run == null ? "curve too flat to tell" : "risk-neutral"}</div></div>
          {c.seasonal_amp_pct != null && <div className="kpi"><div className="k">seasonal swing</div><div className="v">{c.seasonal_amp_pct.toFixed(1)}%</div></div>}
          <div className="kpi"><div className="k">fit error</div><div className="v" style={{ color: c.rmse_pct > 3 ? "var(--warn)" : undefined }}>{c.rmse_pct.toFixed(2)}%</div><div className="s">{c.rmse_pct > 3 ? "poor fit: curve has kinks" : "rms of log prices"}</div></div>
        </div>
      </div> : <div className="empty">No per-contract curve for this product</div>}
    </section>
  );
}
