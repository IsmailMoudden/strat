import type { Market } from "../lib/api";

export function Notes({ market, ai }: { market: Market; ai: { available: boolean; model: string } | null }) {
  return (
    <div className="view" style={{ gridTemplateColumns: "minmax(0,1fr) minmax(0,1fr)", gridTemplateRows: "minmax(0,1fr)" }}>
      <section className="panel">
        <div className="panel-h"><span className="title">Market snapshot</span><span className="spacer" /><span className="mono" style={{ textTransform: "none" }}>as of {market.asof} · cached {market.cached_at.slice(11, 16)}</span></div>
        <div className="panel-b">
          <table className="grid" style={{ marginBottom: 14 }}>
            <tbody>
              <tr><td className="muted">Source</td><td>{market.source}</td></tr>
              <tr><td className="muted">Discount rate</td><td className="mono">{(market.rate * 100).toFixed(2)}% (assumption)</td></tr>
              <tr><td className="muted">Contracts</td><td className="mono">{market.products.reduce((s, p) => s + p.contracts.length, 0)}</td></tr>
              <tr><td className="muted">AI analyst</td><td>{ai?.available ? `available · ${ai.model}` : "not configured"}</td></tr>
            </tbody>
          </table>
          <div className="note" style={{ fontSize: 11.5 }}>{market.notes.map((n, i) => <div key={i} style={{ marginBottom: 4 }}>· {n}</div>)}</div>
        </div>
      </section>
      <section className="panel">
        <div className="panel-h"><span className="title">Method & limits</span></div>
        <div className="panel-b note" style={{ fontSize: 12, lineHeight: 1.7 }}>
          <p><b style={{ color: "var(--text)" }}>Pricing.</b> Options on futures are priced with Black-76 (Bachelier available in the library). Greeks are analytic and shown in money: Δ in lots, vega per vol point, theta per calendar day.</p>
          <p><b style={{ color: "var(--text)" }}>Vols.</b> Free feeds carry no option quotes on energy futures. ATM vol is a blend of 22/66/252-day realized vol times an IV/RV ratio (1.10), decaying toward long-run vol along the curve. A parametric smile adds a product skew (put skew for oil, call skew for gas). Type your own vol into any leg to override.</p>
          <p><b style={{ color: "var(--text)" }}>Scenarios.</b> Spot shocks move every forward by the same percentage. Vol shocks are absolute points. Time decay uses calendar days to each leg's option expiry.</p>
          <p><b style={{ color: "var(--text)" }}>Backtest.</b> Re-enters the structure at the same moneyness and tenor on the front-month continuous series and marks it with the model. Roll gaps show up as P&L and there is no calendar-spread risk. Read it as a stress history, not an executable track record.</p>
          <p><b style={{ color: "var(--text)" }}>Monitor.</b> Spreads are built from front-month closes. z-scores, seasonal z and half-life use only past data at each date; the HAR vol forecast is refit on rolling past windows. Models that failed the walk-forward audit were removed from the screens (docs/MODEL_AUDIT.md in the repo).</p>
          <p><b style={{ color: "var(--text)" }}>Keyboard.</b> <kbd>/</kbd> ticket · <kbd>p</kbd> presets · <kbd>?</kbd> syntax · <kbd>1</kbd>–<kbd>6</kbd> analysis tabs · <kbd>Alt</kbd>+<kbd>1</kbd>–<kbd>5</kbd> screens · <kbd>↑</kbd>/<kbd>↓</kbd> in a strike or vol cell steps it (<kbd>Shift</kbd> ×5) · <kbd>Esc</kbd> leaves a field.</p>
        </div>
      </section>
    </div>
  );
}
