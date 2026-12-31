import { useEffect, useMemo, useState } from "react";
import { api, type LegIn, type Market } from "./lib/api";
import { fixed, pct, px, tone } from "./lib/format";
import { isTyping, useKey } from "./components/hooks";
import { Spark } from "./components/XYChart";
import { Structure } from "./views/Structure";
import { Curves } from "./views/Curves";
import { Monitor } from "./views/Monitor";
import { Models } from "./views/Models";
import { Edge } from "./views/Edge";
import { News } from "./views/News";
import { Notes } from "./views/Notes";
import { Desk } from "./views/Desk";
import { Chat } from "./views/Chat";

export type View = "structure" | "curves" | "monitor" | "models" | "edge" | "news" | "desk" | "chat" | "notes";
export interface Leg extends LegIn { id: number }

const VIEWS: { id: View; label: string; icon: React.ReactNode }[] = [
  { id: "structure", label: "Struct", icon: <path d="M3 17 L8 11 L12 14 L17 6 M3 3 v14 h14" /> },
  { id: "curves", label: "Curves", icon: <path d="M3 14 C7 6, 11 6, 17 9 M3 17 h14" /> },
  { id: "monitor", label: "Monitor", icon: <path d="M3 10 h3 l2 -5 l4 10 l2 -5 h3" /> },
  { id: "models", label: "Models", icon: <path d="M3 15 C6 15, 7 5, 10 5 S14 15, 17 15 M3 17 h14" /> },
  { id: "edge", label: "Edge", icon: <path d="M3 16 L7 11 L10 13 L16 5 M12 5 h4 v4" /> },
  { id: "news", label: "News", icon: <path d="M4 4 h12 v12 h-12 z M7 8 h6 M7 11 h6 M7 14 h4" /> },
  { id: "desk", label: "Desk", icon: <path d="M10 3 l2 4 l4 .5 l-3 3 l.8 4.5 l-3.8 -2 l-3.8 2 l.8 -4.5 l-3 -3 l4 -.5 z" /> },
  { id: "chat", label: "Chat", icon: <path d="M3 4 h14 v9 h-8 l-4 3 v-3 h-2 z" /> },
  { id: "notes", label: "Data", icon: <path d="M10 3 a7 7 0 1 0 0.01 0 M10 9 v5 M10 6.5 v0.5" /> },
];

let nextId = 1;
export const withId = (l: LegIn): Leg => ({ ...l, id: nextId++ });

function loadLegs(): Leg[] {
  try {
    const raw = JSON.parse(localStorage.getItem("el.legs") ?? "[]") as LegIn[];
    return raw.map(withId);
  } catch { return []; }
}

export function App() {
  const [market, setMarket] = useState<Market | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [view, setView] = useState<View>(() => (localStorage.getItem("el.view") as View) || "structure");
  const [product, setProduct] = useState(() => localStorage.getItem("el.product") || "CL");
  const [contract, setContract] = useState(() => localStorage.getItem("el.contract") || "");
  const [legs, setLegs] = useState<Leg[]>(loadLegs);
  const [ai, setAi] = useState<{ available: boolean; model: string } | null>(null);

  const load = async (refresh = false) => {
    setLoading(true);
    try {
      if (refresh) await api.refresh();
      const m = await api.market();
      setMarket(m);
      setErr(null);
    } catch (e) { setErr((e as Error).message); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); api.aiStatus().then(setAi).catch(() => setAi(null)); }, []);
  useEffect(() => { localStorage.setItem("el.view", view); }, [view]);
  useEffect(() => { localStorage.setItem("el.product", product); localStorage.setItem("el.contract", contract); }, [product, contract]);
  useEffect(() => { localStorage.setItem("el.legs", JSON.stringify(legs.map(({ id: _id, ...l }) => l))); }, [legs]);

  // keep the active contract valid for the active product
  const prod = market?.products.find((p) => p.symbol === product);
  useEffect(() => {
    if (!prod || !prod.contracts.length) return;
    if (!prod.contracts.some((c) => c.contract === contract)) {
      // default to the first contract with at least ~3 weeks to option expiry
      const pick = prod.contracts.find((c) => c.T > 20 / 365) ?? prod.contracts[0];
      setContract(pick.contract);
    }
  }, [prod, contract]);

  useKey((e) => {
    if (isTyping(e) || e.metaKey || e.ctrlKey) return;
    if (e.altKey) {
      const i = Number(e.code.replace("Digit", "")) - 1;
      if (VIEWS[i]) { setView(VIEWS[i].id); e.preventDefault(); }
    }
  });

  const forwards = useMemo(() => {
    const m = new Map<string, number>();
    market?.products.forEach((p) => p.contracts.forEach((c) => m.set(c.contract, c.forward)));
    return m;
  }, [market]);

  const ctx = { market, product, setProduct, contract, setContract, legs, setLegs, forwards, ai, setView };

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand"><span className="brand-mark">EL</span></div>
        <div className="tickers">
          {market?.products.map((p) => (
            <div key={p.symbol} className={`tick ${p.symbol === product ? "active" : ""}`} onClick={() => setProduct(p.symbol)} title={`${p.name} · ${p.exchange} · ${p.unit}`}>
              <span className="tick-sym">{p.symbol}</span>
              <span className="tick-px">{px(p.front?.last, p.symbol)}</span>
              <span className="tick-name">{p.name.length > 18 ? p.name.slice(0, 17) + "…" : p.name}</span>
              <span className={`tick-chg ${tone(p.front?.change)}`}>{fixed(p.front?.change, p.symbol === "HO" || p.symbol === "RB" ? 4 : p.symbol === "NG" ? 3 : 2, true)} {pct(p.front?.change_pct, 2, true)}</span>
              {p.front && <span style={{ gridRow: "1 / 3", gridColumn: 3, marginLeft: 4 }}><Spark data={p.front.spark} w={54} h={24} /></span>}
            </div>
          ))}
          {!market && !err && <div className="tick muted">Loading market…</div>}
        </div>
        <div className="status">
          {market && <span title={market.source}><span className="dot" style={{ background: "var(--warn)" }} />Delayed · as of {market.asof}</span>}
          <span title={ai?.available ? `Claude ${ai.model}` : "No Anthropic credentials found"}>
            <span className="dot" style={{ background: ai?.available ? "var(--up)" : "var(--text-3)" }} />AI
          </span>
          <button className="btn ghost" onClick={() => load(true)} disabled={loading} title="Refresh market data">
            {loading ? <span className="spin" /> : "⟳"} Refresh
          </button>
        </div>
      </header>

      <nav className="rail">
        {VIEWS.map((v, i) => (
          <button key={v.id} className={view === v.id ? "active" : ""} onClick={() => setView(v.id)} title={`${v.label} (Alt+${i + 1})`}>
            <svg viewBox="0 0 20 20">{v.icon}</svg>
            {v.label}
          </button>
        ))}
      </nav>

      <main className="main">
        {loading && <div className="loading-bar" />}
        {err && !market && <div className="err">Market data unavailable: {err}{"\n"}Is the API running? energylab ui</div>}
        {market && view === "structure" && <Structure {...ctx} market={market} />}
        {market && view === "curves" && <Curves {...ctx} market={market} />}
        {market && view === "monitor" && <Monitor />}
        {market && view === "models" && <Models product={product} setProduct={setProduct} />}
        {market && view === "edge" && <Edge />}
        {market && view === "news" && <News />}
        {market && view === "desk" && <Desk ai={ai} />}
        {market && view === "chat" && <Chat ai={ai} />}
        {market && view === "notes" && <Notes market={market} ai={ai} />}
      </main>

      <footer className="footer">
        <span><kbd>/</kbd> ticket</span>
        <span><kbd>p</kbd> presets</span>
        <span><kbd>1</kbd>–<kbd>6</kbd> analysis tabs</span>
        <span><kbd>Alt</kbd>+<kbd>1</kbd>–<kbd>7</kbd> screens</span>
        <span><kbd>?</kbd> syntax</span>
        <span style={{ flex: 1 }} />
        <span>Research tool · Yahoo prices are delayed · vols are realized-vol proxies with a parametric skew, not market implied</span>
      </footer>
    </div>
  );
}

export type Ctx = {
  market: Market;
  product: string;
  setProduct: (s: string) => void;
  contract: string;
  setContract: (s: string) => void;
  legs: Leg[];
  setLegs: React.Dispatch<React.SetStateAction<Leg[]>>;
  forwards: Map<string, number>;
  ai: { available: boolean; model: string } | null;
  setView: (v: View) => void;
};
