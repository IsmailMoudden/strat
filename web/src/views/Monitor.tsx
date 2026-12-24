import { useEffect, useMemo, useState } from "react";
import { api, type MlOut, type MonitorDetail } from "../lib/api";
import { fixed, tone } from "../lib/format";
import { useAsync } from "../components/hooks";
import { Spark } from "../components/XYChart";
import { TimeChart, type TPane } from "../components/TimeChart";

const REGIME = ["#338ced", "#e76624", "#00a888"];

function ZBar({ z }: { z: number | null }) {
  if (z == null) return <span className="dim">—</span>;
  const c = Math.max(-3, Math.min(3, z)) / 3;
  const left = c < 0 ? 50 + c * 50 : 50, width = Math.abs(c) * 50;
  const color = Math.abs(z) >= 2 ? "var(--warn)" : "var(--text-3)";
  return <span className="zbar"><i style={{ left: `${left}%`, width: `${width}%`, background: color }} /></span>;
}

export function Monitor() {
  const mon = useAsync(api.monitor);
  const det = useAsync(api.monitorDetail);
  const ml = useAsync(api.monitorMl);
  const [sel, setSel] = useState<string | null>(null);
  const [years, setYears] = useState(5);

  useEffect(() => { mon.run(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!sel && mon.data?.spreads.length) setSel(mon.data.spreads[0].name); }, [mon.data, sel]);
  useEffect(() => { if (sel) { det.run(sel, years); } }, [sel, years]); // eslint-disable-line react-hooks/exhaustive-deps

  const flagsBy = useMemo(() => {
    const m = new Map<string, number>();
    mon.data?.flags.forEach((f) => m.set(f.name, (m.get(f.name) ?? 0) + 1));
    return m;
  }, [mon.data]);
  const worst = (name: string) => mon.data?.flags.find((f) => f.name === name)?.severity;

  return (
    <div className="view" style={{ gridTemplateColumns: "minmax(0,1fr) 380px", gridTemplateRows: "auto minmax(0,1fr)" }}>
      <section className="panel" style={{ gridColumn: 1, gridRow: 1 }}>
        <div className="panel-h"><span className="title">Spread monitor</span><span className="spacer" />{mon.loading && <span className="spin" />}<span style={{ textTransform: "none" }}>daily closes · z vs 1y window</span></div>
        {mon.error && <div className="err">{mon.error}</div>}
        <div style={{ overflow: "auto", maxHeight: 290 }}>
          <table className="grid">
            <thead><tr>
              <th>Spread</th><th className="num">Last</th><th className="num">1d</th><th className="num">5d</th>
              <th className="num">z 1y</th><th /><th className="num" title="vs same time of year, previous 5 years">Seasonal z</th>
              <th className="num" title="Percentile rank over 1y">Pctl</th><th className="num" title="Mean-reversion half-life over the last year, days">Half-life</th><th>120d</th><th>Flags</th>
            </tr></thead>
            <tbody>
              {mon.data?.spreads.map((s) => (
                <tr key={s.name} className={`click ${s.name === sel ? "sel" : ""}`} onClick={() => setSel(s.name)} title={s.description}>
                  <td><div>{s.label}</div><div className="dim" style={{ fontSize: 10 }}>{s.unit} · {s.date}</div></td>
                  <td className="num">{fixed(s.last, 2)}</td>
                  <td className={`num ${tone(s.chg_1d)}`}>{fixed(s.chg_1d, 2, true)}</td>
                  <td className={`num ${tone(s.chg_5d)}`}>{fixed(s.chg_5d, 2, true)}</td>
                  <td className="num">{fixed(s.z_1y, 2, true)}</td>
                  <td style={{ width: 90 }}><ZBar z={s.z_1y} /></td>
                  <td className="num" style={{ color: Math.abs(s.z_seasonal ?? 0) >= 2 ? "var(--warn)" : undefined }}>{fixed(s.z_seasonal, 2, true)}</td>
                  <td className="num">{s.pct_1y == null ? "—" : s.pct_1y.toFixed(0)}</td>
                  <td className="num">{s.half_life == null || s.half_life > 500 ? "—" : s.half_life.toFixed(0)}</td>
                  <td style={{ width: 96 }}><Spark data={s.spark} w={90} color="var(--series-1)" /></td>
                  <td>{flagsBy.get(s.name) ? <span className={`sev ${worst(s.name)}`}>{flagsBy.get(s.name)}</span> : <span className="dim">—</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel" style={{ gridColumn: 2, gridRow: "1 / 3" }}>
        <div className="panel-h"><span className="title">Flags</span><span className="spacer" /><span>{mon.data?.flags.length ?? 0}</span></div>
        <div className="panel-b" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {mon.data?.flags.map((f, i) => (
            <div key={i} style={{ borderLeft: `2px solid var(--${f.severity === "info" ? "info" : f.severity})`, paddingLeft: 10, cursor: "pointer" }} onClick={() => setSel(f.name)}>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}><span className={`sev ${f.severity}`}>{f.severity}</span><span className="mono dim" style={{ fontSize: 10.5 }}>{f.metric} {fixed(f.value, 2)}</span></div>
              <div style={{ marginTop: 3, color: "var(--text-2)", lineHeight: 1.5 }}>{f.message}</div>
            </div>
          ))}
          {mon.data && !mon.data.flags.length && <div className="empty">No flags today</div>}
          <div className="note">Flags describe the latest observation against its own history. They are diagnostics, not trade signals.</div>
        </div>
      </section>

      <section className="panel" style={{ gridColumn: 1, gridRow: 2 }}>
        <div className="panel-h">
          <span className="title">{det.data?.label ?? sel}</span>
          <span style={{ textTransform: "none", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} className="dim">{det.data?.description}</span>
          <span className="spacer" />
          {det.loading && <span className="spin" />}
          <div className="seg">{[1, 3, 5, 10].map((y) => <button key={y} className={years === y ? "on" : ""} onClick={() => setYears(y)}>{y}y</button>)}</div>
          <button className="btn" onClick={() => sel && ml.run(sel, years)} disabled={ml.loading || !sel}>{ml.loading ? <span className="spin" /> : null} ML diagnostics</button>
        </div>
        <div style={{ flex: 1, display: "grid", gridTemplateColumns: ml.data && ml.data.name === sel ? "1fr 1fr" : "1fr", minHeight: 0 }}>
          {det.data ? <Detail d={det.data} /> : <div className="empty">{det.error ?? "Select a spread"}</div>}
          {ml.data && ml.data.name === sel && <Ml m={ml.data} />}
        </div>
        {ml.error && <div className="err">{ml.error}</div>}
      </section>
    </div>
  );
}

function Detail({ d }: { d: MonitorDetail }) {
  const panes = useMemo<TPane[]>(() => [
    {
      series: [
        { type: "line", data: d.upper, color: "#2c333c", width: 1, title: "+2σ", priceLine: false },
        { type: "line", data: d.lower, color: "#2c333c", width: 1, title: "−2σ", priceLine: false },
        { type: "line", data: d.mean, color: "#6f7883", width: 1, title: "1y mean", priceLine: false },
        { type: "line", data: d.series, color: "#338ced", width: 2, title: d.unit },
      ], weight: 3,
    },
    {
      series: [
        { type: "line", data: d.z, color: "#338ced", width: 1, title: "z 1y" },
        { type: "line", data: d.z_seasonal, color: "#e76624", width: 1, title: "seasonal z" },
      ], weight: 1.4, hlines: [{ value: 2, color: "#2c333c" }, { value: 0, color: "#6f7883" }, { value: -2, color: "#2c333c" }],
    },
  ], [d]);
  return (
    <div style={{ display: "flex", flexDirection: "column", minHeight: 0 }}>
      <div className="legend" style={{ padding: "6px 10px" }}>
        <span><i style={{ background: "var(--series-1)" }} />{d.label}</span>
        <span><i style={{ background: "#6f7883" }} />1y mean ±2σ</span>
        <span><i style={{ background: "var(--series-2)" }} />seasonal z</span>
        <span style={{ flex: 1 }} />
        <span className="mono dim">ADF p {fixed(d.adf.pvalue, 3)} · half-life {d.half_life == null || d.half_life > 500 ? "—" : d.half_life.toFixed(0) + "d"}</span>
      </div>
      <div style={{ flex: 1, minHeight: 0 }}><TimeChart panes={panes} /></div>
    </div>
  );
}

function Ml({ m }: { m: MlOut }) {
  const panes = useMemo<TPane[]>(() => {
    const reg = new Map(m.regime.map(([t, r]) => [t, r]));
    return [
      { series: [{ type: "line", data: m.series.map(([t, v]) => ({ time: t, value: v, color: REGIME[reg.get(t) ?? -1] ?? "#6f7883" })), color: "#6f7883", width: 2, title: "by regime" }], weight: 3 },
      { series: [{ type: "histogram", data: m.anomaly.map(([t, v]) => ({ time: t, value: v, color: v > 0.6 ? "#fbb315" : "#2c333c" })), color: "#2c333c", title: "anomaly" }], weight: 1.2 },
    ];
  }, [m]);
  return (
    <div style={{ display: "flex", flexDirection: "column", minHeight: 0, borderLeft: "1px solid var(--line)" }}>
      <div className="legend" style={{ padding: "6px 10px" }}>
        <span className="dim">Vol regimes (causal GMM):</span>
        {REGIME.map((c, i) => <span key={i}><i className="sq" style={{ background: c }} />{["calm", "normal", "stressed"][i]}</span>)}
        <span><i className="sq" style={{ background: "#fbb315" }} />anomaly &gt; 0.6</span>
      </div>
      <div style={{ flex: 1, minHeight: 0 }}><TimeChart panes={panes} /></div>
      <div className="note" style={{ padding: "4px 10px 8px" }}>Descriptive diagnostics refit on past data only. States are ordered by their mean realized vol (calm → stressed); they are not forecasts.</div>
    </div>
  );
}
