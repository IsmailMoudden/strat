import { useEffect, useMemo } from "react";
import { api } from "../lib/api";
import { contractLabel, dte, fixed, pct, px, tone, volPct } from "../lib/format";
import { useAsync } from "../components/hooks";
import { Spark, XYChart } from "../components/XYChart";
import { TimeChart, type TPane } from "../components/TimeChart";
import type { Ctx } from "../App";

export function Curves({ market, product, setProduct, contract, setContract, setView }: Ctx) {
  const prod = market.products.find((p) => p.symbol === product)!;
  const hist = useAsync(api.history);
  useEffect(() => { hist.run(product, 3); }, [product]); // eslint-disable-line react-hooks/exhaustive-deps

  const rows = prod.contracts;
  const x = rows.map((_, i) => i);
  const fw = rows.map((r) => r.forward);
  const shape = rows.length > 1 ? (fw[0] > fw[1] ? "Backwardation" : "Contango") : "—";
  const m1m2 = rows.length > 1 ? fw[0] - fw[1] : null;
  const m1m6 = rows.length > 5 ? fw[0] - fw[5] : null;

  const panes = useMemo<TPane[]>(() => hist.data ? [{ series: [{ type: "candles", data: hist.data.bars }] }] : [], [hist.data]);

  return (
    <div className="view" style={{ gridTemplateColumns: "300px minmax(0,1fr) minmax(0,1fr)", gridTemplateRows: "minmax(0,1fr) minmax(0,1fr)" }}>
      <section className="panel" style={{ gridRow: "1 / 3" }}>
        <div className="panel-h"><span className="title">Products</span><span className="spacer" /><span>front month</span></div>
        <div className="panel-b flush">
          <table className="grid">
            <thead><tr><th>Sym</th><th className="num">Last</th><th className="num">Chg</th><th /></tr></thead>
            <tbody>
              {market.products.map((p) => (
                <tr key={p.symbol} className={`click ${p.symbol === product ? "sel" : ""}`} onClick={() => setProduct(p.symbol)}>
                  <td><div className="mono" style={{ fontWeight: 600 }}>{p.symbol}</div><div className="dim" style={{ fontSize: 10 }}>{p.unit}</div></td>
                  <td className="num">{px(p.front?.last, p.symbol)}</td>
                  <td className={`num ${tone(p.front?.change)}`}>{pct(p.front?.change_pct, 2, true)}</td>
                  <td style={{ width: 70 }}>{p.front && <Spark data={p.front.spark} w={64} />}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="note" style={{ padding: 10 }}>{prod.name} · {prod.exchange} · {prod.multiplier.toLocaleString()} {prod.unit.split("/")[1] ?? "units"} per lot · {prod.currency}</div>
        </div>
      </section>

      <section className="panel">
        <div className="panel-h"><span className="title">{product} forward curve</span><span className="spacer" />
          <span className="mono" style={{ textTransform: "none" }}>{shape} · M1–M2 <span className={tone(m1m2)}>{fixed(m1m2, 3, true)}</span> · M1–M6 <span className={tone(m1m6)}>{fixed(m1m6, 3, true)}</span></span>
        </div>
        <div style={{ flex: 1, minHeight: 0 }}>
          {rows.length > 1 ? (
            <XYChart x={x} series={[{ name: "Forward", y: fw, color: "var(--series-1)" }]} zero={false} pad={0.12}
              xFormat={(i) => (Number.isInteger(i) && rows[i] ? contractLabel(rows[i].contract) : "")}
              yFormat={(v) => px(v, product)} tipX={(i) => rows[i]?.contract ?? ""}
              points={rows.map((r, i) => ({ x: i, y: r.forward, color: r.contract === contract ? "var(--accent)" : "var(--series-1)" }))} />
          ) : <div className="empty">Only the front contract is available for {product} on the free feed</div>}
        </div>
      </section>

      <section className="panel">
        <div className="panel-h"><span className="title">ATM vol term structure</span><span className="spacer" /><span style={{ textTransform: "none" }}>proxy · %</span></div>
        <div style={{ flex: 1, minHeight: 0 }}>
          {rows.length > 1 && (
            <XYChart x={x} series={[{ name: "ATM vol %", y: rows.map((r) => (r.atm_vol ?? NaN) * 100), color: "var(--series-2)" }]} zero={false} pad={0.15}
              xFormat={(i) => (Number.isInteger(i) && rows[i] ? contractLabel(rows[i].contract) : "")} yFormat={(v) => v.toFixed(1)} tipX={(i) => rows[i]?.contract ?? ""} />
          )}
        </div>
      </section>

      <section className="panel">
        <div className="panel-h"><span className="title">Contracts</span><span className="spacer" /><span style={{ textTransform: "none" }}>click to price options</span></div>
        <div className="panel-b flush">
          <table className="grid">
            <thead><tr><th>Contract</th><th>Opt. expiry</th><th className="num">DTE</th><th className="num">Forward</th><th className="num">vs prev</th><th className="num">ATM vol</th></tr></thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.contract} className={`click ${r.contract === contract ? "sel" : ""}`} onClick={() => { setContract(r.contract); setView("structure"); }}>
                  <td className="mono">{r.contract} <span className="dim">{contractLabel(r.contract)}</span></td>
                  <td className="mono muted">{r.option_expiry}</td>
                  <td className="num">{dte(r.option_expiry, market.asof)}</td>
                  <td className="num">{px(r.forward, product)}</td>
                  <td className={`num ${tone(i ? r.forward - rows[i - 1].forward : null)}`}>{i ? fixed(r.forward - rows[i - 1].forward, 3, true) : ""}</td>
                  <td className="num">{volPct(r.atm_vol)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <div className="panel-h"><span className="title">{product} front month · 3y daily</span><span className="spacer" />{hist.loading && <span className="spin" />}</div>
        <div style={{ flex: 1, minHeight: 0 }}>
          {hist.error ? <div className="err">{hist.error}</div> : <TimeChart panes={panes} digits={product === "HO" || product === "RB" ? 4 : product === "NG" ? 3 : 2} />}
        </div>
      </section>
    </div>
  );
}
