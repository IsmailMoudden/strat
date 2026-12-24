// Ticket grammar for the command line. Examples:
//   b 10 CLH27 85c            buy 10 calls          s 5 h27 70p @1.20   sell 5 puts of the active product
//   +3 NGH27 f                long 3 futures        b 10 CLH27 atm c v45  ATM call, user vol 45%
//   straddle CLH27 85 x10     cs CLH27 80 90 x10    ps / rr / strangle / fly / collar / cal CLH27 CLM27 x5
// A leading "s" or "sell" before a structure name flips every leg.

import type { LegIn } from "./api";
import { roundTo, strikeStep } from "./format";

export interface ParseCtx {
  product: string; // active product, e.g. "CL"
  contract: string; // active contract, e.g. "CLH27"
  forward: (contract: string) => number | undefined;
  contracts: Set<string>;
}

export type ParseResult = { legs: LegIn[]; label: string } | { error: string };

const STRUCTS = ["straddle", "strangle", "cs", "ps", "rr", "fly", "collar", "cal"] as const;
const MONTH_RE = /^[fghjkmnquvxz]\d{2}$/i;

function contractOf(tok: string | undefined, ctx: ParseCtx): string | null {
  if (!tok) return null;
  const t = tok.toUpperCase();
  if (ctx.contracts.has(t)) return t;
  if (MONTH_RE.test(t) && ctx.contracts.has(ctx.product + t)) return ctx.product + t;
  return null;
}

function strikeOf(tok: string, contract: string, ctx: ParseCtx): number | null {
  if (tok === "atm") {
    const F = ctx.forward(contract);
    return F ? roundTo(F, strikeStep(F)) : null;
  }
  const v = Number(tok);
  return Number.isFinite(v) && v > 0 ? v : null;
}

export function parseCommand(input: string, ctx: ParseCtx): ParseResult {
  let toks = input.trim().toLowerCase().replace(/,/g, " ").split(/\s+/).filter(Boolean);
  if (!toks.length) return { error: "empty" };

  // ---- structures
  let flip = 1;
  if ((toks[0] === "s" || toks[0] === "sell") && STRUCTS.includes(toks[1] as any)) { flip = -1; toks = toks.slice(1); }
  if ((toks[0] === "b" || toks[0] === "buy") && STRUCTS.includes(toks[1] as any)) toks = toks.slice(1);
  if (STRUCTS.includes(toks[0] as any)) {
    const kind = toks[0] as (typeof STRUCTS)[number];
    let rest = toks.slice(1);
    let qty = 1;
    const xi = rest.findIndex((t) => /^x\d+(\.\d+)?$/.test(t) || t === "x");
    if (xi >= 0) {
      const q = rest[xi] === "x" ? rest[xi + 1] : rest[xi].slice(1);
      qty = Number(q);
      rest = rest.filter((_, i) => i !== xi && !(rest[xi] === "x" && i === xi + 1));
    }
    if (!(qty > 0)) return { error: "bad quantity" };
    if (kind === "cal") {
      const c1 = contractOf(rest[0], ctx), c2 = contractOf(rest[1], ctx);
      if (!c1 || !c2) return { error: "cal needs two contracts: cal CLH27 CLM27 x5" };
      return { label: `${flip > 0 ? "long" : "short"} calendar ${c1}/${c2}`, legs: [
        { kind: "future", contract: c1, quantity: flip * qty }, { kind: "future", contract: c2, quantity: -flip * qty }] };
    }
    let c = contractOf(rest[0], ctx);
    if (c) rest = rest.slice(1); else c = ctx.contract;
    const K = rest.map((t) => strikeOf(t, c!, ctx));
    if (K.some((k) => k == null)) return { error: `bad strike in "${rest.join(" ")}"` };
    const k = (K as number[]).slice().sort((a, b) => a - b);
    const need = { straddle: 1, strangle: 2, cs: 2, ps: 2, rr: 2, fly: 3, collar: 2 }[kind];
    if (k.length !== need) return { error: `${kind} needs ${need} strike${need > 1 ? "s" : ""}` };
    const L = (kind: LegIn["kind"], q: number, strike?: number): LegIn =>
      ({ kind, contract: c!, quantity: flip * q * qty, strike: strike ?? null });
    const legs: LegIn[] = {
      straddle: () => [L("call", 1, k[0]), L("put", 1, k[0])],
      strangle: () => [L("put", 1, k[0]), L("call", 1, k[1])],
      cs: () => [L("call", 1, k[0]), L("call", -1, k[1])],
      ps: () => [L("put", 1, k[1]), L("put", -1, k[0])],
      rr: () => [L("put", -1, k[0]), L("call", 1, k[1])],
      fly: () => [L("call", 1, k[0]), L("call", -2, k[1]), L("call", 1, k[2])],
      collar: () => [L("future", 1), L("put", 1, k[0]), L("call", -1, k[1])],
    }[kind]();
    return { legs, label: `${flip > 0 ? "" : "short "}${kind} ${c} ${k.join("/")} x${qty}` };
  }

  // ---- single leg
  let side = 0;
  let qty: number | null = null;
  const t0 = toks[0];
  if (t0 === "b" || t0 === "buy") side = 1;
  else if (t0 === "s" || t0 === "sell") side = -1;
  else if (/^[+-]\d+(\.\d+)?$/.test(t0)) { side = Math.sign(Number(t0)); qty = Math.abs(Number(t0)); }
  if (!side) return { error: 'start with b / s / +N / -N or a structure (straddle, cs, ps, rr, strangle, fly, collar, cal)' };
  let rest = toks.slice(1);
  if (qty == null && rest[0] && /^\d+(\.\d+)?$/.test(rest[0]) && contractOf(rest[1], ctx)) { qty = Number(rest[0]); rest = rest.slice(1); }
  qty ??= 1;
  let c = contractOf(rest[0], ctx);
  if (c) rest = rest.slice(1); else c = ctx.contract;

  let entry: number | null = null, vol: number | null = null;
  rest = rest.filter((t) => {
    if (t.startsWith("@")) { entry = Number(t.slice(1)); return false; }
    if (/^v\d+(\.\d+)?$/.test(t)) { vol = Number(t.slice(1)) / 100; return false; }
    return true;
  });
  const joined = rest.join("");
  if (joined === "f" || joined === "fut" || joined === "") {
    return { legs: [{ kind: "future", contract: c, quantity: side * qty, entry_price: entry }], label: `${side > 0 ? "buy" : "sell"} ${qty} ${c} fut` };
  }
  const m = /^(atm|\d+(?:\.\d+)?)(c|p|call|put)$/.exec(joined);
  if (!m) return { error: `can't read "${rest.join(" ")}": use e.g. 85c, 70 p, atm c or f` };
  const strike = strikeOf(m[1], c, ctx);
  if (strike == null) return { error: "bad strike" };
  const kind = m[2].startsWith("c") ? "call" : "put";
  return {
    legs: [{ kind, contract: c, quantity: side * qty, strike, entry_price: entry, vol }],
    label: `${side > 0 ? "buy" : "sell"} ${qty} ${c} ${strike}${kind[0].toUpperCase()}`,
  };
}
