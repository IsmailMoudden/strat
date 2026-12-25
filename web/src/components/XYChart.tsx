// SVG line chart on a numeric x axis with a crosshair tooltip. Used for payoff, greeks and smiles.
import { scaleLinear } from "d3-scale";
import { area, line } from "d3-shape";
import { useMemo, useState } from "react";
import { useSize } from "./hooks";

export interface XYSeries {
  name: string;
  y: (number | null)[];
  color: string;
  width?: number;
  dash?: string;
  /** Shade the area between this series and zero: profit/loss tint. */
  shadeZero?: boolean;
  /** Leave out of the hover tooltip and crosshair dots (e.g. sample paths). */
  noTip?: boolean;
  opacity?: number;
}

/** Filled band between two curves (e.g. simulation percentiles). */
export interface Band { lo: (number | null)[]; hi: (number | null)[]; color: string; opacity?: number }

export interface VLine { x: number; label?: string; color?: string; dash?: boolean }
export interface Point { x: number; y: number; label?: string; color?: string; shape?: "dot" | "tri-up" | "tri-down" }

interface Props {
  x: number[];
  series: XYSeries[];
  xFormat?: (v: number) => string;
  yFormat?: (v: number) => string;
  tipX?: (v: number, i: number) => string;
  zero?: boolean;
  vlines?: VLine[];
  points?: Point[];
  yDomain?: [number, number];
  pad?: number;
  bands?: Band[];
}

const M = { t: 10, r: 14, b: 22, l: 64 };

export function XYChart({ x, series, xFormat = (v) => v.toFixed(2), yFormat = (v) => v.toFixed(0), tipX, zero = true, vlines = [], points = [], yDomain, pad = 0.06, bands = [] }: Props) {
  const [ref, { w, h }] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);

  const geo = useMemo(() => {
    if (!w || !h || !x.length) return null;
    const xs = scaleLinear().domain([x[0], x[x.length - 1]]).range([M.l, w - M.r]);
    let lo = Infinity, hi = -Infinity;
    for (const s of series) for (const v of s.y) if (v != null && Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    for (const p of points) { lo = Math.min(lo, p.y); hi = Math.max(hi, p.y); }
    for (const b of bands) for (const v of [...b.lo, ...b.hi]) if (v != null && Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    if (zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    if (!Number.isFinite(lo)) { lo = -1; hi = 1; }
    if (hi - lo < 1e-9) { hi += 1; lo -= 1; }
    const span = hi - lo;
    const ys = scaleLinear().domain(yDomain ?? [lo - span * pad, hi + span * pad]).range([h - M.b, M.t]).nice(6);
    return { xs, ys };
  }, [w, h, x, series, points, zero, yDomain, pad, bands]);

  const onMove = (e: React.MouseEvent<SVGRectElement>) => {
    if (!geo) return;
    const r = (e.currentTarget as SVGRectElement).getBoundingClientRect();
    const xv = geo.xs.invert(e.clientX - r.left + M.l);
    let lo = 0, hi = x.length - 1;
    while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (x[mid] < xv) lo = mid; else hi = mid; }
    setHover(Math.abs(x[lo] - xv) < Math.abs(x[hi] - xv) ? lo : hi);
  };

  return (
    <div ref={ref} className="chart">
      {geo && (
        <svg width={w} height={h}>
          <defs>
            <clipPath id="clip-pos"><rect x={0} y={0} width={w} height={geo.ys(0)} /></clipPath>
            <clipPath id="clip-neg"><rect x={0} y={geo.ys(0)} width={w} height={Math.max(h - geo.ys(0), 0)} /></clipPath>
          </defs>
          {/* grid + y axis */}
          <g className="axis">
            {geo.ys.ticks(6).map((t) => (
              <g key={t}>
                <line className="gridline" x1={M.l} x2={w - M.r} y1={geo.ys(t)} y2={geo.ys(t)} />
                <text x={M.l - 8} y={geo.ys(t) + 3} textAnchor="end">{yFormat(t)}</text>
              </g>
            ))}
            {geo.xs.ticks(Math.max(2, Math.floor(w / 90))).map((t) => (
              <text key={t} x={geo.xs(t)} y={h - 6} textAnchor="middle">{xFormat(t)}</text>
            ))}
            <line x1={M.l} x2={w - M.r} y1={h - M.b} y2={h - M.b} />
          </g>
          {zero && <line x1={M.l} x2={w - M.r} y1={geo.ys(0)} y2={geo.ys(0)} stroke="var(--text-3)" strokeWidth={1} />}
          {vlines.map((v, i) => (
            <g key={i}>
              <line x1={geo.xs(v.x)} x2={geo.xs(v.x)} y1={M.t} y2={h - M.b} stroke={v.color ?? "var(--line-2)"} strokeWidth={1} strokeDasharray={v.dash ? "3 3" : undefined} />
              {v.label && <text x={geo.xs(v.x) + 4} y={M.t + 9} fill={v.color ?? "var(--text-3)"} fontSize={10} fontFamily="var(--mono)">{v.label}</text>}
            </g>
          ))}
          {bands.map((b, bi) => {
            const pts = x.map((xv, i) => [xv, b.lo[i], b.hi[i]] as [number, number | null, number | null]);
            const ar = area<[number, number | null, number | null]>().defined((d) => d[1] != null && d[2] != null).x((d) => geo.xs(d[0])).y0((d) => geo.ys(d[1] as number)).y1((d) => geo.ys(d[2] as number));
            return <path key={`b${bi}`} d={ar(pts) ?? ""} fill={b.color} opacity={b.opacity ?? 0.15} />;
          })}
          {series.map((s) => {
            const pts = x.map((xv, i) => [xv, s.y[i]] as [number, number | null]);
            const ln = line<[number, number | null]>().defined((d) => d[1] != null && Number.isFinite(d[1])).x((d) => geo.xs(d[0])).y((d) => geo.ys(d[1] as number));
            const ar = area<[number, number | null]>().defined((d) => d[1] != null).x((d) => geo.xs(d[0])).y0(geo.ys(0)).y1((d) => geo.ys(d[1] as number));
            return (
              <g key={s.name}>
                {s.shadeZero && (
                  <>
                    <path d={ar(pts) ?? ""} fill="var(--up)" opacity={0.08} clipPath="url(#clip-pos)" />
                    <path d={ar(pts) ?? ""} fill="var(--down)" opacity={0.08} clipPath="url(#clip-neg)" />
                  </>
                )}
                <path d={ln(pts) ?? ""} fill="none" stroke={s.color} strokeWidth={s.width ?? 2} strokeDasharray={s.dash} strokeLinejoin="round" opacity={s.opacity} />
              </g>
            );
          })}
          {points.map((p, i) => (
            <g key={i} transform={`translate(${geo.xs(p.x)},${geo.ys(p.y)})`}>
              {p.shape === "tri-up" ? <path d="M0,-5 L4.5,3 L-4.5,3 Z" fill={p.color ?? "var(--text)"} stroke="var(--panel)" strokeWidth={1.5} />
                : p.shape === "tri-down" ? <path d="M0,5 L4.5,-3 L-4.5,-3 Z" fill={p.color ?? "var(--text)"} stroke="var(--panel)" strokeWidth={1.5} />
                : <circle r={4} fill={p.color ?? "var(--text)"} stroke="var(--panel)" strokeWidth={2} />}
              {p.label && <text y={-9} textAnchor="middle" fill="var(--text-2)" fontSize={10} fontFamily="var(--mono)">{p.label}</text>}
            </g>
          ))}
          {hover != null && (
            <g pointerEvents="none">
              <line x1={geo.xs(x[hover])} x2={geo.xs(x[hover])} y1={M.t} y2={h - M.b} stroke="var(--text-3)" strokeWidth={1} />
              {series.filter((s) => !s.noTip).map((s) => s.y[hover] != null && (
                <circle key={s.name} cx={geo.xs(x[hover])} cy={geo.ys(s.y[hover] as number)} r={4} fill={s.color} stroke="var(--panel)" strokeWidth={2} />
              ))}
            </g>
          )}
          <rect x={M.l} y={M.t} width={Math.max(w - M.l - M.r, 0)} height={Math.max(h - M.t - M.b, 0)} fill="transparent" onMouseMove={onMove} onMouseLeave={() => setHover(null)} />
        </svg>
      )}
      {geo && hover != null && (
        <div className="tip" style={{ left: Math.min(geo.xs(x[hover]) + 12, w - 200), top: M.t + 4 }}>
          <div className="dim" style={{ marginBottom: 3 }}>{tipX ? tipX(x[hover], hover) : xFormat(x[hover])}</div>
          {series.filter((s) => !s.noTip).map((s) => (
            <div className="row" key={s.name}>
              <span><i style={{ display: "inline-block", width: 8, height: 2, background: s.color, marginRight: 6, verticalAlign: 3 }} />{s.name}</span>
              <span>{s.y[hover] == null ? "—" : yFormat(s.y[hover] as number)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function Spark({ data, w = 80, h = 22, color }: { data: [string, number][]; w?: number; h?: number; color?: string }) {
  if (data.length < 2) return <svg width={w} height={h} />;
  const ys = data.map((d) => d[1]);
  const lo = Math.min(...ys), hi = Math.max(...ys);
  const sx = scaleLinear().domain([0, ys.length - 1]).range([1, w - 1]);
  const sy = scaleLinear().domain([lo, hi === lo ? lo + 1 : hi]).range([h - 2, 2]);
  const d = ys.map((v, i) => `${i ? "L" : "M"}${sx(i).toFixed(1)},${sy(v).toFixed(1)}`).join("");
  const c = color ?? (ys[ys.length - 1] >= ys[0] ? "var(--up)" : "var(--down)");
  return (
    <svg width={w} height={h} style={{ display: "block" }}>
      <path d={d} fill="none" stroke={c} strokeWidth={1.25} />
    </svg>
  );
}
