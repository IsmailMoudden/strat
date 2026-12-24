// Typed client for the energylab API.

export type Kind = "call" | "put" | "future";

export interface LegIn {
  kind: Kind;
  contract: string;
  quantity: number;
  strike?: number | null;
  vol?: number | null;
  entry_price?: number | null;
}

export interface ContractRow {
  contract: string;
  forward: number;
  atm_vol: number | null;
  future_expiry: string;
  option_expiry: string;
  T: number;
}

export interface Product {
  symbol: string;
  name: string;
  exchange: string;
  unit: string;
  multiplier: number;
  currency: string;
  contracts: ContractRow[];
  front: { last: number; change: number; change_pct: number | null; date: string; spark: [string, number][] } | null;
}

export interface Market {
  asof: string;
  rate: number;
  source: string;
  notes: string[];
  products: Product[];
  cached_at: string;
}

export interface LegOut {
  leg: string;
  contract: string;
  kind: Kind;
  quantity: number;
  forward: number;
  strike: number | null;
  T: number;
  vol: number | null;
  price: number;
  value: number;
  delta_lots: number;
  delta: number;
  gamma: number;
  vega: number;
  theta: number;
  vanna: number | null;
  volga: number | null;
  charm: number | null;
  expiry: string;
  multiplier: number;
}

export interface Analysis {
  asof: string;
  summary: {
    net_premium: number;
    net_premium_entry: number | null;
    pnl_basis: "entry" | "mark";
    max_profit: number;
    max_loss: number;
    unbounded_upside: boolean;
    unbounded_downside: boolean;
    breakevens: number[];
    breakeven_contract: string;
    greeks: Record<string, number | null>;
    probability_of_profit: number | null;
    probability_vol: number | null;
    notes: string[];
    description: string;
  };
  legs: LegOut[];
  total: Record<string, number | null>;
  payoff: {
    underlying: string;
    forward: number;
    x: number[];
    shift: number[];
    expiry: number[];
    today: number[];
    mid: number[] | null;
    mid_days: number;
    basis: string;
    strikes: number[];
  };
  ladder: { x: number[] } & Record<string, number[]>;
  scenarios: { spot_shift: number[]; spot: number[]; vol_shift: number[]; days: number; max_days: number; pnl: number[][] };
  smiles: {
    contract: string;
    forward: number;
    T: number;
    strike: number[];
    vol: number[];
    delta: number[];
    metrics: Record<string, number | null>;
    legs: { strike: number; kind: Kind; quantity: number }[];
  }[];
}

export interface Backtest {
  template: string;
  equity: [string, number][];
  drawdown: [string, number][];
  underlying: [string, number][];
  stats: Record<string, any>;
  trades: Record<string, any>[];
  assumptions: string[];
  params: Record<string, any>;
}

export interface SpreadRow {
  name: string;
  label: string;
  unit: string;
  description: string;
  last: number;
  date: string;
  chg_1d: number | null;
  chg_5d: number | null;
  z_1y: number | null;
  z_seasonal: number | null;
  pct_1y: number | null;
  half_life: number | null;
  rv_20: number | null;
  spark: [string, number][];
}

export interface Flag { name: string; severity: "alert" | "warn" | "info"; metric: string; value: number | null; message: string; date: string }

export interface MonitorDetail {
  name: string;
  label: string;
  unit: string;
  description: string;
  series: [string, number][];
  mean: [string, number][];
  upper: [string, number][];
  lower: [string, number][];
  z: [string, number][];
  z_seasonal: [string, number][];
  adf: Record<string, number | null>;
  half_life: number | null;
}

export interface MlOut {
  name: string;
  series: [string, number][];
  regime: [string, number | null][];
  anomaly: [string, number][];
  har: { summary: Record<string, any>; forecast: Record<string, [string, number][]> } | null;
}

export interface NewsItem { published: string | null; source: string; title: string; url: string; summary?: string }

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch { /* keep status text */ }
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

const post = <T,>(path: string, body: unknown) => req<T>(path, { method: "POST", body: JSON.stringify(body) });

export const api = {
  market: () => req<Market>("/api/market"),
  refresh: () => post<{ ok: boolean }>("/api/market/refresh", {}),
  history: (symbol: string, years = 3) => req<{ symbol: string; bars: { t: string; open: number; high: number; low: number; close: number }[] }>(`/api/history/${symbol}?years=${years}`),
  analyze: (legs: LegIn[], days: number) => post<Analysis>("/api/trade/analyze", { legs, days }),
  backtest: (legs: LegIn[], p: { years: number; hold_days: number; iv_rv_ratio: number; cost_per_lot: number; entry_every: "M" | "W" }) =>
    post<Backtest>("/api/trade/backtest", { legs, ...p }),
  monitor: () => req<{ spreads: SpreadRow[]; flags: Flag[] }>("/api/monitor"),
  monitorDetail: (name: string, years = 5) => req<MonitorDetail>(`/api/monitor/${name}?years=${years}`),
  monitorMl: (name: string, years = 5) => req<MlOut>(`/api/monitor/${name}/ml?years=${years}`),
  news: (q: string, days = 7) => req<{ items: NewsItem[] }>(`/api/news?q=${encodeURIComponent(q)}&days=${days}`),
  aiStatus: () => req<{ available: boolean; model: string }>("/api/ai/status"),
  aiParse: (text: string) => post<{ trade: { legs: LegIn[] }; assumptions: string[]; clarifications: string[] }>("/api/ai/parse", { text }),
};

export async function streamAnalysis(
  body: { legs: LegIn[]; question?: string; thesis?: string; language: string },
  on: (event: string, data: any) => void,
  signal?: AbortSignal,
): Promise<void> {
  const r = await fetch("/api/ai/analyze", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
  if (!r.ok || !r.body) {
    let msg = `${r.status}`;
    try { msg = (await r.json()).detail ?? msg; } catch { /* noop */ }
    throw new Error(msg);
  }
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      const ev = /event: (.*)/.exec(chunk)?.[1] ?? "message";
      const data = /data: (.*)/s.exec(chunk)?.[1];
      if (data) on(ev, JSON.parse(data));
    }
  }
}
