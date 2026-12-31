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

export interface CalLeg { contract: string; coef: number }

export interface SpreadRow {
  name: string;
  label: string;
  unit: string;
  description: string;
  group: string;
  legs?: CalLeg[] | null;
  start: string;
  z_window: number;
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
  model: SpreadModel | null;
  last_continuous?: number;
  level_note?: string | null;
  comparable_share?: number;
  roll_today?: boolean;
}

export interface SpreadModel {
  z_1y: number | null; z_window: number; z_seasonal: number | null; pct_1y: number | null;
  low_1y: number | null; high_1y: number | null; mean_1y: number | null;
  half_life: number | null; rv_20: number | null; rv_pct: number | null;
  state: { level: "extreme" | "stretched" | "elevated" | "normal"; side: "rich" | "cheap"; priority: number };
}

export interface VolRow {
  symbol: string; name: string; last: number; rv_20: number | null; rv_60: number | null; rv_pct: number | null; rv_med_3y: number | null;
  har_5d: number | null; har_skill: Record<string, { qlike: number; vol_mae_pp: number }> | null; spark: [string, number][];
  ovx: OvxForecast | null;
}
export interface OvxForecast {
  ovx: number | null; forecast_21d: number | null; har_21d: number | null; date: string;
  summary: { horizon: number; n_scored: number; oos_r2_vs_har: number | null; rmse_log: number | null; rmse_log_har: number | null; premium_today: number | null; asof: string };
}
export interface CurveLeg { label: string; value: number; pct: number }
export interface CurveRow { symbol: string; name: string; front: number; contracts: string[]; curve: number[]; m1m2: CurveLeg | null; m1m6: CurveLeg | null; m1m12: CurveLeg | null; shape: string }
export interface Seasonal { year: number | null; years: number[]; doy: number[]; current: (number | null)[]; last_year: (number | null)[]; min: (number | null)[]; max: (number | null)[]; mean: (number | null)[] }

export interface Flag { name: string; severity: "alert" | "warn" | "info"; metric: string; value: number | null; message: string; date: string }

export interface MonitorDetail {
  name: string;
  label: string;
  unit: string;
  description: string;
  group: string;
  legs?: CalLeg[] | null;
  z_window: number;
  series: [string, number][];
  series_continuous?: [string, number][];
  level_note?: string | null;
  comparable_share?: number;
  roll_days?: string[];
  mean: [string, number][];
  upper: [string, number][];
  lower: [string, number][];
  z: [string, number][];
  z_seasonal: [string, number][];
  adf: Record<string, number | null>;
  half_life: number | null;
  seasonal: Seasonal;
  kalman: { beta: [string, number][]; z: [string, number][]; beta_last: number | null; beta_1y: number | null; static: number } | null;
  model: SpreadModel | null;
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


// ---------------------------------------------------------------- stochastic models

export type Series = [string, number][];
export interface Ranked { model: string; key: string; loglik: number; aic: number; bic: number; k: number; d_aic: number }
export interface GarchFit {
  omega: number; alpha: number; beta: number; persistence: number; half_life: number | null;
  long_run_vol: number; current_vol: number; term: { days: number[]; inst: number[]; avg: number[] };
  cond_vol: Series; aic: number;
}
export interface CurveFit {
  spot: number; kappa: number; half_life_years: number; long_run: number | null; seasonal_amp_pct: number | null;
  rmse_pct: number; T: number[]; market: number[]; fit: number[]; grid: number[]; grid_fit: number[]; contracts: string[];
}
export interface HorseRow { model: string; qlike: number; mz_r2: number; mean_vol: number; vs_ewma: number | null }
export interface ModelsOut {
  symbol: string; name: string; unit: string; last: number; date: string; n: number; start: string;
  ranking: Ranked[];
  gbm: { mu: number; sigma: number };
  t: { nu: number; sigma: number; kurtosis: number; skew: number };
  merton: { mu: number; sigma: number; lambda: number; jump_mean: number; jump_std: number; jump_share: number; total_vol: number };
  garch: GarchFit; curve: CurveFit | null; rv20: Series;
  horse: { rows: HorseRow[]; test_start: string; n: number; series: Record<string, Series>; realised: Series };
}
export interface SimOut {
  model: string; s0: number; horizon: number; n_paths: number; days: number[];
  bands: Record<"p5" | "p25" | "p50" | "p75" | "p95", number[]>;
  sample: number[][]; hist: { edges: number[]; counts: number[] };
  terminal: { mean: number; std: number; p5: number; p95: number; var95: number; es95: number; vol_realised: number; skew: number; kurt: number };
  levels: { level: number; p_end_beyond: number; p_touch: number; side: "above" | "below" }[];
}

// ---------------------------------------------------------------- sources of return

export interface EdgeRow {
  instrument: string; name: string; kind: string; source: string; label: string; ref: string;
  signal: number | null; signal_text: string; side: "long" | "short" | null; strength: number | null;
  sharpe: number | null; sharpe_3y: number | null; hit: number | null; years: number; se: number | null; t_stat: number | null;
  sharpe_gross: number | null; cost_drag: number | null; sharpe_h1: number | null; sharpe_h2: number | null; turnover: number | null;
  p_value: number | null; p_adj: number | null; significant: boolean;
  score: number; equity: number[];
  months?: Record<string, { mean: number; hit: number; t: number | null; n: number }>;
}

export const api = {
  market: () => req<Market>("/api/market"),
  refresh: () => post<{ ok: boolean }>("/api/market/refresh", {}),
  history: (symbol: string, years = 3) => req<{ symbol: string; bars: { t: string; open: number; high: number; low: number; close: number }[] }>(`/api/history/${symbol}?years=${years}`),
  analyze: (legs: LegIn[], days: number) => post<Analysis>("/api/trade/analyze", { legs, days }),
  backtest: (legs: LegIn[], p: { years: number; hold_days: number; iv_rv_ratio: number; vol_source: "realized" | "ovx"; ovx_adjust: number; cost_per_lot: number; entry_every: "M" | "W" }) =>
    post<Backtest>("/api/trade/backtest", { legs, ...p }),
  monitor: () => req<{ spreads: SpreadRow[]; flags: Flag[] }>("/api/monitor"),
  monitorVol: () => req<{ products: VolRow[] }>("/api/monitor/vol"),
  monitorCurve: () => req<{ asof: string; products: CurveRow[] }>("/api/monitor/curve"),
  monitorDetail: (name: string, years = 5) => req<MonitorDetail>(`/api/monitor/${name}?years=${years}`),
  models: (symbol: string) => req<ModelsOut>(`/api/models/${symbol}`),
  simulate: (symbol: string, p: { model: string; horizon: number; levels: number[]; drift: boolean; paths?: number }) =>
    req<SimOut>(`/api/models/${symbol}/simulate?model=${p.model}&horizon=${p.horizon}&levels=${p.levels.join(",")}&drift=${p.drift}&paths=${p.paths ?? 4000}`),
  edge: () => req<{ rows: EdgeRow[]; target_vol: number; costs: Record<string, number> }>("/api/edge"),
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

// ---------------------------------------------------------------- desk agents & chat

export interface Block { id: string; kind: "payoff" | "equity" | "table" | "timeseries"; title: string; data: any }
export interface DeskSignal { market: string; direction: string; horizon: string; conviction: number; why: string; evidence: string[]; invalidation: string }
export interface DeskStrategy { name: string; kind: "option_structure" | "systematic_rule" | "discretionary"; rationale: string; structure_json: string | null; signal_spec_json: string | null; test_result: string; chart_ids: string[] }
export interface DeskBrief {
  agent: string; title: string; headline: string; stance: string; signals: DeskSignal[]; strategies: DeskStrategy[];
  debrief: string; sources: string[]; blocks: Block[]; usage?: { input_tokens: number; output_tokens: number }; finished?: string;
}
export interface DeskSummary { headline: string; takeaways: string[]; disagreements: string[]; top_ideas: string[]; risks_today: string[] }
export interface DeskRun {
  run_id: string; mode: "flash" | "full"; status: "running" | "done" | "failed"; started: string; finished: string | null;
  agents: string[]; language: string; provider: string; model: string;
  progress: { t: string; agent: string; text: string }[]; briefs: DeskBrief[]; summary: DeskSummary | null;
  errors: { agent: string; message: string }[];
}
export interface DeskRunRow { run_id: string; mode: string; status: string; started: string; finished: string | null; agents: string[]; headline: string | null }
export interface ChatPart { type: "text"; text: string }
export interface ChatToolPart { type: "tool"; name: string; label: string }
export interface ChatBlockPart { type: "block"; block: Block }
export type AssistantPart = ChatPart | ChatToolPart | ChatBlockPart;
export type ChatDisplay =
  | { role: "user"; text: string; t?: string }
  | { role: "assistant"; parts: AssistantPart[]; stop_reason?: string | null; model?: string; usage?: { input_tokens: number; output_tokens: number }; t?: string };
export interface ChatConv { id: string; title: string; display: ChatDisplay[] }

export const agents = {
  status: () => req<{ available: boolean; model: string; provider: string; hosting: string; web: boolean }>("/api/ai/status"),
  runs: () => req<{ runs: DeskRunRow[]; analysts: { key: string; title: string; focus: string }[] }>("/api/desk/runs"),
  run: (id: string) => req<DeskRun>(`/api/desk/runs/${id}`),
  start: (mode: "flash" | "full", language: string, agentKeys?: string[]) =>
    req<{ run_id: string }>("/api/desk/run", { method: "POST", body: JSON.stringify({ mode, language, agents: agentKeys }) }),
  chats: () => req<{ conversations: { id: string; title: string; updated: string | null }[] }>("/api/chat"),
  newChat: () => req<ChatConv>("/api/chat", { method: "POST" }),
  chat: (id: string) => req<ChatConv>(`/api/chat/${id}`),
  deleteChat: (id: string) => req<{ ok: boolean }>(`/api/chat/${id}`, { method: "DELETE" }),
};

/** POST and read a server-sent event stream, calling `on(event, data)` for each event. */
export async function streamPost(path: string, body: unknown, on: (event: string, data: any) => void, signal?: AbortSignal): Promise<void> {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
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
