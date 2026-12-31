// Sources of return: today's reading of each documented source (trend, carry, seasonality, mean reversion)
// on every instrument, with how the simple rule has done historically on that instrument.
import { useEffect, useMemo, useState } from "react";
import { api, type EdgeRow } from "../lib/api";
import { fixed } from "../lib/format";
import { useAsync } from "../components/hooks";
import { Spark, XYChart } from "../components/XYChart";

const SOURCES: { id: string; label: string; what: string }[] = [
  { id: "tsmom_12_1", label: "Trend 12-1m", what: "Long if the past 12 months' return, skipping the last month, is positive; short otherwise. The best documented anomaly in futures: it has paid across a century of data, mostly in large, persistent moves." },
  { id: "trend_3m", label: "Trend 3m", what: "Same rule on 3 months: faster, more turnover, more whipsaw in ranges." },
  { id: "carry", label: "Carry", what: "Long backwardated, short contango futures: you earn the roll as the contract converges to spot. In commodities carry reflects inventories (theory of storage): low stocks, backwardation, positive carry." },
  { id: "seasonal", label: "Seasonality", what: "Long in calendar months that rose on average in previous years, short in months that fell. Strong in gas and products (heating and driving seasons), weak in crude." },
  { id: "mean_reversion", label: "Mean reversion", what: "Short a spread above its 1-year mean, long below, sized by the z-score. Spreads between related products are tied by physical arbitrage (refining, shipping, substitution)." },
  { id: "spread_trend", label: "Spread trend", what: "Follow the 3-month change of a spread. Pays when margins re-price to a new regime (refinery outages, sanctions, export bans)." },
];
const KINDS = ["Outright", "Cracks", "Products", "Regional", "Inter-commodity"];
const num = (v: number | null | undefined): v is number => v != null && Number.isFinite(v);
type SortKey = "score" | "sharpe" | "sharpe_3y" | "sharpe_h2" | "t_stat" | "strength";
const stable = (r: EdgeRow) => num(r.sharpe_h1) && num(r.sharpe_h2) && r.sharpe_h1 > 0 && r.sharpe_h2 > 0;
const signCol = (v: number | null | undefined) => (num(v) ? (v > 0 ? "var(--series-1)" : "var(--series-2)") : undefined);

function heat(v: number | null | undefined): string {
  if (!num(v)) return "transparent";
  const a = Math.min(Math.abs(v) / 1.0, 1);
  return v >= 0 ? `rgba(51, 140, 237, ${0.12 + 0.55 * a})` : `rgba(231, 102, 36, ${0.12 + 0.55 * a})`;
}

function Bar({ v, w: width = 90 }: { v: number | null; w?: number }) {
  if (!num(v)) return <span className="dim">—</span>;
  const w = Math.min(Math.abs(v), 1) * 50;
  return (
    <span style={{ position: "relative", display: "inline-block", width, height: 8, background: "var(--panel-3)", verticalAlign: "middle" }}>
      <i style={{ position: "absolute", left: "50%", top: -2, bottom: -2, width: 1, background: "var(--text-3)" }} />
      <i style={{ position: "absolute", top: 0, bottom: 0, left: v >= 0 ? "50%" : `${50 - w}%`, width: `${w}%`, background: v >= 0 ? "var(--series-1)" : "var(--series-2)" }} />
    </span>
  );
}

export function Edge() {
  const e = useAsync(api.edge);
  const [src, setSrc] = useState<string | null>(null);
  const [kind, setKind] = useState<string | null>(null);
  const [sort, setSort] = useState<SortKey>("score");
  const [sel, setSel] = useState<string | null>(null);
  useEffect(() => { e.run(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const rows = useMemo(() => {
    const r = (e.data?.rows ?? []).filter((x) => (!src || x.source === src) && (!kind || x.kind === kind));
    const key = (x: EdgeRow) => (sort === "strength" ? Math.abs(x.strength ?? 0) : (x[sort] as number | null) ?? -99);
    return [...r].sort((a, b) => key(b) - key(a));
  }, [e.data, src, kind, sort]);
  const keyOf = (r: EdgeRow) => `${r.instrument}:${r.source}`;
  const cur = rows.find((r) => keyOf(r) === sel) ?? rows[0];

  const outr = useMemo(() => {
    const m = new Map<string, Map<string, EdgeRow>>();
    (e.data?.rows ?? []).filter((r) => r.kind === "Outright").forEach((r) => {
      if (!m.has(r.instrument)) m.set(r.instrument, new Map());
      m.get(r.instrument)!.set(r.source, r);
    });
    return m;
  }, [e.data]);
  const active = (e.data?.rows ?? []).filter((r) => r.score > 0.15);

  const th = (k: SortKey, label: string, title?: string) => (
    <th className="num" title={title} style={{ cursor: "pointer", color: sort === k ? "var(--text)" : undefined }} onClick={() => setSort(k)}>{label}{sort === k ? " ▾" : ""}</th>
  );

  return (
    <div className="view page">
      <section className="panel">
        <div className="sumstrip">
          <div style={{ minWidth: 240 }}>
            <div className="dim" style={{ fontSize: 10, textTransform: "uppercase", letterSpacing: "0.06em" }}>Sources of return</div>
            <div style={{ fontSize: 15, fontWeight: 600, marginTop: 2 }}>Where returns have come from</div>
            <div className="dim" style={{ fontSize: 11, marginTop: 2 }}>trend · carry · seasonality · mean reversion, on every instrument</div>
          </div>
          <div className="sumcell"><div className="mono" style={{ fontSize: 22 }}>{e.data?.rows.length ?? "—"}</div><div className="dim kk">signals scanned</div></div>
          <div className="sumcell"><div className="mono" style={{ fontSize: 22, color: "var(--series-1)" }}>{e.data ? e.data.rows.filter((r) => num(r.sharpe) && r.sharpe > 0.3).length : "—"}</div><div className="dim kk">net Sharpe &gt; 0.3</div></div>
          <div className="sumcell"><div className="mono" style={{ fontSize: 22 }}>{e.data ? e.data.rows.filter((r) => stable(r) && (r.sharpe ?? 0) > 0.3).length : "—"}</div><div className="dim kk">…and paid in both halves</div></div>
          <div className="sumcell" title="Holm-Bonferroni adjustment across every rule on the screen, 5% level"><div className="mono" style={{ fontSize: 22, color: e.data && e.data.rows.some((r) => r.significant) ? "var(--series-1)" : "var(--text-3)" }}>{e.data ? e.data.rows.filter((r) => r.significant).length : "—"}</div><div className="dim kk">survive multiple testing</div></div>
          <div className="sumcell"><div className="mono" style={{ fontSize: 22, color: "var(--accent)" }}>{e.data ? active.length : "—"}</div><div className="dim kk">active and historically paid</div></div>
          <div className="sumcell" style={{ flex: 1, alignItems: "flex-start", textAlign: "left" }}>
            <div className="dim kk" style={{ marginBottom: 4 }}>Strongest now (signal × past Sharpe)</div>
            {(e.data?.rows ?? []).slice(0, 3).map((r) => (
              <div key={keyOf(r)} style={{ fontSize: 11.5, lineHeight: 1.6, cursor: "pointer", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: "100%" }} onClick={() => setSel(keyOf(r))}>
                <b style={{ fontWeight: 600 }}>{r.name}</b> <span className="muted">{r.label} · {r.signal_text} · {r.side}</span> <span className="mono dim">SR {fixed(r.sharpe, 2)}</span>
              </div>
            ))}
          </div>
          {e.loading && <span className="spin" />}
        </div>
        {e.error && <div className="err">{e.error}</div>}
        {e.data && (
          <div className="interp" style={{ padding: "8px 12px", borderTop: "1px solid var(--line)" }}>
            <p style={{ margin: 0 }}>
              {e.data.rows.some((r) => r.significant)
                ? <><b>{e.data.rows.filter((r) => r.significant).map((r) => `${r.name} ${r.label.toLowerCase()}`).join(", ")}</b> survive{e.data.rows.filter((r) => r.significant).length === 1 ? "s" : ""} the correction for testing {e.data.rows.length} rules at once. Everything else is consistent with luck.</>
                : <>With {e.data.rows.length} rules tested at once, about {Math.round(e.data.rows.length * 0.05)} would show |t| &gt; 2 by luck alone, and <b>none survives the multiple-testing correction</b> net of costs. Read the screen as a description of what has paid, not as signals.</>}
              {" "}Results are net of costs and roll days are removed from every leg.
            </p>
          </div>
        )}
      </section>

      {/* ---------------- matrix */}
      <div className="sec-h"><h2>Has each source paid on each product?</h2><span className="dim">net annualised Sharpe of the simple rule, full history · blue paid, orange lost · arrow = today's side</span></div>
      <section className="panel">
        <table className="grid heat">
          <thead><tr><th>Product</th>{SOURCES.slice(0, 4).map((s) => <th key={s.id} className="num" title={s.what}>{s.label}</th>)}<th className="num">Last 3y avg</th></tr></thead>
          <tbody>
            {[...outr.entries()].map(([inst, m]) => {
              const r3 = [...m.values()].map((r) => r.sharpe_3y).filter(num);
              return (
                <tr key={inst}>
                  <td><b className="mono" style={{ fontWeight: 600 }}>{inst}</b> <span className="dim" style={{ fontSize: 10.5 }}>{[...m.values()][0]?.name}</span></td>
                  {SOURCES.slice(0, 4).map((s) => {
                    const r = m.get(s.id);
                    return (
                      <td key={s.id} className="num click" style={{ background: heat(r?.sharpe) }} onClick={() => r && setSel(keyOf(r))} title={r ? `${r.signal_text}\n3y Sharpe ${fixed(r.sharpe_3y, 2)} · t ${fixed(r.t_stat, 1)} · ${r.years.toFixed(0)}y` : ""}>
                        {r?.side && <span className="dim" style={{ marginRight: 6 }}>{r.side === "long" ? "▲" : "▼"}</span>}{fixed(r?.sharpe, 2)}
                      </td>
                    );
                  })}
                  <td className="num" style={{ background: heat(r3.length ? r3.reduce((a, b) => a + b) / r3.length : null) }}>{r3.length ? fixed(r3.reduce((a, b) => a + b) / r3.length, 2) : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      {/* ---------------- board */}
      <div className="sec-h">
        <h2>Signal board</h2><span className="dim">click a row for the history</span>
        <span style={{ flex: 1 }} />
        <div className="chips">
          <button className={`chip ${src == null ? "on" : ""}`} onClick={() => setSrc(null)}>All sources</button>
          {SOURCES.map((s) => <button key={s.id} className={`chip ${src === s.id ? "on" : ""}`} onClick={() => setSrc(s.id)}>{s.label}</button>)}
        </div>
        <div className="chips">
          <button className={`chip ${kind == null ? "on" : ""}`} onClick={() => setKind(null)}>All</button>
          {KINDS.map((k) => <button key={k} className={`chip ${kind === k ? "on" : ""}`} onClick={() => setKind(k)}>{k}</button>)}
        </div>
      </div>
      <div className="detail-grid" style={{ gridTemplateColumns: "minmax(0,1fr) 400px" }}>
        <section className="panel">
          <div style={{ overflow: "auto", maxHeight: 620 }}>
            <table className="grid">
              <thead><tr>
                <th>Instrument</th><th>Source</th><th>Today</th><th>Side</th>{th("strength", "Strength", "today's signal, scaled to -1..+1")}
                {th("sharpe", "Net SR", "full history, net of costs")}<th className="num" title="before costs">Gross</th><th className="num" title="net Sharpe in the first and second half of the sample: a real effect should pay in both">1st · 2nd half</th>{th("sharpe_3y", "3y")}{th("t_stat", "t", "net Sharpe × √years")}<th className="num" title="Holm-adjusted p-value across every rule on the screen">p adj</th><th className="num" title="annual turnover in multiples of the average position">Turn</th><th className="num">Yrs</th><th>5y P&amp;L</th>{th("score", "Score", "|strength| × max(net Sharpe, 0), halved unless it paid in both halves")}
              </tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={keyOf(r)} className={`click ${cur && keyOf(cur) === keyOf(r) ? "sel" : ""}`} onClick={() => setSel(keyOf(r))}>
                    <td><b style={{ fontWeight: 600 }}>{r.name}</b> <span className="grp">{r.kind}</span></td>
                    <td>{r.label}</td>
                    <td className="mono dim" style={{ maxWidth: 140, overflow: "hidden", textOverflow: "ellipsis" }} title={r.signal_text}>{r.signal_text}</td>
                    <td>{r.side ? <span className={r.side === "long" ? "up" : "down"}>{r.side}</span> : <span className="dim">flat</span>}</td>
                    <td style={{ width: 70 }}><Bar v={r.strength} w={60} /></td>
                    <td className="num" style={{ background: heat(r.sharpe) }}>{fixed(r.sharpe, 2)}</td>
                    <td className="num dim">{fixed(r.sharpe_gross, 2)}</td>
                    <td className="num"><span style={{ color: signCol(r.sharpe_h1) }}>{fixed(r.sharpe_h1, 2)}</span><span className="dim"> · </span><span style={{ color: signCol(r.sharpe_h2) }}>{fixed(r.sharpe_h2, 2)}</span></td>
                    <td className="num" style={{ color: signCol(r.sharpe_3y) }}>{fixed(r.sharpe_3y, 2)}</td>
                    <td className="num" style={{ color: num(r.t_stat) && Math.abs(r.t_stat) >= 2 ? "var(--text)" : "var(--text-3)" }}>{fixed(r.t_stat, 1)}</td>
                    <td className="num" style={{ color: r.significant ? "var(--series-1)" : "var(--text-3)" }}>{num(r.p_adj) ? (r.p_adj >= 0.995 ? "1" : r.p_adj.toFixed(2)) : "—"}{r.significant ? " ✓" : ""}</td>
                    <td className="num dim">{num(r.turnover) ? `${r.turnover.toFixed(0)}×` : "—"}</td>
                    <td className="num dim">{r.years.toFixed(0)}</td>
                    <td style={{ width: 70 }}><Spark data={r.equity.map((v, i) => [String(i), v] as [string, number])} w={64} /></td>
                    <td className="num">{r.score > 0 ? r.score.toFixed(2) : <span className="dim">0</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        {cur && <EdgeDetail r={cur} />}
      </div>

      <div className="note" style={{ padding: "4px 2px 16px" }}>
        Each rule is traded on daily closes with the position set at the previous close and scaled to {(e.data?.target_vol ?? 0.1) * 100}% annualised volatility, on continuous front-month series.
        Roll days are removed from every leg: the jump when the front contract changes is not a return anyone earns, and on spreads it is big enough to fake an edge (before this correction, fading cracks looked like a 0.7 Sharpe; it is about zero).
        Costs are one-way, as a share of price ({e.data?.costs ? Object.entries(e.data.costs).map(([k, v]) => `${k} ${(v * 1e4).toFixed(1)}bp`).join(", ") : "—"}), charged on every change of position and on every roll; spread costs add up the legs.
        Carry history uses the roll gap as a monthly proxy of the curve slope. Calendar spreads are left out: one contract pair mixes the time-to-expiry drift with market moves.
        A Sharpe ratio estimated on N years has a standard error near 1/√N (about ±0.3 on 10 years); the p adj column corrects for testing every rule at once (Holm). This is a research screen of where returns have come from, not a recommendation.
      </div>
    </div>
  );
}

function EdgeDetail({ r }: { r: EdgeRow }) {
  const s = SOURCES.find((x) => x.id === r.source);
  const months = r.months ? Object.entries(r.months).sort((a, b) => Number(a[0]) - Number(b[0])) : null;
  const MN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return (
    <section className="panel">
      <div className="panel-h"><span className="title">{r.name} · {r.label}</span><span className="spacer" /><span style={{ textTransform: "none" }}>{r.ref}</span></div>
      <div style={{ padding: 10 }}>
        <div className="kpis" style={{ gridTemplateColumns: "repeat(2, 1fr)" }}>
          <div className="kpi"><div className="k">today</div><div className="v" style={{ fontSize: 12.5 }}>{r.side ?? "flat"}</div><div className="s" title={r.signal_text}>{r.signal_text}</div></div>
          <div className="kpi"><div className="k">net Sharpe · 3y</div><div className="v">{fixed(r.sharpe, 2)} · {fixed(r.sharpe_3y, 2)}</div><div className="s">± {fixed(r.se, 2)} (1 s.e.) · gross {fixed(r.sharpe_gross, 2)}</div></div>
          <div className="kpi"><div className="k">t-stat · p adj</div><div className="v" style={{ color: r.significant ? "var(--series-1)" : undefined }}>{fixed(r.t_stat, 1)} · {num(r.p_adj) ? r.p_adj.toFixed(2) : "—"}</div><div className="s">{r.significant ? "survives multiple testing" : "not significant after correction"}</div></div>
          <div className="kpi"><div className="k">1st · 2nd half</div><div className="v"><span style={{ color: signCol(r.sharpe_h1) }}>{fixed(r.sharpe_h1, 2)}</span> · <span style={{ color: signCol(r.sharpe_h2) }}>{fixed(r.sharpe_h2, 2)}</span></div><div className="s">{stable(r) ? "paid in both halves" : "not stable across halves"}</div></div>
          <div className="kpi"><div className="k">cost drag · turnover</div><div className="v">{fixed(r.cost_drag, 2)} · {num(r.turnover) ? `${r.turnover.toFixed(0)}×/yr` : "—"}</div><div className="s">Sharpe lost to costs</div></div>
          <div className="kpi"><div className="k">hit · history</div><div className="v">{num(r.hit) ? `${(r.hit * 100).toFixed(0)}%` : "—"}</div><div className="s">{r.years.toFixed(1)} years</div></div>
        </div>
        <div style={{ height: 190, marginTop: 10 }}>
          {r.equity.length > 2 ? <XYChart x={r.equity.map((_, i) => i)} series={[{ name: "cumulative P&L (vol units)", y: r.equity.map((v) => v - r.equity[0]), color: "var(--series-1)", shadeZero: true }]}
            xFormat={(v) => `${((v - r.equity.length) / 52).toFixed(0)}y`} tipX={(v) => `${((r.equity.length - v) / 52).toFixed(1)} years ago`} yFormat={(v) => v.toFixed(2)} /> : <div className="empty">Not enough history</div>}
        </div>
        <div className="dim" style={{ fontSize: 10.5 }}>last 5 years, weekly, cumulative daily returns of the rule at {10}% target vol</div>
        {months && (
          <div style={{ marginTop: 10 }}>
            <div className="dim kk" style={{ marginBottom: 4 }}>Average return by calendar month (previous years)</div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(12, 1fr)", gap: 2 }}>
              {months.map(([k, v]) => (
                <div key={k} title={`${MN[Number(k) - 1]}: ${(v.mean * 100).toFixed(1)}% avg · hit ${(v.hit * 100).toFixed(0)}% · t ${fixed(v.t, 1)} · ${v.n} years`}
                  style={{ background: heat(v.mean * 10), padding: "6px 0", textAlign: "center", fontSize: 10 }} className="mono">
                  <div className="dim">{MN[Number(k) - 1]}</div>
                  <div>{(v.mean * 100).toFixed(1)}</div>
                </div>
              ))}
            </div>
          </div>
        )}
        <div className="interp" style={{ marginTop: 10 }}><p>{s?.what}</p></div>
      </div>
    </section>
  );
}
