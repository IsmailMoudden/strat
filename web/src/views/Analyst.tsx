import DOMPurify from "dompurify";
import { marked } from "marked";
import { useRef, useState } from "react";
import { streamAnalysis } from "../lib/api";
import type { Leg } from "../App";

const TOOL_LABEL: Record<string, string> = {
  trade_analytics: "valuing legs and greeks",
  evaluate_variant: "testing a variant",
  scenarios: "running scenarios",
  vol_surface: "reading the smile",
  market_context: "checking curve, realized vol and positioning",
  backtest: "backtesting the structure",
  monitor_flags: "scanning spread monitor",
  news: "reading news",
};

export function AnalystPanel({ legs, ai }: { legs: Leg[]; ai: { available: boolean; model: string } | null }) {
  const [thesis, setThesis] = useState("");
  const [question, setQuestion] = useState("");
  const [lang, setLang] = useState("Français");
  const [steps, setSteps] = useState<{ name: string; input: any; t: number }[]>([]);
  const [report, setReport] = useState<string | null>(null);
  const [meta, setMeta] = useState<string>("");
  const [err, setErr] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const t0 = useRef(0);

  if (!ai?.available) {
    return (
      <div className="empty">
        <div style={{ maxWidth: 560, textAlign: "left" }}>
          <div style={{ color: "var(--text)", fontSize: 13, marginBottom: 8 }}>The analyst needs Claude API credentials</div>
          <div className="note" style={{ fontSize: 12 }}>
            Sign in once with the Anthropic CLI, then restart the lab:
            <pre className="mono" style={{ background: "var(--bg)", border: "1px solid var(--line)", padding: 10, borderRadius: 3, color: "var(--text)" }}>
{`ant auth login        # or export ANTHROPIC_API_KEY=...
energylab ui`}
            </pre>
            API usage is billed to your Claude Console organization. Default model: {ai?.model ?? "claude-opus-5-6"} (set ENERGYLAB_MODEL to change).
          </div>
        </div>
      </div>
    );
  }

  const run = async () => {
    setRunning(true); setErr(null); setReport(null); setSteps([]); setMeta("");
    abort.current = new AbortController();
    t0.current = performance.now();
    try {
      await streamAnalysis(
        { legs: legs.map(({ id: _id, ...l }) => l), thesis: thesis || undefined, question: question || undefined, language: lang },
        (ev, data) => {
          if (ev === "tool") setSteps((s) => [...s, { ...data, t: (performance.now() - t0.current) / 1000 }]);
          if (ev === "done") {
            setReport(data.report);
            const u = data.usage ?? {};
            setMeta(`${data.model} · ${data.tool_calls} tool calls · ${((performance.now() - t0.current) / 1000).toFixed(0)}s · ${u.input_tokens ?? "?"} in / ${u.output_tokens ?? "?"} out tokens`);
          }
          if (ev === "error") setErr(data.message);
        },
        abort.current.signal,
      );
    } catch (e) { if ((e as Error).name !== "AbortError") setErr((e as Error).message); }
    finally { setRunning(false); }
  };

  return (
    <div style={{ flex: 1, display: "grid", gridTemplateColumns: "300px minmax(0,1fr)", minHeight: 0 }}>
      <div style={{ borderRight: "1px solid var(--line)", padding: 10, display: "flex", flexDirection: "column", gap: 10, overflow: "auto" }}>
        <label className="lbl">Thesis<textarea className="field" rows={3} value={thesis} onChange={(e) => setThesis(e.target.value)} placeholder="Why this trade? e.g. vol is cheap into OPEC, downside skew overpriced" style={{ height: "auto", padding: 8, resize: "vertical", textTransform: "none" }} /></label>
        <label className="lbl">Question<textarea className="field" rows={2} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Optional: what should the analysis focus on?" style={{ height: "auto", padding: 8, resize: "vertical", textTransform: "none" }} /></label>
        <label className="lbl">Language<select className="field" value={lang} onChange={(e) => setLang(e.target.value)}><option>Français</option><option>English</option></select></label>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn primary" onClick={run} disabled={running}>{running ? <span className="spin" /> : "▶"} Analyse trade</button>
          {running && <button className="btn" onClick={() => abort.current?.abort()}>Stop</button>}
        </div>
        <div className="timeline">
          {steps.map((s, i) => (
            <div key={i}><span className="dim">{s.t.toFixed(0).padStart(3, " ")}s</span><b>{s.name}</b><span>{TOOL_LABEL[s.name] ?? ""}</span></div>
          ))}
          {running && <div><span className="spin" /> <span>thinking…</span></div>}
        </div>
        <div className="note">Claude calls the lab's own tools (pricing, scenarios, smile, backtest, monitor, news) and writes a desk note. It can be wrong: check numbers against the tabs.</div>
      </div>
      <div style={{ overflow: "auto", padding: "4px 20px 20px" }}>
        {err && <div className="err">{err}</div>}
        {!report && !err && <div className="empty">{running ? "Analysis in progress…" : "Run the analyst to get a desk note on this structure"}</div>}
        {report && (
          <>
            <div className="mono dim" style={{ fontSize: 10.5, padding: "8px 0" }}>{meta}</div>
            <div className="md" dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(marked.parse(report, { async: false }) as string) }} />
          </>
        )}
      </div>
    </div>
  );
}
