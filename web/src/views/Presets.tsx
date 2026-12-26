import { useEffect, useMemo, useRef, useState } from "react";
import type { LegIn } from "../lib/api";
import { DEFAULT_FAVORITES, GROUPS, PRESETS, WIDTHS, fromTicket, resolve, shape, type Preset, type ResolveCtx } from "../lib/presets";
import { px } from "../lib/format";
import { withId, type Ctx } from "../App";

// ------------------------------------------------------------------ persisted settings

const load = <T,>(k: string, d: T): T => { try { const v = localStorage.getItem(k); return v ? (JSON.parse(v) as T) : d; } catch { return d; } };
const save = (k: string, v: unknown) => localStorage.setItem(k, JSON.stringify(v));

export function usePresetState() {
  const [lots, setLots] = useState<number>(() => load("el.pre.lots", 10));
  const [width, setWidth] = useState<number>(() => load("el.pre.width", 0.05));
  const [favs, setFavs] = useState<string[]>(() => load("el.pre.favs", DEFAULT_FAVORITES));
  const [mine, setMine] = useState<Preset[]>(() => load("el.pre.mine", []));
  useEffect(() => save("el.pre.lots", lots), [lots]);
  useEffect(() => save("el.pre.width", width), [width]);
  useEffect(() => save("el.pre.favs", favs), [favs]);
  useEffect(() => save("el.pre.mine", mine), [mine]);
  const all = useMemo(() => [...PRESETS, ...mine], [mine]);
  return { lots, setLots, width, setWidth, favs, setFavs, mine, setMine, all };
}
export type PresetState = ReturnType<typeof usePresetState>;

export const legText = (l: LegIn) =>
  `${l.quantity > 0 ? "+" : "−"}${Math.abs(l.quantity)} ${l.contract} ${l.kind === "future" ? "F" : `${px(l.strike!, l.contract)} ${l.kind === "call" ? "C" : "P"}`}`;

// ------------------------------------------------------------------ glyph

function Glyph({ y, on }: { y: number[] | null; on?: boolean }) {
  const W = 46, H = 20;
  if (!y) return <svg width={W} height={H} className="glyph"><path d={`M3 ${H - 6} h${W - 6} M3 6 h${W - 6}`} stroke="var(--text-3)" strokeDasharray="2 2" fill="none" /></svg>;
  const lo = Math.min(...y, 0), hi = Math.max(...y, 0), r = hi - lo || 1;
  const Y = (v: number) => 2 + (H - 4) * (1 - (v - lo) / r);
  const pts = y.map((v, i) => `${(2 + ((W - 4) * i) / (y.length - 1)).toFixed(1)},${Y(v).toFixed(1)}`).join(" ");
  return (
    <svg width={W} height={H} className="glyph">
      <line x1={2} x2={W - 2} y1={Y(0)} y2={Y(0)} stroke="var(--line-2)" />
      <polyline points={pts} fill="none" stroke={on ? "var(--accent)" : "var(--text-2)"} strokeWidth={1.5} strokeLinejoin="round" />
    </svg>
  );
}

const VIEW_TONE: Record<string, string> = { bullish: "up", bearish: "down", "long vol": "accent", "short vol": "muted", hedge: "muted", term: "muted", spread: "muted", custom: "muted" };

// ------------------------------------------------------------------ favourites row

export function PresetChips({ ctx, st, onOpen }: { ctx: Ctx; st: PresetState; onOpen: () => void }) {
  const x: ResolveCtx = { market: ctx.market, product: ctx.product, contract: ctx.contract, lots: st.lots, dir: 1, width: st.width };
  const favs = st.favs.map((id) => st.all.find((p) => p.id === id)).filter((p): p is Preset => !!p);
  return (
    <>
      <div style={{ display: "flex", minWidth: 0, overflow: "hidden", flex: "0 1 auto" }}>
      {favs.map((p) => {
        const r = resolve(p, x);
        return (
          <button key={p.id} className="btn ghost" style={{ padding: "0 7px" }} disabled={"error" in r}
            onClick={(e) => { if ("legs" in r) ctx.setLegs((ls) => [...(e.shiftKey ? ls : []), ...r.legs.map(withId)]); }}
            title={"legs" in r ? `${p.name} ×${st.lots} (Shift: append)\n${r.legs.map(legText).join("\n")}` : r.error}>
            {short(p.name)}
          </button>
        );
      })}
      </div>
      <button className="btn" style={{ flex: "none" }} onClick={onOpen} title="Preset library (p)">Presets <kbd>p</kbd></button>
    </>
  );
}

const short = (n: string) => n.replace("Risk reversal", "RR").replace("Strangle", "Strgl").replace("Calendar ", "Cal ").replace("Producer", "Prod").replace("Consumer", "Cons").replace("Call spread", "Call spd").replace("Put spread", "Put spd");

// ------------------------------------------------------------------ library

export function PresetPanel({ ctx, st, onClose }: { ctx: Ctx; st: PresetState; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [dir, setDir] = useState<1 | -1>(1);
  const [group, setGroup] = useState<string>("All");
  const [sel, setSel] = useState(0);
  const [saving, setSaving] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const qRef = useRef<HTMLInputElement>(null);
  useEffect(() => { qRef.current?.focus(); }, []);

  const x: ResolveCtx = { market: ctx.market, product: ctx.product, contract: ctx.contract, lots: st.lots, dir, width: st.width };
  const F = ctx.forwards.get(ctx.contract) ?? 0;

  const list = useMemo(() => {
    const t = q.trim().toLowerCase();
    return st.all.filter((p) => (group === "All" || p.group === group || (group === "★" && st.favs.includes(p.id)))
      && (!t || `${p.name} ${p.group} ${p.view} ${p.desc}`.toLowerCase().includes(t)));
  }, [q, group, st.all, st.favs]);
  useEffect(() => { setSel(0); }, [q, group]);

  const resolved = useMemo(() => new Map(list.map((p) => [p.id, resolve(p, x)])),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [list, ctx.contract, ctx.product, st.lots, st.width, dir, ctx.market]);
  const cur = list[Math.min(sel, list.length - 1)];
  const curR = cur ? resolved.get(cur.id) : undefined;

  const apply = (p: Preset, append: boolean) => {
    const r = resolved.get(p.id) ?? resolve(p, x);
    if ("error" in r) { setErr(r.error); return; }
    ctx.setLegs((ls) => [...(append ? ls : []), ...r.legs.map(withId)]);
    onClose();
  };
  const toggleFav = (id: string) => st.setFavs((f) => (f.includes(id) ? f.filter((v) => v !== id) : [...f, id]));
  const saveTicket = () => {
    const p = fromTicket(saving ?? "", ctx.legs, { market: ctx.market, product: ctx.product, contract: ctx.contract });
    if ("error" in p) { setErr(p.error); return; }
    st.setMine((m) => [...m, p]);
    setSaving(null); setErr(null); setGroup("My presets");
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") { e.stopPropagation(); onClose(); }
    else if (e.key === "ArrowDown") { setSel((s) => Math.min(s + 1, list.length - 1)); e.preventDefault(); }
    else if (e.key === "ArrowUp") { setSel((s) => Math.max(s - 1, 0)); e.preventDefault(); }
    else if (e.key === "Enter" && cur && saving === null) { apply(cur, e.shiftKey); e.preventDefault(); }
  };

  const groups = ["All", "★", ...GROUPS.filter((g) => g !== "My presets" || st.mine.length)];
  let lastGroup = "";

  return (
    <div className="panel presets" onKeyDown={onKey}>
      <div className="panel-h" style={{ gap: 8 }}>
        <span className="title">Presets</span>
        <span className="dim mono" style={{ fontSize: 11 }}>on {ctx.contract} · F {px(F, ctx.contract)}</span>
        <span className="spacer" />
        <kbd>Esc</kbd>
      </div>
      <div className="cmd" style={{ gap: 10, height: 36 }}>
        <div className="cmd-in" style={{ maxWidth: 220 }}>
          <span className="prompt">⌕</span>
          <input ref={qRef} value={q} onChange={(e) => setQ(e.target.value)} placeholder="search: fly, collar, crack…" spellCheck={false} />
        </div>
        <div className="seg">
          <button className={dir > 0 ? "on" : ""} onClick={() => setDir(1)}>Buy</button>
          <button className={dir < 0 ? "on" : ""} onClick={() => setDir(-1)}>Sell</button>
        </div>
        <label className="muted" style={{ fontSize: 11, display: "flex", alignItems: "center", gap: 5 }}>Lots
          <input className="field mono" type="number" min={1} step={1} value={st.lots} style={{ width: 56 }}
            onChange={(e) => { const v = Math.round(Number(e.target.value)); if (v > 0) st.setLots(v); }} />
        </label>
        <span className="muted" style={{ fontSize: 11 }}>Width</span>
        <div className="seg" title="Wing width as % of the forward, for strikes written in widths">
          {WIDTHS.map((v) => <button key={v} className={st.width === v ? "on" : ""} onClick={() => st.setWidth(v)}>{(v * 100).toFixed(v < 0.1 && v * 1000 % 10 ? 1 : 0)}%</button>)}
        </div>
      </div>
      <div className="tabs" style={{ paddingLeft: 6 }}>
        {groups.map((g) => (
          <button key={g} className={group === g ? "on" : ""} onClick={() => setGroup(g)}>
            {g}{g !== "All" && <span className="k">{g === "★" ? st.favs.length : st.all.filter((p) => p.group === g).length}</span>}
          </button>
        ))}
      </div>
      <div className="presets-body">
        <div className="presets-list">
          {list.map((p, i) => {
            const r = resolved.get(p.id)!;
            const head = group === "All" && p.group !== lastGroup ? (lastGroup = p.group) : null;
            const ok = "legs" in r;
            return (
              <div key={p.id}>
                {head && <div className="presets-gh">{head}</div>}
                <div className={`preset ${i === sel ? "on" : ""} ${ok ? "" : "off"}`} onMouseEnter={() => setSel(i)}
                  onClick={(e) => ok && apply(p, e.shiftKey)} title={ok ? "Click: replace the ticket · Shift-click: append" : r.error}>
                  <Glyph y={ok ? shape(r.legs, F, st.width) : null} on={i === sel} />
                  <span className="nm">{p.name}</span>
                  <span className={`vw ${VIEW_TONE[dir < 0 ? flipView(p.view) : p.view]}`}>{dir < 0 ? flipView(p.view) : p.view}</span>
                  <button className={`star ${st.favs.includes(p.id) ? "on" : ""}`} title="Pin to the ticket bar"
                    onClick={(e) => { e.stopPropagation(); toggleFav(p.id); }}>★</button>
                  {p.custom && <button className="star" title="Delete this preset"
                    onClick={(e) => { e.stopPropagation(); st.setMine((m) => m.filter((v) => v.id !== p.id)); st.setFavs((f) => f.filter((v) => v !== p.id)); }}>×</button>}
                </div>
              </div>
            );
          })}
          {!list.length && <div className="empty" style={{ height: 120 }}>No preset matches</div>}
        </div>
        <div className="presets-detail">
          {cur && curR ? (
            <>
              <div style={{ fontWeight: 600, color: "var(--text)", marginBottom: 4 }}>{dir < 0 ? "Sell " : ""}{cur.name} <span className="grp">{cur.group}</span></div>
              <div className="note" style={{ marginBottom: 10, color: "var(--text-2)" }}>{cur.desc}</div>
              {"legs" in curR ? (
                <table className="grid"><tbody>
                  {curR.legs.map((l, i) => (
                    <tr key={i}>
                      <td className={`mono ${l.quantity > 0 ? "up" : "down"}`} style={{ width: 40 }}>{l.quantity > 0 ? "+" : "−"}{Math.abs(l.quantity)}</td>
                      <td className="mono">{l.contract}</td>
                      <td className="mono num">{l.kind === "future" ? "" : px(l.strike!, l.contract)}</td>
                      <td className="muted">{l.kind === "future" ? "future" : l.kind}</td>
                      <td className="dim mono num">{l.strike ? `${((l.strike / (ctx.forwards.get(l.contract) ?? l.strike) - 1) * 100).toFixed(1)}%` : ""}</td>
                    </tr>
                  ))}
                </tbody></table>
              ) : <div className="down" style={{ fontSize: 12 }}>{curR.error}</div>}
              <div style={{ display: "flex", gap: 6, marginTop: 10 }}>
                <button className="btn primary" disabled={!("legs" in curR)} onClick={() => apply(cur, false)}>Load <kbd>⏎</kbd></button>
                <button className="btn" disabled={!("legs" in curR)} onClick={() => apply(cur, true)}>Append <kbd>⇧⏎</kbd></button>
              </div>
            </>
          ) : <div className="empty">Pick a preset</div>}
          <div className="note" style={{ marginTop: "auto", paddingTop: 10 }}>
            Strikes are set on the live forward: ATM rounds to the listed strike step, wings are multiples of the width, Δ strikes use the contract's ATM vol (skew ignored, so put wings land slightly closer than on the real surface). Other products are matched by month code. Loading replaces the ticket; edit any strike or size in the blotter afterwards.
          </div>
        </div>
      </div>
      <div className="cmd" style={{ borderTop: "1px solid var(--line)", borderBottom: 0, gap: 8 }}>
        {saving === null ? (
          <button className="btn ghost" disabled={!ctx.legs.length} onClick={() => { setSaving(""); setErr(null); }}
            title="Store the current ticket as a preset (strikes as % of forward, sizes as ratios)">+ Save current ticket as preset</button>
        ) : (
          <>
            <input className="field" autoFocus value={saving} placeholder="name, e.g. Winter gas fly" style={{ width: 220 }}
              onChange={(e) => setSaving(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") { saveTicket(); e.preventDefault(); e.stopPropagation(); } }} />
            <button className="btn primary" onClick={saveTicket}>Save</button>
            <button className="btn ghost" onClick={() => setSaving(null)}>Cancel</button>
          </>
        )}
        {err && <span className="down" style={{ fontSize: 11 }}>{err}</span>}
        <span style={{ flex: 1 }} />
        <span className="dim" style={{ fontSize: 11 }}><kbd>↑</kbd><kbd>↓</kbd> select · <kbd>⏎</kbd> load · <kbd>⇧⏎</kbd> append</span>
      </div>
    </div>
  );
}

const flipView = (v: string) => ({ bullish: "bearish", bearish: "bullish", "long vol": "short vol", "short vol": "long vol" } as Record<string, string>)[v] ?? v;
