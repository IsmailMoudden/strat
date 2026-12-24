import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Analysis, type Kind, type LegIn } from "../lib/api";
import { parseCommand } from "../lib/command";
import { compact, contractLabel, dte, fixed, money, pct, px, pxDigits, roundTo, strikeStep, tone, volPct } from "../lib/format";
import { isTyping, useKey } from "../components/hooks";
import { XYChart } from "../components/XYChart";
import { withId, type Ctx, type Leg } from "../App";
import { BacktestPanel } from "./Backtest";
import { AnalystPanel } from "./Analyst";

const TABS = ["Payoff", "Scenarios", "Greeks", "Smile", "Backtest", "Analyst"] as const;
type Tab = (typeof TABS)[number];

const validLeg = (l: LegIn, fw: Map<string, number>) =>
  fw.has(l.contract) && l.quantity !== 0 && Number.isFinite(l.quantity) && (l.kind === "future" || (l.strike != null && l.strike > 0));

export function Structure(ctx: Ctx) {
  const { market, product, setProduct, contract, setContract, legs, setLegs, forwards, ai } = ctx;
  const [tab, setTab] = useState<Tab>(() => (localStorage.getItem("el.tab") as Tab) || "Payoff");
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [aErr, setAErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [days, setDays] = useState(0);
  const [help, setHelp] = useState(false);
  const cmdRef = useRef<HTMLInputElement>(null);

  useEffect(() => { localStorage.setItem("el.tab", tab); }, [tab]);

  const prod = market.products.find((p) => p.symbol === product)!;
  const crow = prod?.contracts.find((c) => c.contract === contract);
  const valid = useMemo(() => legs.filter((l) => validLeg(l, forwards)), [legs, forwards]);
  const key = JSON.stringify(valid.map(({ id: _id, ...l }) => l));

  useEffect(() => {
    if (!valid.length) { setAnalysis(null); setAErr(null); return; }
    setBusy(true);
    const t = setTimeout(() => {
      api.analyze(valid.map(({ id: _id, ...l }) => l), days)
        .then((a) => { setAnalysis(a); setAErr(null); })
        .catch((e) => setAErr(e.message))
        .finally(() => setBusy(false));
    }, 180);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, days]);

  useKey((e) => {
    if (e.key === "Escape") { (document.activeElement as HTMLElement)?.blur(); setHelp(false); return; }
    if (isTyping(e) || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === "/") { cmdRef.current?.focus(); e.preventDefault(); }
    else if (e.key === "?") setHelp((h) => !h);
    else if (/^[1-6]$/.test(e.key)) setTab(TABS[Number(e.key) - 1]);
  });

  const F = crow?.forward ?? 0;
  const template = (name: string) => {
    if (!crow) return;
    const step = strikeStep(F);
    const K = roundTo(F, step), w1 = Math.max(roundTo(F * 0.05, step), step), w2 = Math.max(roundTo(F * 0.1, step), step);
    const q = 10;
    const L = (kind: Kind, n: number, strike?: number, c = contract): LegIn => ({ kind, contract: c, quantity: n * q, strike: strike ?? null });
    const idx = prod.contracts.findIndex((c) => c.contract === contract);
    const next = prod.contracts[idx + 1]?.contract;
    const t: Record<string, LegIn[]> = {
      Straddle: [L("call", 1, K), L("put", 1, K)],
      Strangle: [L("put", 1, K - w2), L("call", 1, K + w2)],
      "Call spd": [L("call", 1, K), L("call", -1, K + w2)],
      "Put spd": [L("put", 1, K), L("put", -1, K - w2)],
      "Risk rev": [L("put", -1, K - w2), L("call", 1, K + w2)],
      Fly: [L("call", 1, K - w1), L("call", -2, K), L("call", 1, K + w1)],
      Collar: [L("future", 1), L("put", 1, K - w2), L("call", -1, K + w2)],
      Calendar: next ? [L("future", 1), L("future", -1, undefined, next)] : [],
    };
    if (t[name]?.length) setLegs(t[name].map(withId));
  };

  return (
    <div className="view" style={{ gridTemplateColumns: "minmax(0,1fr) 300px", gridTemplateRows: "auto minmax(0,1fr)" }}>
      {/* ---------------- ticket + blotter */}
      <section className="panel" style={{ position: "relative", gridColumn: 1, gridRow: 1 }}>
        <CommandBar ctx={ctx} inputRef={cmdRef} onHelp={() => setHelp((h) => !h)} />
        {help && <SyntaxHelp onClose={() => setHelp(false)} />}
        <div className="cmd" style={{ height: 36, gap: 10 }}>
          <div className="seg">
            {market.products.filter((p) => p.contracts.length > 1).map((p) => (
              <button key={p.symbol} className={p.symbol === product ? "on" : ""} onClick={() => setProduct(p.symbol)}>{p.symbol}</button>
            ))}
          </div>
          <select className="field mono" value={contract} onChange={(e) => setContract(e.target.value)} style={{ width: 132 }}>
            {prod?.contracts.map((c) => <option key={c.contract} value={c.contract}>{c.contract} · {contractLabel(c.contract)}</option>)}
          </select>
          {crow && (
            <span className="mono muted" style={{ fontSize: 11, whiteSpace: "nowrap" }}>
              F <span style={{ color: "var(--text)" }}>{px(crow.forward, contract)}</span>
              <span className="dim"> · </span>ATM <span style={{ color: "var(--text)" }}>{volPct(crow.atm_vol)}%</span>
              <span className="dim"> · </span>{dte(crow.option_expiry, market.asof)}d
            </span>
          )}
          <span style={{ flex: 1 }} />
          {["Straddle", "Strangle", "Call spd", "Put spd", "Risk rev", "Fly", "Collar", "Calendar"].map((n) => (
            <button key={n} className="btn ghost" style={{ padding: "0 7px" }} onClick={() => template(n)} title={`Replace the ticket with a 10-lot ${n.toLowerCase()} on ${contract}`}>{n}</button>
          ))}
          <button className="btn" onClick={() => setLegs([])} disabled={!legs.length}>Clear</button>
        </div>
        <Blotter ctx={ctx} analysis={analysis} />
      </section>

      {/* ---------------- risk */}
      <section className="panel" style={{ gridColumn: 2, gridRow: "1 / 3" }}>
        <div className="panel-h"><span className="title">Risk</span><span className="spacer" />{busy && <span className="spin" />}</div>
        <RiskPanel a={analysis} err={aErr} />
      </section>

      {/* ---------------- analysis */}
      <section className="panel" style={{ gridColumn: 1, gridRow: 2 }}>
        <div className="tabs">
          {TABS.map((t, i) => (
            <button key={t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>{t}<span className="k">{i + 1}</span></button>
          ))}
          <span style={{ flex: 1 }} />
          {analysis && tab === "Payoff" && (
            <div className="legend" style={{ paddingRight: 12 }}>
              <span><i style={{ background: "var(--expiry)" }} />Expiry</span>
              {analysis.payoff.mid && <span><i style={{ background: "var(--series-2)" }} />T+{analysis.payoff.mid_days}d</span>}
              <span><i style={{ background: "var(--series-1)" }} />Today</span>
              <span className="dim">P&L vs {analysis.payoff.basis === "entry" ? "entry" : "model mark"} · USD</span>
            </div>
          )}
        </div>
        <div className="panel-b flush" style={{ display: "flex", flexDirection: "column" }}>
          {!valid.length ? (
            <div className="empty">
              <div>
                <div style={{ color: "var(--text-2)", fontSize: 13, marginBottom: 6 }}>No legs on the ticket</div>
                Press <kbd>/</kbd> and type a ticket, for example <span className="mono accent">b 10 {contract} atm c</span> or <span className="mono accent">cs {contract} {roundTo(F, strikeStep(F))} {roundTo(F * 1.1, strikeStep(F))} x10</span>,
                <br />or pick a template above.
              </div>
            </div>
          ) : aErr && !analysis ? <div className="err">{aErr}</div> : analysis && (
            <>
              {tab === "Payoff" && <PayoffChart a={analysis} />}
              {tab === "Scenarios" && <Scenarios a={analysis} days={days} setDays={setDays} />}
              {tab === "Greeks" && <Greeks a={analysis} />}
              {tab === "Smile" && <Smile a={analysis} />}
              {tab === "Backtest" && <BacktestPanel legs={valid} />}
              {tab === "Analyst" && <AnalystPanel legs={valid} ai={ai} />}
            </>
          )}
        </div>
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ command bar

function CommandBar({ ctx, inputRef, onHelp }: { ctx: Ctx; inputRef: React.RefObject<HTMLInputElement | null>; onHelp: () => void }) {
  const { product, contract, forwards, setLegs, ai } = ctx;
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [hist, setHist] = useState<string[]>(() => JSON.parse(localStorage.getItem("el.hist") ?? "[]"));
  const [hi, setHi] = useState(-1);
  const [parsing, setParsing] = useState(false);
  const contracts = useMemo(() => new Set(forwards.keys()), [forwards]);

  const submit = async () => {
    const t = text.trim();
    if (!t) return;
    const h = [t, ...hist.filter((x) => x !== t)].slice(0, 50);
    setHist(h); setHi(-1); localStorage.setItem("el.hist", JSON.stringify(h));
    const natural = t.startsWith("?");
    const r = natural ? { error: "natural" } : parseCommand(t, { product, contract, forward: (c) => forwards.get(c), contracts });
    if ("legs" in r) {
      setLegs((ls) => [...ls, ...r.legs.map(withId)]);
      setMsg({ ok: true, text: `+ ${r.label}` });
      setText("");
      return;
    }
    if ((natural || t.split(/\s+/).length > 4) && ai?.available) {
      setParsing(true); setMsg({ ok: true, text: "Claude is reading the ticket…" });
      try {
        const p = await api.aiParse(natural ? t.slice(1) : t);
        setLegs((ls) => [...ls, ...p.trade.legs.map(withId)]);
        const extra = [...p.assumptions, ...p.clarifications.map((c) => "? " + c)];
        setMsg({ ok: true, text: `+ ${p.trade.legs.length} leg(s) from Claude${extra.length ? " · " + extra.join(" · ") : ""}` });
        setText("");
      } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
      finally { setParsing(false); }
      return;
    }
    setMsg({ ok: false, text: natural ? "Natural-language tickets need Claude credentials (see Data screen)" : r.error });
  };

  return (
    <div className="cmd">
      <div className="cmd-in">
        <span className="prompt">›</span>
        <input
          ref={inputRef}
          value={text}
          spellCheck={false}
          placeholder={`b 10 ${contract} atm c   ·   straddle ${contract} atm x10   ·   ? sell a 25-delta put spread in March WTI`}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") submit();
            else if (e.key === "ArrowUp" && hist.length) { const n = Math.min(hi + 1, hist.length - 1); setHi(n); setText(hist[n]); e.preventDefault(); }
            else if (e.key === "ArrowDown") { const n = hi - 1; setHi(n); setText(n >= 0 ? hist[n] : ""); e.preventDefault(); }
          }}
        />
        {parsing && <span className="spin" />}
      </div>
      {msg && <span className={`cmd-msg ${msg.ok ? "muted" : "down"}`} title={msg.text}>{msg.text}</span>}
      <button className="btn ghost" onClick={onHelp} title="Ticket syntax (?)">Syntax</button>
    </div>
  );
}

function SyntaxHelp({ onClose }: { onClose: () => void }) {
  const rows: [string, string][] = [
    ["b 10 CLH27 85c", "buy 10 calls, strike 85"],
    ["s 5 h27 70p @1.20", "sell 5 puts on the active product, entry price 1.20"],
    ["+3 NGH27 f   ·   -2 h27 f", "long / short futures"],
    ["b 10 CLH27 atm c v45", "ATM strike, override vol to 45%"],
    ["straddle CLH27 atm x10", "long straddle (prefix s to sell)"],
    ["strangle / cs / ps / rr CLH27 75 95 x10", "strangle, call spread, put spread, risk reversal"],
    ["fly CLH27 75 85 95 x10", "call butterfly 1x-2x1"],
    ["collar CLH27 70 95 x10", "long future + long put + short call"],
    ["cal CLH27 CLM27 x5", "futures calendar (long first, short second)"],
    ["? free text", "parse with Claude (needs credentials)"],
  ];
  return (
    <div className="panel help" onClick={onClose}>
      <div className="panel-h"><span className="title">Ticket syntax</span><span className="spacer" /><kbd>Esc</kbd></div>
      <table className="grid"><tbody>
        {rows.map(([a, b]) => <tr key={a}><td className="mono accent">{a}</td><td className="muted">{b}</td></tr>)}
      </tbody></table>
      <div className="note" style={{ padding: 10 }}>The contract can be omitted (active contract) or given as a month code (h27). <kbd>↑</kbd> recalls previous tickets. Templates replace the ticket; commands append to it.</div>
    </div>
  );
}

// ------------------------------------------------------------------ blotter

function Blotter({ ctx, analysis }: { ctx: Ctx; analysis: Analysis | null }) {
  const { legs, setLegs, market, product } = ctx;
  const update = (id: number, patch: Partial<Leg>) => setLegs((ls) => ls.map((l) => (l.id === id ? { ...l, ...patch } : l)));
  const remove = (id: number) => setLegs((ls) => ls.filter((l) => l.id !== id));
  const byIndex = new Map<number, Analysis["legs"][number]>();
  if (analysis) {
    let j = 0;
    legs.forEach((l, i) => { if (validLeg(l, ctx.forwards) && analysis.legs[j]) byIndex.set(i, analysis.legs[j++]); });
  }
  const allContracts = market.products.flatMap((p) => p.contracts.map((c) => c.contract));
  const totals = analysis?.total;
  const gammaLots = (o?: Analysis["legs"][number]) => (o ? o.gamma / o.multiplier : null);
  const totalGamma = analysis ? analysis.legs.reduce((s, o) => s + o.gamma / o.multiplier, 0) : null;

  return (
    <div style={{ maxHeight: 236, overflow: "auto", minHeight: 92 }}>
      <table className="grid">
        <thead>
          <tr>
            <th style={{ width: 44 }}>Side</th>
            <th className="num" style={{ width: 64 }}>Qty</th>
            <th style={{ width: 92 }}>Contract</th>
            <th style={{ width: 62 }}>Type</th>
            <th className="num" style={{ width: 84 }}>Strike</th>
            <th className="num" style={{ width: 64 }} title="Black vol, %. Blank = proxy surface">Vol %</th>
            <th className="num">Fwd</th>
            <th className="num">Theo</th>
            <th className="num">Value $</th>
            <th className="num" title="Delta in lots">Δ lots</th>
            <th className="num" title="Gamma: change in delta lots per 1.00 price move">Γ</th>
            <th className="num" title="P&L for +1 vol point">Vega $</th>
            <th className="num" title="P&L per calendar day">Θ $/d</th>
            <th className="num">DTE</th>
            <th style={{ width: 24 }} />
          </tr>
        </thead>
        <tbody>
          {legs.map((l, i) => {
            const o = byIndex.get(i);
            const step = strikeStep(ctx.forwards.get(l.contract) ?? 50);
            return (
              <tr key={l.id}>
                <td>
                  <button className={`side ${l.quantity > 0 ? "buy" : "sell"}`} onClick={() => update(l.id, { quantity: -l.quantity })} title="Flip side">
                    {l.quantity > 0 ? "BUY" : "SELL"}
                  </button>
                </td>
                <td><NumIn value={Math.abs(l.quantity)} step={1} onChange={(v) => v > 0 && update(l.id, { quantity: Math.sign(l.quantity) * v })} /></td>
                <td>
                  <select className="cell-in" value={l.contract} onChange={(e) => update(l.id, { contract: e.target.value })}>
                    {allContracts.filter((c) => c.startsWith(l.contract.replace(/[FGHJKMNQUVXZ]\d{2}$/, "")) || c.startsWith(product)).map((c) => <option key={c}>{c}</option>)}
                  </select>
                </td>
                <td>
                  <select className="cell-in" value={l.kind} onChange={(e) => {
                    const kind = e.target.value as Kind;
                    const F = ctx.forwards.get(l.contract) ?? 0;
                    update(l.id, { kind, strike: kind === "future" ? null : l.strike ?? roundTo(F, strikeStep(F)), vol: kind === "future" ? null : l.vol });
                  }}>
                    <option value="call">Call</option><option value="put">Put</option><option value="future">Future</option>
                  </select>
                </td>
                <td>{l.kind === "future" ? <span className="dim" style={{ display: "block", textAlign: "right", paddingRight: 4 }}>—</span> :
                  <NumIn value={l.strike ?? 0} step={step} digits={pxDigits(l.contract)} onChange={(v) => v > 0 && update(l.id, { strike: v })} />}</td>
                <td>{l.kind === "future" ? <span className="dim" style={{ display: "block", textAlign: "right", paddingRight: 4 }}>—</span> :
                  <NumIn value={l.vol != null ? l.vol * 100 : null} placeholder={o?.vol != null ? (o.vol * 100).toFixed(1) : ""} step={0.5} digits={1}
                    onChange={(v) => update(l.id, { vol: v > 0 ? v / 100 : null })} clearable />}</td>
                <td className="num">{px(o?.forward, l.contract)}</td>
                <td className="num">{l.kind === "future" ? "—" : px(o?.price, l.contract)}</td>
                <td className={`num ${tone(o?.value)}`}>{o ? money(o.value) : "—"}</td>
                <td className={`num ${tone(o?.delta_lots)}`}>{fixed(o?.delta_lots, 2, true)}</td>
                <td className="num">{fixed(gammaLots(o), 2, true)}</td>
                <td className={`num ${tone(o?.vega)}`}>{money(o?.vega, true)}</td>
                <td className={`num ${tone(o?.theta)}`}>{money(o?.theta, true)}</td>
                <td className="num muted">{o ? dte(o.expiry, market.asof) : "—"}</td>
                <td><button className="x" onClick={() => remove(l.id)} title="Remove leg">×</button></td>
              </tr>
            );
          })}
          {legs.length > 0 && totals && (
            <tr className="total">
              <td colSpan={8} className="muted" style={{ fontWeight: 500 }}>Net · {legs.length} leg{legs.length > 1 ? "s" : ""}</td>
              <td className={`num ${tone(totals.value)}`}>{money(totals.value)}</td>
              <td className={`num ${tone(totals.delta_lots)}`}>{fixed(totals.delta_lots, 2, true)}</td>
              <td className="num">{fixed(totalGamma, 2, true)}</td>
              <td className={`num ${tone(totals.vega)}`}>{money(totals.vega, true)}</td>
              <td className={`num ${tone(totals.theta)}`}>{money(totals.theta, true)}</td>
              <td /><td />
            </tr>
          )}
          {!legs.length && <tr><td colSpan={15} className="dim" style={{ textAlign: "center", height: 60 }}>Ticket is empty</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

function NumIn({ value, onChange, step = 1, digits, placeholder, clearable }: {
  value: number | null; onChange: (v: number) => void; step?: number; digits?: number; placeholder?: string; clearable?: boolean;
}) {
  const fmt = (v: number | null) => (v == null ? "" : digits != null ? v.toFixed(digits) : String(v));
  const [s, setS] = useState(fmt(value));
  const [focus, setFocus] = useState(false);
  useEffect(() => { if (!focus) setS(fmt(value)); }, [value, focus]); // eslint-disable-line react-hooks/exhaustive-deps
  const commit = (raw: string) => {
    if (raw.trim() === "" && clearable) { onChange(0); return; }
    const v = Number(raw);
    if (Number.isFinite(v)) onChange(v);
  };
  return (
    <input className="cell-in" value={s} placeholder={placeholder} inputMode="decimal"
      onFocus={(e) => { setFocus(true); e.target.select(); }}
      onBlur={() => { setFocus(false); commit(s); }}
      onChange={(e) => setS(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        if (e.key === "ArrowUp" || e.key === "ArrowDown") {
          e.preventDefault();
          const base = Number(s) || Number(placeholder) || 0;
          const mult = e.shiftKey ? 5 : 1;
          const v = Math.max(0, +(base + (e.key === "ArrowUp" ? step : -step) * mult).toFixed(6));
          setS(fmt(v)); onChange(v);
        }
      }} />
  );
}

// ------------------------------------------------------------------ risk

function RiskPanel({ a, err }: { a: Analysis | null; err: string | null }) {
  if (err) return <div className="err">{err}</div>;
  if (!a) return <div className="empty">Add legs to see risk</div>;
  const s = a.summary, g = s.greeks;
  const prem = s.net_premium_entry ?? s.net_premium;
  const gammaLots = a.legs.reduce((t, o) => t + o.gamma / o.multiplier, 0);
  const be = s.breakevens.map((b) => px(b, s.breakeven_contract));
  return (
    <div className="panel-b flush" style={{ display: "flex", flexDirection: "column" }}>
      <div className="kpis">
        <Kpi k={prem >= 0 ? "Premium paid" : "Premium received"} v={money(Math.abs(prem))} s={s.pnl_basis === "entry" ? "at entry prices" : "at model mark"} />
        <Kpi k="Prob. profit" v={s.probability_of_profit == null ? "—" : pct(s.probability_of_profit, 0)} s={s.probability_vol ? `lognormal, σ ${volPct(s.probability_vol)}%` : ""} />
        <Kpi k="Max profit" v={s.unbounded_upside ? "Unlimited" : money(s.max_profit, true)} cls={s.unbounded_upside ? "up" : tone(s.max_profit)} s="at expiry" />
        <Kpi k="Max loss" v={s.unbounded_downside ? "Unlimited" : money(s.max_loss, true)} cls={tone(s.max_loss)} s={s.unbounded_downside ? "grows as price rises" : "at expiry"} />
        <Kpi k="Breakevens" v={be.length ? be.join(" / ") : "none"} s={s.breakeven_contract} wide />
        <Kpi k="Δ lots" v={fixed(g.delta_lots, 2, true)} cls={tone(g.delta_lots)} s={`${compact(g.delta, true)} units`} />
        <Kpi k="Γ lots / 1.00" v={fixed(gammaLots, 2, true)} cls={tone(gammaLots)} s="delta change per point" />
        <Kpi k="Vega $ / pt" v={money(g.vega, true)} cls={tone(g.vega)} s="+1 vol point" />
        <Kpi k="Θ $ / day" v={money(g.theta, true)} cls={tone(g.theta)} s="calendar day" />
        <Kpi k="Vanna" v={compact(g.vanna, true)} s="Δ units per vol pt" />
        <Kpi k="Volga" v={compact(g.volga, true)} s="vega $ per vol pt" />
      </div>
      <div className="note" style={{ padding: "8px 10px", borderTop: "1px solid var(--line)" }}>
        {s.notes.map((n) => <div key={n}>· {n}</div>)}
      </div>
    </div>
  );
}

function Kpi({ k, v, s, cls = "", wide }: { k: string; v: string; s?: string; cls?: string; wide?: boolean }) {
  return (
    <div className="kpi" style={wide ? { gridColumn: "1 / -1" } : undefined}>
      <div className="k">{k}</div>
      <div className={`v ${cls}`} title={v}>{v}</div>
      {s && <div className="s">{s}</div>}
    </div>
  );
}

// ------------------------------------------------------------------ charts

function PayoffChart({ a }: { a: Analysis }) {
  const p = a.payoff;
  const c = p.underlying;
  const zeroPts = a.summary.breakevens.filter((b) => b >= p.x[0] && b <= p.x[p.x.length - 1]);
  return (
    <div style={{ flex: 1, minHeight: 0, padding: "6px 4px 0" }}>
      <XYChart
        x={p.x}
        series={[
          { name: "Expiry", y: p.expiry, color: "var(--expiry)", width: 2, shadeZero: true },
          ...(p.mid ? [{ name: `T+${p.mid_days}d`, y: p.mid, color: "var(--series-2)", width: 1.5 }] : []),
          { name: "Today", y: p.today, color: "var(--series-1)", width: 2 },
        ]}
        xFormat={(v) => px(v, c)}
        yFormat={(v) => compact(v, true)}
        tipX={(v, i) => `${c} ${px(v, c)}  (${pct(p.shift[i], 1, true)})`}
        vlines={[
          { x: p.forward, label: `F ${px(p.forward, c)}`, color: "var(--accent)", dash: true },
          ...p.strikes.map((k) => ({ x: k, color: "var(--line-2)" })),
        ]}
        points={zeroPts.map((b) => ({ x: b, y: 0, label: px(b, c), color: "var(--text)" }))}
      />
    </div>
  );
}

function heat(v: number, max: number): string {
  const t = Math.max(-1, Math.min(1, v / (max || 1)));
  const mid = [56, 56, 56], pos = [51, 140, 237], neg = [220, 60, 61];
  const to = t >= 0 ? pos : neg;
  const k = Math.pow(Math.abs(t), 0.75);
  const c = mid.map((m, i) => Math.round(m + (to[i] - m) * k));
  return `rgb(${c.join(",")})`;
}

function Scenarios({ a, days, setDays }: { a: Analysis; days: number; setDays: (d: number) => void }) {
  const s = a.scenarios;
  const max = Math.max(...s.pnl.flat().map(Math.abs));
  const rows = s.vol_shift.map((v, i) => ({ v, r: s.pnl[i] })).reverse();
  const c = a.payoff.underlying;
  return (
    <div style={{ padding: 12, overflow: "auto" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 12 }}>
        <span className="muted" style={{ fontSize: 11 }}>Horizon</span>
        <input type="range" min={0} max={Math.max(s.max_days, 0)} value={Math.min(days, s.max_days)} onChange={(e) => setDays(Number(e.target.value))} style={{ width: 260, accentColor: "var(--accent)" }} />
        <span className="mono">T+{s.days}d</span>
        <div className="seg">
          {[0, 7, 14, 30].filter((d) => d <= s.max_days).map((d) => <button key={d} className={s.days === d ? "on" : ""} onClick={() => setDays(d)}>{d === 0 ? "Now" : `${d}d`}</button>)}
          {s.max_days > 0 && <button className={s.days === s.max_days ? "on" : ""} onClick={() => setDays(s.max_days)}>Expiry</button>}
        </div>
        <span style={{ flex: 1 }} />
        <div className="legend">
          <span><i className="sq" style={{ background: heat(max, max) }} />Profit</span>
          <span><i className="sq" style={{ background: heat(-max, max) }} />Loss</span>
          <span className="dim">P&L USD · spot moves all forwards in parallel · vol in absolute points</span>
        </div>
      </div>
      <table className="mono" style={{ borderCollapse: "separate", borderSpacing: 2, fontSize: 11.5 }}>
        <thead>
          <tr>
            <th className="dim" style={{ fontWeight: 400, textAlign: "left", padding: "2px 8px", fontSize: 10 }}>VOL \ {c}</th>
            {s.spot.map((sp, j) => (
              <th key={j} style={{ fontWeight: 500, padding: "2px 6px", textAlign: "right", color: s.spot_shift[j] === 0 ? "var(--accent)" : "var(--text-2)" }}>
                {px(sp, c)}<div className="dim" style={{ fontWeight: 400, fontSize: 10 }}>{pct(s.spot_shift[j], 0, true)}</div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(({ v, r }) => (
            <tr key={v}>
              <td style={{ padding: "0 8px", color: v === 0 ? "var(--accent)" : "var(--text-2)" }}>{v === 0 ? "flat" : `${v > 0 ? "+" : "−"}${Math.abs(v * 100)}pt`}</td>
              {r.map((x, j) => {
                const strong = Math.abs(x) / (max || 1) > 0.55;
                const center = v === 0 && s.spot_shift[j] === 0;
                return (
                  <td key={j} title={`${money(x, true)} USD`} style={{
                    background: heat(x, max), color: strong ? "#fff" : "var(--text)", textAlign: "right", padding: "6px 8px", minWidth: 74,
                    borderRadius: 2, outline: center ? "1.5px solid var(--accent)" : undefined, outlineOffset: -1,
                  }}>{compact(x, true)}</td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Greeks({ a }: { a: Analysis }) {
  const L = a.ladder, c = a.payoff.underlying;
  const mult = a.legs[0]?.multiplier ?? 1;
  const panels: { k: string; title: string; y: number[]; fmt: (v: number) => string }[] = [
    { k: "delta", title: "Δ lots", y: L.delta_lots, fmt: (v) => fixed(v, 1, true) },
    { k: "gamma", title: "Γ lots per 1.00", y: L.gamma.map((v) => v / mult), fmt: (v) => fixed(v, 2, true) },
    { k: "vega", title: "Vega $ per vol pt", y: L.vega, fmt: (v) => compact(v, true) },
    { k: "theta", title: "Θ $ per day", y: L.theta, fmt: (v) => compact(v, true) },
  ];
  return (
    <div style={{ flex: 1, display: "grid", gridTemplateColumns: "1fr 1fr", gridTemplateRows: "1fr 1fr", gap: 1, background: "var(--line)", minHeight: 0 }}>
      {panels.map((p) => (
        <div key={p.k} style={{ background: "var(--panel)", display: "flex", flexDirection: "column", minHeight: 0 }}>
          <div className="muted" style={{ fontSize: 11, padding: "6px 10px 0" }}>{p.title} <span className="dim">vs {c}, today, sticky strike</span></div>
          <div style={{ flex: 1, minHeight: 0 }}>
            <XYChart x={L.x} series={[{ name: p.title, y: p.y, color: "var(--series-1)" }]} xFormat={(v) => px(v, c)} yFormat={p.fmt}
              vlines={[{ x: a.payoff.forward, color: "var(--accent)", dash: true }]} />
          </div>
        </div>
      ))}
    </div>
  );
}

function Smile({ a }: { a: Analysis }) {
  const [i, setI] = useState(0);
  if (!a.smiles.length) return <div className="empty">Futures only: no smile to show</div>;
  const sm = a.smiles[Math.min(i, a.smiles.length - 1)];
  const m = sm.metrics;
  const volAt = (k: number) => {
    const j = sm.strike.findIndex((s) => s >= k);
    if (j <= 0) return sm.vol[Math.max(j, 0)];
    const t = (k - sm.strike[j - 1]) / (sm.strike[j] - sm.strike[j - 1]);
    return sm.vol[j - 1] + t * (sm.vol[j] - sm.vol[j - 1]);
  };
  return (
    <div style={{ flex: 1, display: "grid", gridTemplateColumns: "minmax(0,1fr) 240px", minHeight: 0 }}>
      <div style={{ display: "flex", flexDirection: "column", minHeight: 0 }}>
        <div style={{ display: "flex", gap: 10, alignItems: "center", padding: "8px 10px 0" }}>
          {a.smiles.length > 1 && <div className="seg">{a.smiles.map((s, j) => <button key={s.contract} className={j === i ? "on" : ""} onClick={() => setI(j)}>{s.contract}</button>)}</div>}
          <span className="muted" style={{ fontSize: 11 }}>{sm.contract} Black vol by strike · {(sm.T * 365).toFixed(0)}d to option expiry</span>
          <span style={{ flex: 1 }} />
          <div className="legend">
            <span><svg width="10" height="10"><path d="M5,1 L9.5,9 L0.5,9 Z" fill="var(--series-1)" /></svg> long leg</span>
            <span><svg width="10" height="10"><path d="M5,9 L9.5,1 L0.5,1 Z" fill="var(--down)" /></svg> short leg</span>
          </div>
        </div>
        <div style={{ flex: 1, minHeight: 0 }}>
          <XYChart x={sm.strike} series={[{ name: "Vol %", y: sm.vol.map((v) => v * 100), color: "var(--series-1)" }]} zero={false}
            xFormat={(v) => px(v, sm.contract)} yFormat={(v) => v.toFixed(1)}
            tipX={(v, j) => `K ${px(v, sm.contract)} · call Δ ${(sm.delta[j] * 100).toFixed(0)}`}
            vlines={[{ x: sm.forward, label: `F ${px(sm.forward, sm.contract)}`, color: "var(--accent)", dash: true }]}
            points={sm.legs.filter((l) => l.strike >= sm.strike[0] && l.strike <= sm.strike[sm.strike.length - 1]).map((l) => ({
              x: l.strike, y: volAt(l.strike) * 100, shape: l.quantity > 0 ? "tri-up" : "tri-down", color: l.quantity > 0 ? "var(--series-1)" : "var(--down)",
              label: `${l.quantity > 0 ? "+" : ""}${l.quantity}${l.kind[0].toUpperCase()}`,
            }))} />
        </div>
      </div>
      <div style={{ borderLeft: "1px solid var(--line)", overflow: "auto" }}>
        <table className="grid">
          <thead><tr><th>Metric</th><th className="num">Vol pts</th></tr></thead>
          <tbody>
            <tr><td>ATM</td><td className="num">{volPct(m.atm)}</td></tr>
            <tr><td title="25Δ call vol − 25Δ put vol">25Δ risk reversal</td><td className={`num ${tone(m.rr25)}`}>{fixed((m.rr25 ?? 0) * 100, 2, true)}</td></tr>
            <tr><td title="Average 25Δ wing − ATM">25Δ butterfly</td><td className="num">{fixed((m.bf25 ?? 0) * 100, 2, true)}</td></tr>
            <tr><td>10Δ risk reversal</td><td className={`num ${tone(m.rr10)}`}>{fixed((m.rr10 ?? 0) * 100, 2, true)}</td></tr>
            <tr><td>10Δ butterfly</td><td className="num">{fixed((m.bf10 ?? 0) * 100, 2, true)}</td></tr>
            <tr><td title="d vol / d ln(K/F)">ATM slope</td><td className="num">{fixed(m.skew_slope, 3, true)}</td></tr>
          </tbody>
        </table>
        <div className="note" style={{ padding: 10 }}>
          Proxy surface: ATM from blended realized vol × IV/RV ratio, with a default parametric skew per product. Not exchange implied vols. Override any leg's vol in the ticket.
        </div>
      </div>
    </div>
  );
}
