import { useEffect, useMemo, useState } from "react";
import { api, type CurveRow, type Flag, type MlOut, type MonitorDetail, type SpreadRow, type VolRow } from "../lib/api";
import { fixed, tone, volPct } from "../lib/format";
import { useAsync } from "../components/hooks";
import { Spark, XYChart } from "../components/XYChart";
import { TimeChart, type TPane } from "../components/TimeChart";
import { FAMILIES, MODELS, type Status } from "./modelLibrary";

const REGIME = ["#338ced", "#e76624", "#00a888"];
const REGIME_NAME = ["calm", "normal", "stressed"];
const LEVEL_COLOR: Record<string, string> = { extreme: "var(--alert)", stretched: "var(--warn)", elevated: "var(--info)", normal: "var(--text-3)" };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const doyLabel = (d: number) => { const dt = new Date(Date.UTC(2025, 0, d)); return `${dt.getUTCDate()} ${MONTHS[dt.getUTCMonth()]}`; };
const hl = (v: number | null | undefined) => (v == null || !Number.isFinite(v) || v > 500 ? "—" : `${v.toFixed(0)}d`);
const num = (v: number | null | undefined): v is number => v != null && Number.isFinite(v);
const zLabel = (w: number | undefined) => (w && w <= 100 ? "3m" : "1y");
const GROUPS = ["Cracks", "Products", "Regional", "Inter-commodity", "Calendar"];

// ---------------------------------------------------------------- small visual atoms

/** z-score gauge from -4 to +4 with the ±2 band marked: z 1y (filled), seasonal z (hollow), OU s-score (tick). */
function Gauge({ z, zs, s }: { z: number | null; zs: number | null; s: number | null }) {
  const X = (v: number) => 4 + ((Math.max(-4, Math.min(4, v)) + 4) / 8) * 232;
  return (
    <svg viewBox="0 0 240 34" width="100%" height={34} style={{ display: "block" }}>
      <rect x={4} y={12} width={232} height={6} rx={1} fill="var(--panel-3)" />
      <rect x={X(-2)} y={12} width={X(2) - X(-2)} height={6} fill="#1f262e" />
      {[-4, -2, 0, 2, 4].map((t) => (
        <g key={t}>
          <line x1={X(t)} x2={X(t)} y1={t === 0 ? 8 : 10} y2={t === 0 ? 22 : 20} stroke={t === 0 ? "var(--text-3)" : "var(--line-2)"} />
          <text x={X(t)} y={32} textAnchor="middle" fontSize={8.5} fill="var(--text-3)" fontFamily="var(--mono)">{t > 0 ? `+${t}` : t}</text>
        </g>
      ))}
      {num(s) && <line x1={X(s)} x2={X(s)} y1={9} y2={21} stroke="var(--text-2)" strokeWidth={1.5} strokeDasharray="2 1.5" />}
      {num(zs) && <circle cx={X(zs)} cy={15} r={4.5} fill="var(--panel)" stroke="var(--series-2)" strokeWidth={2} />}
      {num(z) && <path d={`M${X(z)},20 L${X(z) - 5},7 L${X(z) + 5},7 Z`} fill="var(--series-1)" stroke="var(--panel)" strokeWidth={1.5} />}
    </svg>
  );
}

/** Position of the last value in its 1y low-high range, with the 1y mean. */
function RangeBar({ lo, hi, mean, last, pct }: { lo: number | null; hi: number | null; mean: number | null; last: number; pct: number | null }) {
  if (!num(lo) || !num(hi) || hi <= lo) return null;
  const P = (v: number) => `${((Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo)) * 100}%`;
  return (
    <div>
      <div style={{ position: "relative", height: 8, background: "var(--panel-3)", borderRadius: 1 }}>
        {num(mean) && <i style={{ position: "absolute", left: P(mean), top: -2, bottom: -2, width: 1, background: "var(--text-3)" }} />}
        <i style={{ position: "absolute", left: `calc(${P(last)} - 3px)`, top: -1, width: 6, height: 10, background: "var(--text)", borderRadius: 1 }} />
      </div>
      <div className="mono dim" style={{ display: "flex", justifyContent: "space-between", fontSize: 10, marginTop: 3 }}>
        <span>{fixed(lo, 2)}</span><span>1y range · pctl {num(pct) ? pct.toFixed(0) : "—"}</span><span>{fixed(hi, 2)}</span>
      </div>
    </div>
  );
}

function Metric({ k, v, hint, warn }: { k: string; v: string; hint?: string; warn?: boolean }) {
  return (
    <div title={hint} style={{ minWidth: 0 }}>
      <div style={{ fontSize: 9.5, color: "var(--text-3)", textTransform: "uppercase", letterSpacing: "0.05em", whiteSpace: "nowrap" }}>{k}</div>
      <div className="mono" style={{ fontSize: 12, marginTop: 1, color: warn ? "var(--warn)" : undefined, whiteSpace: "nowrap" }}>{v}</div>
    </div>
  );
}

function SectionTitle({ title, sub, right }: { title: string; sub?: string; right?: React.ReactNode }) {
  return (
    <div className="sec-h">
      <h2>{title}</h2>
      {sub && <span className="dim">{sub}</span>}
      <span style={{ flex: 1 }} />
      {right}
    </div>
  );
}

// ---------------------------------------------------------------- watch card

function headline(r: SpreadRow): string {
  const m = r.model;
  if (!m) return "";
  const parts: string[] = [];
  if (num(m.z_1y)) parts.push(`${fixed(m.z_1y, 1, true)}σ vs ${zLabel(m.z_window)}`);
  if (num(m.z_seasonal)) parts.push(`${fixed(m.z_seasonal, 1, true)}σ vs season`);
  if (m.state.behaviour === "mean-reverting" && num(m.ou.expected_change)) parts.push(`OU drift ${fixed(m.ou.expected_change, 2, true)} in ${m.ou.horizon}d`);
  else parts.push("no reliable mean reversion over 1y");
  return parts.join(" · ");
}

function WatchCard({ r, flags, sel, onSel }: { r: SpreadRow; flags: Flag[]; sel: boolean; onSel: () => void }) {
  const m = r.model;
  const st = m?.state;
  const anomaly = m?.anomaly.length ? Math.max(...m.anomaly) : null;
  const worst = flags[0]?.severity;
  return (
    <div className={`wcard ${sel ? "sel" : ""}`} onClick={onSel} style={{ borderTopColor: st ? LEVEL_COLOR[st.level] : "var(--line)" }}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 8 }}>
        <span style={{ fontWeight: 600, fontSize: 13, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={`${r.label}\n${r.description}`}>{r.label.split(" · ")[0]}</span>
        <span className="dim" style={{ fontSize: 10.5, whiteSpace: "nowrap" }}>{r.unit}</span>
        <span style={{ flex: 1 }} />
        {worst && <span className={`sev ${worst}`} title={flags.map((f) => f.message).join("\n")}>{flags.length} flag{flags.length > 1 ? "s" : ""}</span>}
      </div>
      {st && (
        <div style={{ display: "flex", gap: 6, marginTop: 6, flexWrap: "wrap" }}>
          <span className="state" style={{ color: LEVEL_COLOR[st.level], borderColor: LEVEL_COLOR[st.level] }}>{st.level}{st.level !== "normal" ? ` · ${st.side}` : ""}</span>
          <span className="state">{st.behaviour}</span>
          {num(m?.regime.state) && <span className="state"><i style={{ background: REGIME[m!.regime.state!] }} />{REGIME_NAME[m!.regime.state!]} vol</span>}
          {r.roll_today && <span className="state" title="A leg's front contract rolled today: the day's change is a switch of contract and is left out of every change-based statistic">roll day</span>}
          {r.level_note && <span className="state" style={{ color: "var(--accent)", borderColor: "var(--accent)" }} title={r.level_note}>same-offset level</span>}
        </div>
      )}
      <div style={{ display: "flex", alignItems: "flex-end", gap: 12, marginTop: 10 }}>
        <span className="mono" style={{ fontSize: 24, fontWeight: 500, letterSpacing: "-0.02em" }} title={r.level_note ? `${r.level_note}\nContinuous front series: ${fixed(r.last_continuous, 2)}` : undefined}>{fixed(r.last, 2)}</span>
        <span className={`mono ${tone(r.chg_1d)}`} style={{ fontSize: 12, paddingBottom: 4 }}>{fixed(r.chg_1d, 2, true)}</span>
        <span className={`mono ${tone(r.chg_5d)}`} style={{ fontSize: 11, paddingBottom: 4, opacity: 0.8 }}>5d {fixed(r.chg_5d, 2, true)}</span>
        <span style={{ flex: 1 }} />
        <Spark data={r.spark} w={92} h={26} color="var(--series-1)" />
      </div>
      <div className="dim" style={{ fontSize: 11, marginTop: 4, minHeight: 15 }}>{headline(r)}</div>
      {m && <>
        <div style={{ marginTop: 6 }}><Gauge z={m.z_1y} zs={m.z_seasonal} s={m.ou.s_score} /></div>
        <div style={{ marginTop: 6 }}><RangeBar lo={m.low_1y} hi={m.high_1y} mean={m.mean_1y} last={r.last} pct={m.pct_1y} /></div>
        <div className="mgrid">
          <Metric k="Half-life" v={hl(m.half_life)} hint="AR(1)/OU half-life over the last year, roll days and non-comparable dates left out" />
          <Metric k="ADF p" v={fixed(m.adf_p, 3)} warn={num(m.adf_p) && m.adf_p > 0.1} hint="Augmented Dickey-Fuller p-value over 1y on market moves only (roll-day changes removed): below 0.10 suggests stationarity" />
          <Metric k="VR(10)" v={num(m.vr) ? `${m.vr.toFixed(2)}${num(m.vr_p) && m.vr_p < 0.1 ? "*" : ""}` : "—"} hint="Lo-MacKinlay variance ratio over 2y: <1 reverting, >1 trending; * = significant at 10%" />
          <Metric k="Hurst" v={fixed(m.hurst, 2)} hint="~0.5 random walk, <0.5 mean-reverting, >0.5 trending (2y)" />
          <Metric k="Vol pctl" v={num(m.rv_pct) ? m.rv_pct.toFixed(0) : "—"} warn={num(m.rv_pct) && m.rv_pct > 90} hint="20d realized vol of daily changes, percentile over 1y" />
          <Metric k="Anomaly" v={fixed(anomaly, 2)} warn={num(anomaly) && anomaly > 0} hint="Isolation Forest, max over the last 5 days; above 0 = unusual vs the last 3y" />
        </div>
      </>}
      <div className="dim" style={{ fontSize: 10, marginTop: 6, display: "flex", gap: 8 }}>
        <span className="grp">{r.group}</span>
        {r.legs && <span className="mono" title={r.legs.map((l) => `${l.coef > 0 ? "+" : "−"}${Math.abs(l.coef) === 1 ? "" : Math.abs(l.coef).toFixed(2) + "·"}${l.contract}`).join(" ")}>
          {r.legs.length > 2 ? r.label.split(" · ")[1] : r.legs.map((l) => `${l.coef > 0 ? "+" : "−"}${l.contract}`).join(" ")}</span>}
        <span style={{ flex: 1 }} />
        <span>as of {r.date}</span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- page

export function Monitor() {
  const mon = useAsync(api.monitor);
  const vol = useAsync(api.monitorVol);
  const curve = useAsync(api.monitorCurve);
  const det = useAsync(api.monitorDetail);
  const ml = useAsync(api.monitorMl);
  const [sel, setSel] = useState<string | null>(null);
  const [years, setYears] = useState(5);
  const [fam, setFam] = useState<string | null>(null);
  const [grp, setGrp] = useState<string | null>(null);

  useEffect(() => { mon.run(); vol.run(); curve.run(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!sel && mon.data?.spreads.length) setSel(mon.data.spreads[0].name); }, [mon.data, sel]);
  useEffect(() => { if (sel) det.run(sel, years); }, [sel, years]); // eslint-disable-line react-hooks/exhaustive-deps

  const flagsBy = useMemo(() => {
    const m = new Map<string, Flag[]>();
    mon.data?.flags.forEach((f) => m.set(f.name, [...(m.get(f.name) ?? []), f]));
    return m;
  }, [mon.data]);
  const counts = useMemo(() => {
    const c = { extreme: 0, stretched: 0, elevated: 0, normal: 0 };
    mon.data?.spreads.forEach((r) => { if (r.model) c[r.model.state.level]++; });
    return c;
  }, [mon.data]);
  const asof = mon.data?.spreads[0]?.date;

  const pick = (name: string) => { setSel(name); document.getElementById("mon-detail")?.scrollIntoView({ behavior: "smooth", block: "start" }); };

  return (
    <div className="view page">
      {/* ---------------- summary strip */}
      <section className="panel">
        <div className="sumstrip">
          <div style={{ minWidth: 210 }}>
            <div className="dim" style={{ fontSize: 10, textTransform: "uppercase", letterSpacing: "0.06em" }}>Monitor</div>
            <div style={{ fontSize: 15, fontWeight: 600, marginTop: 2 }}>What to watch today</div>
            <div className="dim" style={{ fontSize: 11, marginTop: 2 }}>Daily closes{asof ? ` · as of ${asof}` : ""}</div>
          </div>
          {(["extreme", "stretched", "elevated", "normal"] as const).map((k) => (
            <div key={k} className="sumcell">
              <div className="mono" style={{ fontSize: 22, color: counts[k] ? LEVEL_COLOR[k] : "var(--text-3)" }}>{counts[k]}</div>
              <div className="dim" style={{ fontSize: 10.5, textTransform: "uppercase", letterSpacing: "0.05em" }}>{k}</div>
            </div>
          ))}
          <div className="sumcell" style={{ flex: 1, alignItems: "flex-start", textAlign: "left" }}>
            <div className="dim" style={{ fontSize: 10, textTransform: "uppercase", letterSpacing: "0.05em", marginBottom: 4 }}>Top of the list</div>
            {mon.data?.spreads.slice(0, 3).map((r) => (
              <div key={r.name} style={{ fontSize: 11.5, lineHeight: 1.6, cursor: "pointer", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: "100%" }} onClick={() => pick(r.name)}>
                <span style={{ color: LEVEL_COLOR[r.model?.state.level ?? "normal"] }}>■</span> <b style={{ fontWeight: 600 }}>{r.label}</b> <span className="muted">{headline(r)}</span>
              </div>
            ))}
          </div>
          {mon.loading && <span className="spin" />}
        </div>
        {mon.error && <div className="err">{mon.error}</div>}
      </section>

      {/* ---------------- watch cards */}
      <SectionTitle
        title="Spreads"
        sub="sorted by distance from normal · gauge: ▼ z (1y; 3m for calendar spreads) · ○ seasonal z · ┆ OU s-score · shaded = ±2σ"
        right={<div className="chips">
          <button className={`chip ${grp == null ? "on" : ""}`} onClick={() => setGrp(null)}>All {mon.data ? mon.data.spreads.length : ""}</button>
          {GROUPS.map((g) => {
            const n = mon.data?.spreads.filter((r) => r.group === g).length ?? 0;
            return n ? <button key={g} className={`chip ${grp === g ? "on" : ""}`} onClick={() => setGrp(g)}>{g} {n}</button> : null;
          })}
        </div>}
      />
      <div className="wgrid">
        {mon.data?.spreads.filter((r) => !grp || r.group === grp).map((r) => <WatchCard key={r.name} r={r} flags={flagsBy.get(r.name) ?? []} sel={r.name === sel} onSel={() => pick(r.name)} />)}
        {!mon.data && mon.loading && <div className="empty" style={{ gridColumn: "1 / -1", height: 120 }}>Computing models…</div>}
      </div>

      {/* ---------------- vol + curve */}
      <div className="two">
        <section className="panel">
          <div className="panel-h"><span className="title">Volatility watch</span><span className="spacer" />{vol.loading && <span className="spin" />}<span style={{ textTransform: "none" }}>front month · annualised %</span></div>
          {vol.error && <div className="err">{vol.error}</div>}
          <VolTable rows={vol.data?.products ?? []} />
        </section>
        <section className="panel">
          <div className="panel-h"><span className="title">Curve structure</span><span className="spacer" />{curve.loading && <span className="spin" />}<span style={{ textTransform: "none" }}>{curve.data ? `snapshot ${curve.data.asof}` : "per-contract settles"}</span></div>
          {curve.error && <div className="err">{curve.error}</div>}
          <CurveTable rows={curve.data?.products ?? []} />
        </section>
      </div>

      {/* ---------------- detail */}
      <div id="mon-detail" style={{ scrollMarginTop: 8 }} />
      <SectionTitle
        title={det.data?.label ?? sel ?? "Detail"}
        sub={det.data?.description}
        right={<>
          {det.loading && <span className="spin" />}
          <select className="field" value={sel ?? ""} onChange={(e) => setSel(e.target.value)}>
            {mon.data?.spreads.map((r) => <option key={r.name} value={r.name}>{r.label}</option>)}
          </select>
          <div className="seg">{[1, 3, 5, 10].map((y) => <button key={y} className={years === y ? "on" : ""} onClick={() => setYears(y)}>{y}y</button>)}</div>
        </>}
      />
      {det.error && <div className="err">{det.error}</div>}
      {det.data && <Detail d={det.data} flags={flagsBy.get(det.data.name) ?? []} ml={ml.data?.name === sel ? ml.data : undefined} mlLoading={ml.loading} mlError={ml.error} runMl={() => sel && ml.run(sel, years)} />}

      {/* ---------------- model library */}
      <SectionTitle
        title="Model library"
        sub="what runs in the lab today, and what to build next on free data"
        right={<div className="chips">
          <button className={`chip ${fam == null ? "on" : ""}`} onClick={() => setFam(null)}>All</button>
          {FAMILIES.map((f) => <button key={f} className={`chip ${fam === f ? "on" : ""}`} onClick={() => setFam(f)}>{f}</button>)}
        </div>}
      />
      <div className="lib-legend">
        <span><StatusBadge s="live" /> computed in the lab (Monitor, Models, Edge)</span>
        <span><StatusBadge s="code" /> in the code base, not on a screen yet</span>
        <span><StatusBadge s="next" /> roadmap: free data, model to build</span>
      </div>
      <div className="lgrid">
        {MODELS.filter((m) => !fam || m.family === fam).map((m) => (
          <div key={m.id} className="lcard">
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <StatusBadge s={m.status} />
              <span className="dim" style={{ fontSize: 10, textTransform: "uppercase", letterSpacing: "0.05em" }}>{m.family}</span>
            </div>
            <div style={{ fontWeight: 600, fontSize: 13, marginTop: 6 }}>{m.name}</div>
            <div style={{ marginTop: 6, color: "var(--text)", lineHeight: 1.5 }}>{m.question}</div>
            <div className="muted" style={{ marginTop: 6, lineHeight: 1.5 }}>{m.desk}</div>
            {m.reading && <div style={{ marginTop: 6, fontSize: 11, color: "var(--accent)" }}>→ {m.reading}</div>}
            <div className="dim" style={{ marginTop: 8, fontSize: 10.5 }}><b style={{ fontWeight: 500, color: "var(--text-2)" }}>Data</b> · {m.data}</div>
            <div className="refs">{m.refs.map((r) => <div key={r}>{r}</div>)}</div>
          </div>
        ))}
      </div>
      <div className="note" style={{ padding: "4px 2px 16px" }}>
        All readouts are fitted on past data only and describe the current state against history. They are diagnostics for a desk, not trade signals.
        Cracks, product, regional and inter-commodity spreads are built from continuous front-month series, corrected in two ways so the numbers are not artefacts of the rolls.
        Roll days (the day after any leg's expiry) are left out of everything built on daily changes: half-life, OU, ADF, variance ratio, Hurst, realized vol, regimes, anomalies and the daily-move flag.
        And because the legs roll on different days, their front contracts are not always at the usual delivery-month offset (late in the month WTI has moved to the next month while RBOB has not):
        z-scores, percentiles, the seasonal range and the OU level fit only use dates at the usual offset, with the window scaled to about a year of them, and when today is not at that offset the
        level is recomputed from the live curve on matching contracts (marked "same-offset level"). An OU fit whose half-life exceeds half its window, or whose long-run mean is outside the observed range, is not shown.
        Calendar spreads use one named pair of live contracts (about four years of history each): their z-score uses three months, because over a longer window
        the value mostly reflects the time left to expiry.
      </div>
    </div>
  );
}

function StatusBadge({ s }: { s: Status }) {
  const m = { live: ["LIVE", "var(--up)"], code: ["IN CODE", "var(--info)"], next: ["ROADMAP", "var(--text-3)"] }[s];
  return <span className="badge" style={{ color: m[1], borderColor: m[1] }}>{m[0]}</span>;
}

// ---------------------------------------------------------------- tables

function VolTable({ rows }: { rows: VolRow[] }) {
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="grid">
        <thead><tr>
          <th>Product</th><th className="num">RV 20d</th><th className="num">RV 60d</th><th className="num" title="Percentile of 20d realized vol over 3 years">3y pctl</th><th />
          <th className="num" title="HAR-RV forecast of realized vol over the next 5 days">HAR 5d</th><th>Regime</th><th>RV 20d, 1y</th>
        </tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.symbol}>
              <td><b style={{ fontWeight: 600 }} className="mono">{r.symbol}</b> <span className="dim" style={{ fontSize: 10.5 }}>{r.name}</span></td>
              <td className="num">{volPct(r.rv_20)}</td>
              <td className="num dim">{volPct(r.rv_60)}</td>
              <td className="num" style={{ color: num(r.rv_pct) && r.rv_pct > 85 ? "var(--warn)" : undefined }}>{num(r.rv_pct) ? r.rv_pct.toFixed(0) : "—"}</td>
              <td style={{ width: 70 }}><span className="pbar"><i style={{ width: `${r.rv_pct ?? 0}%`, background: num(r.rv_pct) && r.rv_pct > 85 ? "var(--warn)" : "var(--text-3)" }} /></span></td>
              <td className="num" title={r.har_skill ? `QLIKE  HAR ${fixed(r.har_skill.har?.qlike, 3)} · RV22 ${fixed(r.har_skill.rv22?.qlike, 3)} · EWMA ${fixed(r.har_skill.ewma94?.qlike, 3)}` : ""}>{volPct(r.har_5d)}</td>
              <td>{num(r.regime.state) ? <span className="state"><i style={{ background: REGIME[r.regime.state] }} />{REGIME_NAME[r.regime.state]}</span> : "—"}</td>
              <td style={{ width: 110 }}><Spark data={r.spark} w={100} color="var(--series-2)" /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CurveTable({ rows }: { rows: CurveRow[] }) {
  const cell = (c: CurveRow["m1m2"]) => c
    ? <td className="num" title={c.label}><span className={tone(c.value)}>{fixed(c.value, c.value !== 0 && Math.abs(c.value) < 0.1 ? 4 : 2, true)}</span> <span className="dim" style={{ fontSize: 10.5 }}>{fixed(c.pct, 1, true)}%</span></td>
    : <td className="num dim">—</td>;
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="grid">
        <thead><tr>
          <th>Product</th><th className="num">Front</th><th className="num" title="Front minus 2nd contract; positive = backwardation">M1–M2</th><th className="num">M1–M6</th><th className="num">M1–M12</th><th>Shape</th><th>Curve</th>
        </tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.symbol}>
              <td><b style={{ fontWeight: 600 }} className="mono">{r.symbol}</b> <span className="dim" style={{ fontSize: 10.5 }}>{r.contracts[0]}</span></td>
              <td className="num">{fixed(r.front, r.front < 10 ? 3 : 2)}</td>
              {cell(r.m1m2)}{cell(r.m1m6)}{cell(r.m1m12)}
              <td style={{ color: r.shape.startsWith("backwardation") ? "var(--text)" : "var(--text-2)" }}>{r.shape}</td>
              <td style={{ width: 96 }}><Spark data={r.curve.map((v, i) => [r.contracts[i], v])} w={88} color="var(--series-1)" /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="note" style={{ padding: "6px 10px 8px" }}>Positive M1–Mn means the front trades above deferred contracts (backwardation, tight prompt supply). In the theory of storage, backwardation goes with low inventories.</div>
    </div>
  );
}

// ---------------------------------------------------------------- detail

function Detail({ d, flags, ml, mlLoading, mlError, runMl }: { d: MonitorDetail; flags: Flag[]; ml?: MlOut; mlLoading: boolean; mlError?: string; runMl: () => void }) {
  const m = d.model;
  const panes = useMemo<TPane[]>(() => [
    {
      series: [
        { type: "line", data: d.upper, color: "#2c333c", width: 1, title: "+2σ", priceLine: false },
        { type: "line", data: d.lower, color: "#2c333c", width: 1, title: "−2σ", priceLine: false },
        { type: "line", data: d.mean, color: "#6f7883", width: 1, title: `${zLabel(d.z_window)} mean`, priceLine: false },
        { type: "line", data: d.series, color: "#338ced", width: 2, title: d.unit },
      ], weight: 3,
    },
    {
      series: [
        { type: "line", data: d.z, color: "#338ced", width: 1, title: `z ${zLabel(d.z_window)}` },
        { type: "line", data: d.z_seasonal, color: "#e76624", width: 1, title: "seasonal z" },
      ], weight: 1.3, hlines: [{ value: 2, color: "#2c333c" }, { value: 0, color: "#6f7883" }, { value: -2, color: "#2c333c" }],
    },
  ], [d]);

  const seas = d.seasonal;
  const kal = useMemo<TPane[] | null>(() => d.kalman ? [
    { series: [{ type: "line", data: d.kalman.beta, color: "#00a888", width: 2, title: "β" }], weight: 1.4, hlines: [{ value: d.kalman.static, color: "#6f7883", title: "static" }] },
    { series: [{ type: "line", data: d.kalman.z, color: "#338ced", width: 1, title: "innovation z" }], weight: 1, hlines: [{ value: 2, color: "#2c333c" }, { value: -2, color: "#2c333c" }] },
  ] : null, [d]);

  const last = d.series.length ? d.series[d.series.length - 1][1] : null;
  return (
    <>
      <div className="detail-grid">
        <section className="panel" style={{ height: 470 }}>
          <div className="panel-h"><span className="title">History</span><span className="spacer" /><span style={{ textTransform: "none" }}>{zLabel(d.z_window)} mean ±2σ · z {zLabel(d.z_window)}{d.z_window < 252 ? "" : " and seasonal z"}</span></div>
          <div style={{ flex: 1, minHeight: 0 }}><TimeChart panes={panes} /></div>
        </section>
        <section className="panel" style={{ height: 470 }}>
          <div className="panel-h"><span className="title">Model readout</span></div>
          <div className="panel-b">
            {m ? <>
              <div className="kpis" style={{ border: "1px solid var(--line)", borderRadius: 3, overflow: "hidden" }}>
                <div className="kpi"><div className="k">Last</div><div className="v">{fixed(last, 2)}</div><div className="s">{d.unit}</div></div>
                <div className="kpi"><div className="k">State</div><div className="v" style={{ color: LEVEL_COLOR[m.state.level], fontSize: 13 }}>{m.state.level}</div><div className="s">{m.state.side} · {m.state.behaviour}</div></div>
                <div className="kpi"><div className="k">z {zLabel(m.z_window)} / seasonal</div><div className="v">{fixed(m.z_1y, 2, true)} / {fixed(m.z_seasonal, 2, true)}</div><div className="s">pctl {num(m.pct_1y) ? m.pct_1y.toFixed(0) : "—"}</div></div>
                <div className="kpi"><div className="k">OU mean · σeq</div><div className="v">{fixed(m.ou.mu, 2)}</div><div className="s">σ {fixed(m.ou.sigma_eq, 2)} · s {fixed(m.ou.s_score, 2, true)}</div></div>
                <div className="kpi"><div className="k">OU {m.ou.horizon}d implied</div><div className="v">{fixed(m.ou.expected, 2)}</div><div className="s">{fixed(m.ou.expected_change, 2, true)} · HL {hl(m.ou.half_life)}</div></div>
                <div className="kpi"><div className="k">ADF p · VR(10)</div><div className="v">{fixed(m.adf_p, 3)}</div><div className="s">VR {fixed(m.vr, 2)} (p {fixed(m.vr_p, 2)}) · H {fixed(m.hurst, 2)}</div></div>
                <div className="kpi"><div className="k">Vol regime</div><div className="v" style={{ fontSize: 13 }}>{num(m.regime.state) ? REGIME_NAME[m.regime.state] : "—"}</div><div className="s">{m.regime.probs ? m.regime.probs.map((p) => (p * 100).toFixed(0)).join(" / ") + " %" : ""}</div></div>
                <div className="kpi"><div className="k">Kalman β</div><div className="v">{fixed(d.kalman?.beta_last, 3)}</div><div className="s">1y avg {fixed(d.kalman?.beta_1y, 3)} · static {d.kalman?.static ?? "—"}</div></div>
              </div>
              <Interpretation d={d} />
              {flags.length > 0 && <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 8 }}>
                {flags.map((f, i) => (
                  <div key={i} style={{ borderLeft: `2px solid var(--${f.severity})`, paddingLeft: 8 }}>
                    <span className={`sev ${f.severity}`}>{f.metric.replace("_", " ")}</span>
                    <div className="muted" style={{ marginTop: 2, lineHeight: 1.45, fontSize: 11 }}>{f.message.split(": ").slice(1).join(": ") || f.message}</div>
                  </div>
                ))}
              </div>}
            </> : <div className="empty">No model readout (history too short)</div>}
          </div>
        </section>
      </div>

      <div className="three">
        <section className="panel" style={{ height: 300 }}>
          <div className="panel-h"><span className="title">Seasonal range</span><span className="spacer" /><span style={{ textTransform: "none" }}>{seas.year} vs {seas.years[0]}–{seas.years[seas.years.length - 1]}</span></div>
          <div className="legend" style={{ padding: "6px 10px 0" }}>
            <span><i style={{ background: "var(--series-1)" }} />{seas.year}</span>
            <span><i style={{ background: "var(--series-2)" }} />{(seas.year ?? 0) - 1}</span>
            <span><i style={{ background: "#6f7883" }} />5y mean</span>
            <span><i style={{ background: "#4a535e" }} />5y min / max</span>
          </div>
          <div style={{ flex: 1, minHeight: 0 }}>
            <XYChart x={seas.doy} zero={false}
              series={[
                { name: "5y max", y: seas.max, color: "#4a535e", width: 1 },
                { name: "5y min", y: seas.min, color: "#4a535e", width: 1 },
                { name: "5y mean", y: seas.mean, color: "#6f7883", width: 1, dash: "3 3" },
                { name: String((seas.year ?? 0) - 1), y: seas.last_year, color: "var(--series-2)", width: 1.25 },
                { name: String(seas.year), y: seas.current, color: "var(--series-1)", width: 2 },
              ]}
              xFormat={(v) => MONTHS[Math.min(11, new Date(Date.UTC(2025, 0, v)).getUTCMonth())]}
              tipX={(v) => doyLabel(v)} yFormat={(v) => v.toFixed(2)} />
          </div>
        </section>
        <section className="panel" style={{ height: 300 }}>
          <div className="panel-h"><span className="title">OU projection</span><span className="spacer" /><span style={{ textTransform: "none" }}>if the last year's dynamics persist</span></div>
          {d.ou_path && last != null ? <div style={{ flex: 1, minHeight: 0 }}>
            <XYChart x={[0, ...d.ou_path.step]} zero={false}
              series={[
                { name: "+1σ", y: [last, ...d.ou_path.upper], color: "#4a535e", width: 1 },
                { name: "−1σ", y: [last, ...d.ou_path.lower], color: "#4a535e", width: 1 },
                { name: "mean path", y: [last, ...d.ou_path.mean], color: "var(--series-3)", width: 2 },
              ]}
              xFormat={(v) => `${v.toFixed(0)}d`} tipX={(v) => `T+${v.toFixed(0)} trading days`} yFormat={(v) => v.toFixed(2)} />
          </div> : <div className="empty">Not mean-reverting over the last year: no OU projection.</div>}
        </section>
        <section className="panel" style={{ height: 300 }}>
          <div className="panel-h"><span className="title">Kalman hedge ratio</span><span className="spacer" /><span style={{ textTransform: "none" }}>long leg on short leg, USD</span></div>
          {kal ? <div style={{ flex: 1, minHeight: 0 }}><TimeChart panes={kal} digits={3} /></div> : <div className="empty">No leg data</div>}
        </section>
      </div>

      <section className="panel" style={{ height: ml ? 380 : "auto" }}>
        <div className="panel-h">
          <span className="title">ML diagnostics</span>
          <span style={{ textTransform: "none" }} className="dim">causal GMM vol regimes and Isolation Forest, refit monthly on past data</span>
          <span className="spacer" />
          <button className="btn" onClick={runMl} disabled={mlLoading}>{mlLoading ? <span className="spin" /> : null} {ml ? "Recompute" : "Run history (≈20 s)"}</button>
        </div>
        {mlError && <div className="err">{mlError}</div>}
        {ml && <Ml m={ml} />}
      </section>
    </>
  );
}

function Interpretation({ d }: { d: MonitorDetail }) {
  const m = d.model;
  if (!m) return null;
  const lines: string[] = [];
  const z = m.z_1y, zs = m.z_seasonal;
  if (d.level_note) lines.push(`Today ${d.level_note}.`);
  if (num(z)) lines.push(`${d.label} is ${Math.abs(z).toFixed(1)}σ ${z > 0 ? "above" : "below"} its ${d.z_window <= 100 ? "3-month" : "1-year"} mean${num(zs) ? ` and ${Math.abs(zs).toFixed(1)}σ ${zs > 0 ? "above" : "below"} its seasonal norm` : ""}.`);
  if (m.state.behaviour === "mean-reverting" && num(m.ou.half_life) && num(m.ou.mu)) {
    lines.push(`Over the past year it has mean-reverted with a half-life near ${m.ou.half_life.toFixed(0)} trading days; the OU fit implies ${fixed(m.ou.expected_change, 2, true)} over ${m.ou.horizon} days if that persists.`);
  } else {
    lines.push("The past year gives no reliable evidence of mean reversion (ADF and variance ratio), so a stretched reading can keep extending: look for a fundamental cause first.");
  }
  if (d.kalman && num(d.kalman.beta_last) && Math.abs(d.kalman.beta_last - d.kalman.static) > 0.1 * Math.abs(d.kalman.static)) {
    lines.push(`The dynamic hedge ratio (${d.kalman.beta_last.toFixed(2)}) is away from the static ${d.kalman.static}: the quoted spread carries outright exposure.`);
  }
  if (num(m.rv_pct) && m.rv_pct > 85) lines.push(`Volatility of daily changes is in the top ${Math.max(1, 100 - m.rv_pct).toFixed(0)}% of the year: widen thresholds and size down.`);
  if (d.legs) lines.push(`This is one pair of live contracts (${d.legs.map((l) => l.contract).join(", ")}), so its history mixes market moves with the drift of a time spread as expiry approaches; the regional and continuous spreads have the long history.`);
  if (m.anomaly.length && Math.max(...m.anomaly) > 0) lines.push("The Isolation Forest flags a recent day as unusual: check for a roll or bad print before acting.");
  return <div className="interp">{lines.map((l, i) => <p key={i}>{l}</p>)}</div>;
}

function Ml({ m }: { m: MlOut }) {
  const panes = useMemo<TPane[]>(() => {
    const reg = new Map(m.regime.map(([t, r]) => [t, r]));
    return [
      { series: [{ type: "line", data: m.series.map(([t, v]) => ({ time: t, value: v, color: REGIME[reg.get(t) ?? -1] ?? "#6f7883" })), color: "#6f7883", width: 2, title: "by regime" }], weight: 3 },
      { series: [{ type: "histogram", data: m.anomaly.map(([t, v]) => ({ time: t, value: v, color: v > 0 ? "#fbb315" : "#2c333c" })), color: "#2c333c", title: "anomaly" }], weight: 1.2 },
    ];
  }, [m]);
  return (
    <div style={{ display: "flex", flexDirection: "column", flex: 1, minHeight: 0 }}>
      <div className="legend" style={{ padding: "6px 10px" }}>
        {REGIME.map((c, i) => <span key={i}><i className="sq" style={{ background: c }} />{REGIME_NAME[i]}</span>)}
        <span><i className="sq" style={{ background: "#fbb315" }} />anomaly &gt; 0</span>
      </div>
      <div style={{ flex: 1, minHeight: 0 }}><TimeChart panes={panes} /></div>
    </div>
  );
}
