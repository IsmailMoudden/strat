// Analyst desk: run the agents (flash or full desk), follow them live, read the briefs.
import { useEffect, useMemo, useState } from "react";
import { agents, type DeskBrief, type DeskRun, type DeskRunRow } from "../lib/api";
import { BlockView, Markdown } from "../components/Blocks";
import { NoAi } from "./Chat";

const AGENT_NAME: Record<string, string> = { vol: "Vol & options", curve: "Crude curve", products: "Products & cracks", macro: "Geopolitics & news", flash: "Flash", desk: "Desk" };

export function Desk({ ai }: { ai: { available: boolean; model: string } | null }) {
  const [rows, setRows] = useState<DeskRunRow[]>([]);
  const [run, setRun] = useState<DeskRun | null>(null);
  const [lang, setLang] = useState("Français");
  const [err, setErr] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  const refresh = () => agents.runs().then((r) => setRows(r.runs)).catch((e) => setErr((e as Error).message));
  useEffect(() => { refresh(); }, []);
  useEffect(() => {
    if (!run && rows.length) { const done = rows.find((r) => r.status === "done") ?? rows[0]; agents.run(done.run_id).then(setRun).catch(() => {}); }
  }, [rows]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (run?.status !== "running") return;
    const t = setInterval(async () => {
      try { const r = await agents.run(run.run_id); setRun(r); if (r.status !== "running") refresh(); } catch { /* retry next tick */ }
    }, 2500);
    return () => clearInterval(t);
  }, [run?.run_id, run?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  const start = async (mode: "flash" | "full") => {
    setErr(null); setStarting(true);
    try { const { run_id } = await agents.start(mode, lang); setRun(await agents.run(run_id)); refresh(); }
    catch (e) { setErr((e as Error).message); }
    finally { setStarting(false); }
  };

  if (!ai?.available) return <NoAi model={ai?.model} />;
  const running = run?.status === "running";

  return (
    <div className="desk">
      <aside className="desk-side">
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <button className="btn primary" disabled={starting || running} onClick={() => start("flash")}>⚡ Flash (≈1 min, no web)</button>
          <button className="btn" disabled={starting || running} onClick={() => start("full")}>▶ Full desk (4 analysts + web)</button>
          <label className="lbl">Language<select className="field" value={lang} onChange={(e) => setLang(e.target.value)}><option>Français</option><option>English</option></select></label>
        </div>
        <div className="desk-runs">
          {rows.map((r) => (
            <div key={r.run_id} className={"chat-item" + (run?.run_id === r.run_id ? " active" : "")} onClick={() => agents.run(r.run_id).then(setRun)}>
              <span><b className={r.status === "done" ? "" : r.status === "running" ? "warn" : "down"}>{r.mode}</b> {r.started.slice(5, 16).replace("T", " ")}<br /><span className="dim">{r.headline ?? r.status}</span></span>
            </div>
          ))}
        </div>
        <div className="note">Agents read the platform screens, search the web (full desk), test ideas with the guardrailed backtester (roll-clean data, costs, Holm correction across the run) and file a brief.</div>
      </aside>
      <main className="desk-main">
        {err && <div className="err">{err}</div>}
        {!run && <div className="empty">No desk run yet. Start a flash for a one-minute read of the complex.</div>}
        {run && <RunView run={run} />}
      </main>
    </div>
  );
}

function RunView({ run }: { run: DeskRun }) {
  const running = run.status === "running";
  const s = run.summary;
  return (
    <div className="desk-run">
      <div className="mono dim" style={{ fontSize: 10.5 }}>
        {run.mode} · {run.started.replace("T", " ")} · {run.provider}/{run.model} · {run.status}{run.finished ? ` · ${secs(run.started, run.finished)}s` : ""}
      </div>
      {running && <Progress run={run} />}
      {s && (
        <section className="desk-summary">
          <h2>{s.headline}</h2>
          <div className="desk-grid">
            {s.takeaways.length > 0 && <List title="Takeaways" items={s.takeaways} />}
            {s.top_ideas.length > 0 && <List title="Top ideas" items={s.top_ideas} />}
            {s.disagreements.length > 0 && <List title="Disagreements" items={s.disagreements} />}
            {s.risks_today.length > 0 && <List title="Risks today" items={s.risks_today} />}
          </div>
        </section>
      )}
      {run.errors.map((e, i) => <div key={i} className="err">{AGENT_NAME[e.agent] ?? e.agent}: {e.message}</div>)}
      <AllSignals briefs={run.briefs} />
      {run.briefs.map((b) => <BriefView key={b.agent} b={b} />)}
    </div>
  );
}

function Progress({ run }: { run: DeskRun }) {
  const by = useMemo(() => {
    const m = new Map<string, { t: string; text: string }[]>();
    for (const p of run.progress) m.set(p.agent, [...(m.get(p.agent) ?? []), p]);
    return m;
  }, [run.progress]);
  return (
    <div className="desk-progress">
      {[...run.agents, ...(by.has("desk") ? ["desk"] : [])].map((a) => {
        const ev = by.get(a) ?? [];
        const done = ev.some((e) => e.text === "brief filed");
        return (
          <div key={a} className="agent-lane">
            <b>{done ? "✓" : <span className="spin" />} {AGENT_NAME[a] ?? a}</b>
            <div className="timeline">{ev.slice(-6).map((e, i) => <div key={i}><span className="dim">{e.t.slice(11, 19)}</span><span>{e.text}</span></div>)}</div>
          </div>
        );
      })}
    </div>
  );
}

function AllSignals({ briefs }: { briefs: DeskBrief[] }) {
  const rows = briefs.flatMap((b) => b.signals.map((s) => ({ ...s, agent: b.agent })));
  if (!rows.length) return null;
  rows.sort((a, b) => b.conviction - a.conviction);
  return (
    <section className="panel" style={{ padding: 0 }}>
      <div className="panel-h"><span className="title">Signals</span><span className="spacer" /><span>sorted by conviction</span></div>
      <table className="grid signals">
        <thead><tr><th>Market</th><th>View</th><th>Horizon</th><th>Conv.</th><th>Why</th><th>Invalidation</th><th>Analyst</th></tr></thead>
        <tbody>
          {rows.map((s, i) => (
            <tr key={i}>
              <td><b>{s.market}</b></td>
              <td className={dirClass(s.direction)}>{s.direction}</td>
              <td className="dim">{s.horizon}</td>
              <td className="mono">{"●".repeat(s.conviction)}<span className="dim">{"●".repeat(5 - s.conviction)}</span></td>
              <td>{s.why}</td>
              <td className="dim">{s.invalidation}</td>
              <td className="dim">{AGENT_NAME[s.agent] ?? s.agent}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function BriefView({ b }: { b: DeskBrief }) {
  const blocks = new Map(b.blocks.map((x) => [x.id, x]));
  const used = new Set(b.strategies.flatMap((s) => s.chart_ids));
  const rest = b.blocks.filter((x) => !used.has(x.id) && x.kind !== "table");
  return (
    <section className="brief">
      <div className="brief-h">
        <span className="block-kind">{AGENT_NAME[b.agent] ?? b.title}</span>
        <h3>{b.headline}</h3>
        <span className="dim">{b.stance}</span>
      </div>
      <Markdown text={b.debrief} />
      {b.strategies.map((s, i) => (
        <div key={i} className="strategy">
          <div><b>{s.name}</b> <span className="tag">{s.kind.replace("_", " ")}</span></div>
          <div className="note" style={{ fontSize: 12.5, color: "var(--text-2)" }}>{s.rationale}</div>
          <div className="mono" style={{ fontSize: 11.5 }}>{s.test_result}</div>
          <div className="strategy-charts">{s.chart_ids.map((id) => blocks.get(id)).filter(Boolean).map((blk) => <BlockView key={blk!.id} block={blk!} height={220} />)}</div>
        </div>
      ))}
      {rest.length > 0 && (
        <details><summary className="dim">Other charts from this analyst ({rest.length})</summary>
          <div className="strategy-charts">{rest.map((blk) => <BlockView key={blk.id} block={blk} height={200} />)}</div>
        </details>
      )}
      {b.sources.length > 0 && (
        <details><summary className="dim">Sources ({b.sources.length})</summary>
          <ul className="sources">{b.sources.map((u, i) => <li key={i}><a href={u} target="_blank" rel="noreferrer">{u}</a></li>)}</ul>
        </details>
      )}
    </section>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  return <div><div className="lbl">{title}</div><ul>{items.map((x, i) => <li key={i}>{x}</li>)}</ul></div>;
}

const dirClass = (d: string) => (/long|buy|bull|steep/i.test(d) ? "up" : /short|sell|bear|flat/i.test(d) ? "down" : "");
const secs = (a: string, b: string) => Math.round((new Date(b).getTime() - new Date(a).getTime()) / 1000);
