// Preset structures for the ticket. A preset is a shape, not a trade: strikes are written
// relative to the active contract (ATM, multiples of a wing width in % of the forward, or a
// delta), tenors relative to the active contract (t = 1 is the next listed month) and other
// products are matched by delivery month. resolve() turns a preset into ticket legs.

import type { Kind, LegIn, Market, Product } from "./api";
import { roundTo, strikeStep } from "./format";

export type StrikeSpec =
  | { atm: true }
  | { w: number } // forward × (1 + w × width)
  | { d: number } // |delta| (forward delta, ATM vol, no skew)
  | { m: number }; // strike / forward (saved presets)

export interface PLeg {
  k: "c" | "p" | "f";
  r: number; // signed ratio, multiplied by the lot size
  s?: StrikeSpec;
  t?: number; // tenor offset in listed contracts
  p?: string; // other product, matched by delivery month
  own?: boolean; // strike from this leg's own forward (default: the active contract's)
}

export type View = "bullish" | "bearish" | "long vol" | "short vol" | "hedge" | "term" | "spread" | "custom";

export interface Preset {
  id: string;
  name: string;
  group: string;
  view: View;
  desc: string;
  legs: PLeg[];
  custom?: boolean;
}

const C = (r: number, s: StrikeSpec, x: Partial<PLeg> = {}): PLeg => ({ k: "c", r, s, ...x });
const P = (r: number, s: StrikeSpec, x: Partial<PLeg> = {}): PLeg => ({ k: "p", r, s, ...x });
const F = (r: number, x: Partial<PLeg> = {}): PLeg => ({ k: "f", r, ...x });
const ATM = { atm: true } as const;
const w = (n: number): StrikeSpec => ({ w: n });
const d = (n: number): StrikeSpec => ({ d: n });

export const GROUPS = ["Directional", "Volatility", "Hedging", "Term structure", "Inter-product", "My presets"] as const;

export const PRESETS: Preset[] = [
  // ---------------------------------------------------------------- directional
  { id: "long_call", name: "Long call", group: "Directional", view: "bullish", legs: [C(1, ATM)],
    desc: "ATM call. Upside with the loss capped at the premium." },
  { id: "long_put", name: "Long put", group: "Directional", view: "bearish", legs: [P(1, ATM)],
    desc: "ATM put. Downside with the loss capped at the premium." },
  { id: "cs", name: "Call spread", group: "Directional", view: "bullish", legs: [C(1, ATM), C(-1, w(1))],
    desc: "Buy ATM call, sell the call one width up. Cheaper upside, capped at the short strike." },
  { id: "ps", name: "Put spread", group: "Directional", view: "bearish", legs: [P(1, ATM), P(-1, w(-1))],
    desc: "Buy ATM put, sell the put one width down. Cheaper downside, capped at the short strike." },
  { id: "rr25", name: "Risk reversal 25Δ", group: "Directional", view: "bullish", legs: [P(-1, d(0.25)), C(1, d(0.25))],
    desc: "Sell the 25Δ put, buy the 25Δ call. Trades skew as well as direction: in crude the put wing is usually richer." },
  { id: "rr25_bear", name: "Risk reversal 25Δ (bear)", group: "Directional", view: "bearish", legs: [P(1, d(0.25)), C(-1, d(0.25))],
    desc: "Buy the 25Δ put, sell the 25Δ call. Downside paid for by selling the upside." },
  { id: "call_ratio", name: "Call ratio 1×2", group: "Directional", view: "bullish", legs: [C(1, ATM), C(-2, w(1))],
    desc: "Buy one ATM call, sell two one width up. Near zero cost, best at the short strike, short a rally beyond it." },
  { id: "put_ratio", name: "Put ratio 1×2", group: "Directional", view: "bearish", legs: [P(1, ATM), P(-2, w(-1))],
    desc: "Buy one ATM put, sell two one width down. Pays on a moderate fall, short a crash." },
  { id: "seagull", name: "Seagull (bull)", group: "Directional", view: "bullish", legs: [P(-1, w(-1)), C(1, ATM), C(-1, w(1))],
    desc: "Call spread financed by a put sale. The classic consumer three-way read as a view." },
  { id: "long_fut", name: "Long future", group: "Directional", view: "bullish", legs: [F(1)],
    desc: "Outright long, delta one." },
  { id: "short_fut", name: "Short future", group: "Directional", view: "bearish", legs: [F(-1)],
    desc: "Outright short, delta one." },

  // ---------------------------------------------------------------- volatility
  { id: "straddle", name: "Straddle", group: "Volatility", view: "long vol", legs: [C(1, ATM), P(1, ATM)],
    desc: "ATM call + ATM put. Pure long gamma and vega; pays if realized beats implied. Sell it to collect theta." },
  { id: "strangle25", name: "Strangle 25Δ", group: "Volatility", view: "long vol", legs: [P(1, d(0.25)), C(1, d(0.25))],
    desc: "25Δ put + 25Δ call. Cheaper than the straddle, needs a bigger move; the standard way to quote the wings." },
  { id: "strangle10", name: "Strangle 10Δ", group: "Volatility", view: "long vol", legs: [P(1, d(0.10)), C(1, d(0.10))],
    desc: "10Δ wings. Tail protection (or tail selling) on both sides." },
  { id: "strangle_w", name: "Strangle (width)", group: "Volatility", view: "long vol", legs: [P(1, w(-1)), C(1, w(1))],
    desc: "Put and call one width either side of the forward." },
  { id: "fly", name: "Butterfly", group: "Volatility", view: "short vol", legs: [C(1, w(-1)), C(-2, ATM), C(1, w(1))],
    desc: "Long the wings, short two ATM. Pin trade: best if the market settles at the body. Cheap, defined risk." },
  { id: "bwfly", name: "Broken-wing fly", group: "Volatility", view: "short vol", legs: [C(1, w(-1)), C(-2, ATM), C(1, w(2))],
    desc: "Fly with the upper wing pushed out: often a credit, risk only on a rally past the body." },
  { id: "iron_fly", name: "Iron fly", group: "Volatility", view: "short vol", legs: [P(1, w(-1)), P(-1, ATM), C(-1, ATM), C(1, w(1))],
    desc: "Short ATM straddle with bought wings. Collects theta with the tails covered." },
  { id: "condor", name: "Iron condor", group: "Volatility", view: "short vol", legs: [P(1, w(-2)), P(-1, w(-1)), C(-1, w(1)), C(1, w(2))],
    desc: "Short strangle with bought wings. Earns if the market stays in the range." },
  { id: "call_back", name: "Call backspread 1×2", group: "Volatility", view: "long vol", legs: [C(-1, ATM), C(2, w(1))],
    desc: "Sell one ATM call, buy two higher. Long upside convexity, typical before supply shocks." },
  { id: "put_back", name: "Put backspread 1×2", group: "Volatility", view: "long vol", legs: [P(-1, ATM), P(2, w(-1))],
    desc: "Sell one ATM put, buy two lower. Crash protection for little or no premium." },

  // ---------------------------------------------------------------- hedging
  { id: "prod_floor", name: "Producer floor", group: "Hedging", view: "hedge", legs: [P(1, w(-1))],
    desc: "Bought put under the market, against physical length (a producer's or storage owner's barrels)." },
  { id: "prod_collar", name: "Producer collar", group: "Hedging", view: "hedge", legs: [P(1, w(-1)), C(-1, w(1))],
    desc: "Floor paid for by selling the upside. The most common E&P hedge, near zero cost." },
  { id: "prod_3way", name: "Producer three-way", group: "Hedging", view: "hedge", legs: [P(-1, w(-2)), P(1, w(-1)), C(-1, w(1))],
    desc: "Collar plus a sold put further down: cheaper or a better ceiling, but the floor stops working in a crash." },
  { id: "cons_cap", name: "Consumer cap", group: "Hedging", view: "hedge", legs: [C(1, w(1))],
    desc: "Bought call over the market, against physical shortness (an airline's jet, a utility's gas)." },
  { id: "cons_collar", name: "Consumer collar", group: "Hedging", view: "hedge", legs: [C(1, w(1)), P(-1, w(-1))],
    desc: "Cap paid for by giving up the downside." },
  { id: "cons_3way", name: "Consumer three-way", group: "Hedging", view: "hedge", legs: [P(-1, w(-1)), C(1, w(1)), C(-1, w(2))],
    desc: "Call spread cap financed by a put sale; protection stops above the upper call." },
  { id: "collar", name: "Collar on future", group: "Hedging", view: "hedge", legs: [F(1), P(1, w(-1)), C(-1, w(1))],
    desc: "Long future with a bought put and a sold call: a bounded long." },
  { id: "covered_call", name: "Covered call", group: "Hedging", view: "hedge", legs: [F(1), C(-1, w(1))],
    desc: "Long future, sell the upside for income." },
  { id: "protective_put", name: "Protective put", group: "Hedging", view: "hedge", legs: [F(1), P(1, w(-1))],
    desc: "Long future insured below one width." },

  // ---------------------------------------------------------------- term structure
  { id: "cal12", name: "Calendar M/M+1", group: "Term structure", view: "term", legs: [F(1), F(-1, { t: 1 })],
    desc: "Long this month, short the next. Long backwardation: gains if the prompt tightens." },
  { id: "cal13", name: "Calendar M/M+2", group: "Term structure", view: "term", legs: [F(1), F(-1, { t: 2 })],
    desc: "Wider calendar: more carry, more exposure to inventory news." },
  { id: "fut_fly", name: "Futures butterfly", group: "Term structure", view: "term", legs: [F(1), F(-2, { t: 1 }), F(1, { t: 2 })],
    desc: "M − 2·M+1 + M+2. Trades the curvature of the curve, nearly flat price and slope." },
  { id: "opt_cal", name: "Call calendar", group: "Term structure", view: "long vol", legs: [C(-1, ATM), C(1, ATM, { t: 1 })],
    desc: "Sell the front ATM call, buy the same strike next month. Long term vol, short front gamma." },
  { id: "strad_cal", name: "Straddle calendar", group: "Term structure", view: "long vol",
    legs: [C(-1, ATM, { own: true }), P(-1, ATM, { own: true }), C(1, ATM, { t: 1, own: true }), P(1, ATM, { t: 1, own: true })],
    desc: "Short front straddle, long next-month straddle, each ATM. Trades the vol term structure." },
  { id: "diagonal", name: "Call diagonal", group: "Term structure", view: "bullish", legs: [C(-1, w(1)), C(1, ATM, { t: 1 })],
    desc: "Buy next-month ATM call, sell this month's call one width up. A slow bullish view." },

  // ---------------------------------------------------------------- inter-product (futures, matched by delivery month)
  { id: "crack321", name: "3-2-1 crack", group: "Inter-product", view: "spread", legs: [F(-3, { p: "CL" }), F(2, { p: "RB" }), F(1, { p: "HO" })],
    desc: "Short 3 WTI, long 2 RBOB and 1 ULSD (all 1,000 bbl contracts): long the refinery margin." },
  { id: "crack_ho", name: "Heating-oil crack", group: "Inter-product", view: "spread", legs: [F(-1, { p: "CL" }), F(1, { p: "HO" })],
    desc: "Long ULSD, short WTI: the distillate margin." },
  { id: "crack_rb", name: "Gasoline crack", group: "Inter-product", view: "spread", legs: [F(-1, { p: "CL" }), F(1, { p: "RB" })],
    desc: "Long RBOB, short WTI: the gasoline margin, seasonal into the driving season." },
  { id: "brent_wti", name: "Brent–WTI", group: "Inter-product", view: "spread", legs: [F(1, { p: "BZ" }), F(-1, { p: "CL" })],
    desc: "Long Brent, short WTI. Driven by US export capacity and Cushing stocks. Brent's month code is matched, not its expiry." },
  { id: "ho_rb", name: "Diesel vs gasoline", group: "Inter-product", view: "spread", legs: [F(1, { p: "HO" }), F(-1, { p: "RB" })],
    desc: "Long ULSD, short RBOB: the HO–RB spread, winter against summer demand." },
];

export const DEFAULT_FAVORITES = ["straddle", "strangle25", "cs", "ps", "rr25", "fly", "prod_collar", "cal12"];
export const WIDTHS = [0.025, 0.05, 0.075, 0.1, 0.15];

// ------------------------------------------------------------------ resolution

export interface ResolveCtx {
  market: Market;
  product: string;
  contract: string;
  lots: number;
  dir: 1 | -1;
  width: number;
}

const KIND: Record<PLeg["k"], Kind> = { c: "call", p: "put", f: "future" };

// Acklam's rational approximation of the inverse normal CDF (|error| < 1.2e-9).
export function normInv(p: number): number {
  const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
  const b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
  const c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
  const dd = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
  const lo = 0.02425;
  if (p < lo) {
    const q = Math.sqrt(-2 * Math.log(p));
    return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((dd[0] * q + dd[1]) * q + dd[2]) * q + dd[3]) * q + 1);
  }
  if (p > 1 - lo) return -normInv(1 - p);
  const q = p - 0.5, r = q * q;
  return ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q) / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}

/** Strike with the given |forward delta| under Black-76 at vol sigma. */
export function deltaStrike(F: number, sigma: number, T: number, delta: number, kind: "call" | "put"): number {
  const sT = sigma * Math.sqrt(Math.max(T, 1 / 365));
  const d1 = kind === "call" ? normInv(delta) : normInv(1 - delta);
  return F * Math.exp(-d1 * sT + 0.5 * sT * sT);
}

const time = (iso: string) => new Date(iso).getTime();

/** Index of the contract in `prod` that lines up with the active contract: the same month
 *  code if listed, else the nearest future expiry. */
function anchorOf(prod: Product, base: Product, bi: number, code: string): number {
  if (prod === base) return bi;
  const same = prod.contracts.findIndex((c) => c.contract === prod.symbol + code);
  if (same >= 0) return same;
  const t0 = time(base.contracts[bi].future_expiry);
  let best = 0;
  prod.contracts.forEach((c, i) => {
    if (Math.abs(time(c.future_expiry) - t0) < Math.abs(time(prod.contracts[best].future_expiry) - t0)) best = i;
  });
  return best;
}

export type Resolved = { legs: LegIn[]; label: string } | { error: string };

export function resolve(preset: Preset, x: ResolveCtx): Resolved {
  const base = x.market.products.find((p) => p.symbol === x.product);
  const bi = base?.contracts.findIndex((c) => c.contract === x.contract) ?? -1;
  if (!base || bi < 0) return { error: "no active contract" };
  const brow = base.contracts[bi];
  const out: LegIn[] = [];
  for (const leg of preset.legs) {
    const prod = leg.p ? x.market.products.find((p) => p.symbol === leg.p) : base;
    if (!prod || !prod.contracts.length) return { error: `${leg.p} is not loaded` };
    const anchor = anchorOf(prod, base, bi, x.contract.slice(x.product.length));
    const row = prod.contracts[anchor + (leg.t ?? 0)];
    if (!row) return { error: `needs ${anchor + (leg.t ?? 0) + 1} listed ${prod.symbol} contracts` };
    const kind = KIND[leg.k];
    let strike: number | null = null;
    if (kind !== "future") {
      const ref = leg.own || prod !== base ? row : brow;
      const Fr = ref.forward;
      const step = strikeStep(Fr);
      const K0 = roundTo(Fr, step);
      const s = leg.s ?? ATM;
      if ("atm" in s) strike = K0;
      else if ("m" in s) strike = roundTo(Fr * s.m, step);
      else if ("w" in s) {
        const raw = roundTo(Fr * (1 + s.w * x.width), step);
        const min = Math.abs(s.w) * step; // keep distinct strikes when the width is small
        strike = Math.abs(raw - K0) < min ? K0 + Math.sign(s.w) * min : raw;
      } else {
        const sig = ref.atm_vol ?? 0.35;
        const raw = roundTo(deltaStrike(Fr, sig, ref.T, s.d, kind), step);
        const sgn = kind === "call" ? 1 : -1;
        strike = (raw - K0) * sgn < step ? K0 + sgn * step : raw;
      }
      strike = Number(strike.toFixed(6));
    }
    out.push({ kind, contract: row.contract, quantity: leg.r * x.lots * x.dir, strike });
  }
  return { legs: out, label: `${x.dir < 0 ? "sell " : ""}${preset.name} ×${x.lots}` };
}

// ------------------------------------------------------------------ saved presets

/** Turn the current ticket into a reusable shape: strikes as % of each leg's forward,
 *  tenors relative to the active contract, sizes as ratios of the smallest leg. */
export function fromTicket(name: string, legs: LegIn[], x: Omit<ResolveCtx, "lots" | "dir" | "width">): Preset | { error: string } {
  const base = x.market.products.find((p) => p.symbol === x.product);
  const bi = base?.contracts.findIndex((c) => c.contract === x.contract) ?? -1;
  if (!base || bi < 0) return { error: "no active contract" };
  if (!legs.length) return { error: "the ticket is empty" };
  const unit = Math.min(...legs.map((l) => Math.abs(l.quantity)).filter((q) => q > 0));
  if (!(unit > 0)) return { error: "every leg has zero size" };
  const code = x.contract.slice(x.product.length);
  const out: PLeg[] = [];
  for (const l of legs) {
    const prod: Product | undefined = x.market.products.find((p: Product) => l.contract.startsWith(p.symbol) && p.contracts.some((c) => c.contract === l.contract));
    if (!prod) return { error: `${l.contract} is not on the curve` };
    const idx = prod.contracts.findIndex((c) => c.contract === l.contract);
    const anchor = anchorOf(prod, base, bi, code);
    const k = l.kind === "call" ? "c" : l.kind === "put" ? "p" : "f";
    const row = prod.contracts[idx];
    const leg: PLeg = { k, r: Number((l.quantity / unit).toFixed(4)), t: idx - anchor, own: true };
    if (prod !== base) leg.p = prod.symbol;
    if (k !== "f" && l.strike) leg.s = { m: l.strike / row.forward };
    out.push(leg);
  }
  return { id: "my_" + Date.now().toString(36), name: name.trim() || "My preset", group: "My presets", view: "custom", desc: "Saved from the ticket. Strikes are kept as a % of each leg's forward.", legs: out, custom: true };
}

// ------------------------------------------------------------------ expiry shape for the glyph

/** Expiry payoff of a resolved preset on a grid around the forward, or null when the legs
 *  sit on more than one contract (calendars, cracks: no single-axis expiry payoff). */
export function shape(legs: LegIn[], F: number, width: number, n = 41): number[] | null {
  if (!legs.length || legs.some((l) => l.contract !== legs[0].contract)) return null;
  const ks = legs.map((l) => l.strike).filter((k): k is number => k != null);
  const span = Math.max(3 * width, ...ks.map((k) => Math.abs(k / F - 1) * 1.6), 0.05);
  return Array.from({ length: n }, (_, i) => {
    const S = F * (1 - span + (2 * span * i) / (n - 1));
    return legs.reduce((t, l) => {
      const v = l.kind === "future" ? S - F : l.kind === "call" ? Math.max(S - (l.strike ?? 0), 0) : Math.max((l.strike ?? 0) - S, 0);
      return t + Math.sign(l.quantity) * Math.abs(l.quantity) * v;
    }, 0);
  });
}
