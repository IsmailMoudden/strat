// Number formatting for a trading screen: fixed decimals per product, signed P&L, compact money.

const DECIMALS: Record<string, number> = { CL: 2, BZ: 2, HO: 4, RB: 4, NG: 3, TTF: 2 };

export const symbolOf = (contract: string) => contract.replace(/[FGHJKMNQUVXZ]\d{2}$/, "");
export const pxDigits = (contractOrSymbol: string) => DECIMALS[symbolOf(contractOrSymbol)] ?? 2;

export function px(v: number | null | undefined, contract = "CL"): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return v.toFixed(pxDigits(contract));
}

export function fixed(v: number | null | undefined, d = 2, signed = false): string {
  if (v == null || !Number.isFinite(v)) return "—";
  const s = Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  if (v < 0 && Number(s.replace(/,/g, "")) !== 0) return "−" + s;
  return (signed && v > 0 ? "+" : "") + s;
}

export function money(v: number | null | undefined, signed = false): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return fixed(v, 0, signed);
}

export function compact(v: number | null | undefined, signed = false): string {
  if (v == null || !Number.isFinite(v)) return "—";
  const a = Math.abs(v);
  const sign = v < 0 ? "−" : signed && v > 0 ? "+" : "";
  if (a >= 1e6) return `${sign}${(a / 1e6).toFixed(2)}M`;
  if (a >= 1e4) return `${sign}${(a / 1e3).toFixed(1)}k`;
  return `${sign}${a.toFixed(0)}`;
}

export const pct = (v: number | null | undefined, d = 1, signed = false) =>
  v == null || !Number.isFinite(v) ? "—" : fixed(v * 100, d, signed) + "%";

export const volPct = (v: number | null | undefined) => (v == null || !Number.isFinite(v) ? "—" : (v * 100).toFixed(1));

export const tone = (v: number | null | undefined, eps = 1e-9) =>
  v == null || !Number.isFinite(v) || Math.abs(v) < eps ? "" : v > 0 ? "up" : "down";

export function dte(iso: string, asof: string): number {
  return Math.round((Date.parse(iso) - Date.parse(asof)) / 86400000);
}

const MONTHS = "FGHJKMNQUVXZ";
const MON_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export function contractLabel(c: string): string {
  const m = /([FGHJKMNQUVXZ])(\d{2})$/.exec(c);
  if (!m) return c;
  return `${MON_NAMES[MONTHS.indexOf(m[1])]}${m[2]}`;
}

/** A sensible strike tick for a forward level. */
export function strikeStep(F: number): number {
  if (F >= 50) return 1;
  if (F >= 10) return 0.5;
  if (F >= 2) return 0.05;
  return 0.01;
}
export const roundTo = (v: number, step: number) => Math.round(v / step) * step;
