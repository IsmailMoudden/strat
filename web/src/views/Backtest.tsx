import { useMemo, useState } from "react";
import { api, type Backtest, type LegIn } from "../lib/api";
import { compact, fixed, money, pct, tone } from "../lib/format";
import { useAsync } from "../components/hooks";
import { TimeChart, type TPane } from "../components/TimeChart";
import type { Leg } from "../App";

export function BacktestPanel({ legs }: { legs: Leg[] }) {
  const [p, setP] = useState({ years: 10, hold_days: 0, iv_rv_ratio: 1.1, vol_source: "realized" as "realized" | "ovx", ovx_adjust: 0, cost_per_lot: 0, entry_every: "M" as "M" | "W" });
  const bt = useAsync((l: LegIn[], q: typeof p) => api.backtest(l, q));
  const run = () => bt.run(legs.map(({ id: _id, ...l }) => l), p);
  const set = (k: keyof typeof p) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setP({ ...p, [k]: k === "entry_every" || k === "vol_source" ? e.target.value : k === "ovx_adjust" ? Number(e.target.value) / 100 : Number(e.target.value) });

  return (
    <div style={{ flex: 1, display: "flex", flexDirection: "column", minHeight: 0 }}>
      <div style={{ display: "flex", gap: 12, alignItems: "flex-end", padding: "8px 10px", borderBottom: "1px solid var(--line)" }}>
        <label className="lbl">Years<input className="field mono" type="number" min={1} max={20} value={p.years} onChange={set("years")} style={{ width: 64 }} /></label>
        <label className="lbl">Entry<select className="field" value={p.entry_every} onChange={set("entry_every")} style={{ width: 90 }}><option value="M">Monthly</option><option value="W">Weekly</option></select></label>
        <label className="lbl" title="0 = hold to expiry">Hold days<input className="field mono" type="number" min={0} max={365} value={p.hold_days} onChange={set("hold_days")} style={{ width: 70 }} /></label>
        <label className="lbl" title="Where the ATM implied vol of each entry comes from. OVX (Cboe, USO options) is market implied vol for crude: CL and BZ only">Vol<select className="field" value={p.vol_source} onChange={set("vol_source")} style={{ width: 118 }}><option value="realized">Realized × ratio</option><option value="ovx">OVX (crude)</option></select></label>
        {p.vol_source === "realized"
          ? <label className="lbl" title="Implied vol assumed = realized vol × ratio">IV / RV<input className="field mono" type="number" step={0.05} min={0.3} max={4} value={p.iv_rv_ratio} onChange={set("iv_rv_ratio")} style={{ width: 70 }} /></label>
          : <label className="lbl" title="Vol points taken off OVX: it follows the VIX method, which includes the skew, so it sits above at-the-money vol (often 1-3 points)">OVX − pts<input className="field mono" type="number" step={0.5} min={0} max={20} value={Math.round(p.ovx_adjust * 1000) / 10} onChange={set("ovx_adjust")} style={{ width: 64 }} /></label>}
        <label className="lbl" title="Round-trip cost is charged on entry and exit">Cost / lot $<input className="field mono" type="number" min={0} step={1} value={p.cost_per_lot} onChange={set("cost_per_lot")} style={{ width: 80 }} /></label>
        <button className="btn primary" onClick={run} disabled={bt.loading}>{bt.loading ? <span className="spin" /> : "▶"} Run backtest</button>
        <span className="note" style={{ flex: 1, textAlign: "right" }}>Same moneyness and tenor re-entered on the front-month continuous series, model-priced.</span>
      </div>
      {bt.error && <div className="err">{bt.error}</div>}
      {!bt.data && !bt.error && <div className="empty">{bt.loading ? "Replaying…" : "Set parameters and run"}</div>}
      {bt.data && <Result r={bt.data} />}
    </div>
  );
}

function Result({ r }: { r: Backtest }) {
  const s = r.stats, t = s.trades ?? {};
  const panes = useMemo<TPane[]>(() => [
    { series: [{ type: "area", data: r.equity, color: "#338ced", title: "Cumulative P&L" }], weight: 3, hlines: [{ value: 0, color: "#6f7883" }] },
    { series: [{ type: "area", data: r.drawdown, color: "#dc3c3d", title: "Drawdown", negative: true }], weight: 1 },
  ], [r]);
  const [view, setView] = useState<"chart" | "trades" | "notes">("chart");
  return (
    <div style={{ flex: 1, display: "flex", flexDirection: "column", minHeight: 0 }}>
      <div className="kpi-row">
        <K k="Total P&L" v={money(s.total, true)} c={tone(s.total)} />
        <K k="Trades" v={String(t.n ?? r.trades.length)} />
        <K k="Hit rate" v={pct(t.hit_rate, 0)} />
        <K k="Avg win / loss" v={`${compact(t.avg_win, true)} / ${compact(t.avg_loss, true)}`} />
        <K k="Worst trade" v={money(t.worst, true)} c={tone(t.worst)} />
        <K k="Profit factor" v={fixed(t.profit_factor, 2)} />
        <K k="Sharpe (daily)" v={fixed(s.sharpe, 2)} />
        <K k="Max drawdown" v={money(s.max_drawdown, true)} c="down" />
      </div>
      <div className="tabs" style={{ height: 28 }}>
        {(["chart", "trades", "notes"] as const).map((v) => <button key={v} className={view === v ? "on" : ""} onClick={() => setView(v)} style={{ textTransform: "capitalize" }}>{v === "notes" ? "Assumptions" : v}</button>)}
        <span style={{ flex: 1 }} />
        <span className="mono dim" style={{ fontSize: 10.5, alignSelf: "center", paddingRight: 10 }}>{r.template}</span>
      </div>
      <div style={{ flex: 1, minHeight: 0, overflow: "auto" }}>
        {view === "chart" && <div style={{ height: "100%", minHeight: 240 }}><TimeChart panes={panes} digits={0} /></div>}
        {view === "trades" && (
          <table className="grid">
            <thead><tr><th>Entry</th><th>Exit</th><th className="num">Entry F</th><th className="num">Exit F</th><th className="num">Entry vol</th><th className="num">Entry value</th><th className="num">P&L</th><th className="num">Worst</th><th className="num">Best</th><th>Exit</th></tr></thead>
            <tbody>
              {r.trades.slice().reverse().map((x, i) => (
                <tr key={i}>
                  <td className="mono">{x.entry_date}</td><td className="mono">{x.exit_date}</td>
                  <td className="num">{fixed(x.entry_F, 2)}</td><td className="num">{fixed(x.exit_F, 2)}</td>
                  <td className="num">{x.entry_vol == null ? "—" : (x.entry_vol * 100).toFixed(1)}</td>
                  <td className="num">{money(x.entry_value)}</td>
                  <td className={`num ${tone(x.pnl)}`}>{money(x.pnl, true)}</td>
                  <td className="num down">{money(x.min_pnl, true)}</td>
                  <td className="num up">{money(x.max_pnl, true)}</td>
                  <td className="muted">{x.exit_reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {view === "notes" && <div className="note" style={{ padding: 12, fontSize: 12 }}>{r.assumptions.map((a) => <p key={a} style={{ margin: "0 0 8px" }}>· {a}</p>)}</div>}
      </div>
    </div>
  );
}

const K = ({ k, v, c = "" }: { k: string; v: string; c?: string }) => (
  <div className="kpi"><div className="k">{k}</div><div className={`v ${c}`} style={{ fontSize: 13.5 }}>{v}</div></div>
);
