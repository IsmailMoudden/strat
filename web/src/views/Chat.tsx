// Desk chat, ChatGPT-style: conversation list on the left, one centered thread, composer at the bottom.
// Answers stream token by token; tool steps show as small chips and charts/tables appear inline where the
// analyst produced them.
import { useEffect, useRef, useState } from "react";
import { agents, streamPost, type AssistantPart, type ChatConv, type ChatDisplay } from "../lib/api";
import { BlockView, Markdown } from "../components/Blocks";

const STARTERS = [
  "Fais-moi un point rapide sur le pétrole ce matin : prix, courbe, vol, cracks.",
  "La vol WTI est-elle chère ? Compare l'OVX à la prévision débiaisée.",
  "Montre-moi le payoff d'un call spread CL 2 mois 80/90 et ses greeks.",
  "Teste un momentum 20 jours sur le crack 3-2-1 avec les coûts.",
  "Qu'est-ce qui a bougé le Brent cette semaine ? Cherche sur le web.",
  "Résume les derniers briefs des agents du desk.",
];

export function Chat({ ai }: { ai: { available: boolean; model: string } | null }) {
  const [list, setList] = useState<{ id: string; title: string; updated: string | null }[]>([]);
  const [conv, setConv] = useState<ChatConv | null>(null);
  const [live, setLive] = useState<AssistantPart[] | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  const refresh = () => agents.chats().then((r) => setList(r.conversations)).catch(() => {});
  useEffect(() => { refresh(); }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ block: "end" }); }, [conv?.display.length, live]);

  const open = async (id: string) => { setErr(null); setLive(null); setConv(await agents.chat(id)); };
  const fresh = () => { setConv(null); setLive(null); setErr(null); box.current?.focus(); };
  const remove = async (id: string) => { await agents.deleteChat(id); if (conv?.id === id) fresh(); refresh(); };

  const send = async (msg?: string) => {
    const q = (msg ?? text).trim();
    if (!q || busy) return;
    setText(""); setErr(null); setBusy(true);
    let c = conv;
    if (!c) { c = await agents.newChat(); }
    const user: ChatDisplay = { role: "user", text: q };
    c = { ...c, display: [...c.display, user] };
    setConv(c);
    const parts: AssistantPart[] = [];
    setLive([]);
    abort.current = new AbortController();
    const push = () => setLive([...parts]);
    try {
      await streamPost(`/api/chat/${c.id}/message`, { text: q }, (ev, data) => {
        if (ev === "text") {
          const last = parts[parts.length - 1];
          if (last && last.type === "text") last.text += data.delta; else parts.push({ type: "text", text: data.delta });
          push();
        } else if (ev === "tool") { parts.push({ type: "tool", name: data.name, label: data.label }); push(); }
        else if (ev === "block") { parts.push({ type: "block", block: data }); push(); }
        else if (ev === "error") setErr(data.message);
      }, abort.current.signal);
    } catch (e) {
      if ((e as Error).name !== "AbortError") setErr((e as Error).message);
    } finally {
      setBusy(false); setLive(null);
      try { setConv(await agents.chat(c.id)); } catch { /* keep local */ }
      refresh();
    }
  };

  if (!ai?.available) return <NoAi model={ai?.model} />;

  return (
    <div className="chat">
      <aside className="chat-side">
        <button className="btn primary" onClick={fresh} style={{ width: "100%" }}>+ New chat</button>
        <div className="chat-list">
          {list.map((c) => (
            <div key={c.id} className={"chat-item" + (conv?.id === c.id ? " active" : "")} onClick={() => open(c.id)}>
              <span>{c.title}</span>
              <button className="x" title="Delete" onClick={(e) => { e.stopPropagation(); remove(c.id); }}>×</button>
            </div>
          ))}
        </div>
        <div className="note">Model: {ai.model}. Uses the platform tools, the lab backtester and the web.</div>
      </aside>
      <main className="chat-main">
        <div className="chat-thread">
          {!conv?.display.length && !live && (
            <div className="chat-empty">
              <h2>Desk analyst</h2>
              <p>Ask about the market, a structure, a spread, or a strategy to test.</p>
              <div className="starters">{STARTERS.map((s) => <button key={s} onClick={() => send(s)}>{s}</button>)}</div>
            </div>
          )}
          {conv?.display.map((m, i) => <Message key={i} m={m} />)}
          {live && <Message m={{ role: "assistant", parts: live }} streaming />}
          {err && <div className="err">{err}</div>}
          <div ref={bottom} />
        </div>
        <div className="composer">
          <textarea
            ref={box} rows={1} value={text} placeholder="Message the desk analyst…"
            onChange={(e) => { setText(e.target.value); e.target.style.height = "auto"; e.target.style.height = Math.min(e.target.scrollHeight, 200) + "px"; }}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
          />
          {busy ? <button className="send" onClick={() => abort.current?.abort()} title="Stop">■</button>
                : <button className="send" onClick={() => send()} disabled={!text.trim()} title="Send">↑</button>}
        </div>
        <div className="composer-note">Research tool for a paper desk. Free delayed data, proxy vols: check numbers before acting.</div>
      </main>
    </div>
  );
}

function Message({ m, streaming }: { m: ChatDisplay; streaming?: boolean }) {
  if (m.role === "user") return <div className="msg user"><div className="bubble">{m.text}</div></div>;
  const parts = m.parts;
  return (
    <div className="msg assistant">
      <div className="avatar">◆</div>
      <div className="content">
        {parts.map((p, i) =>
          p.type === "text" ? <Markdown key={i} text={p.text} />
            : p.type === "tool" ? <span key={i} className="tool-chip">{p.label}</span>
            : <BlockView key={i} block={p.block} />)}
        {streaming && <span className="caret" />}
        {!streaming && m.usage && <div className="msg-meta">{m.model} · {m.usage.input_tokens} in / {m.usage.output_tokens} out tokens{m.stop_reason && m.stop_reason !== "end_turn" ? ` · ${m.stop_reason}` : ""}</div>}
      </div>
    </div>
  );
}

export function NoAi({ model }: { model?: string }) {
  return (
    <div className="empty">
      <div style={{ maxWidth: 620, textAlign: "left" }}>
        <div style={{ color: "var(--text)", fontSize: 13, marginBottom: 8 }}>The desk agents and the chat need Claude credentials</div>
        <div className="note" style={{ fontSize: 12 }}>
          Claude API: sign in with the Anthropic CLI (or set ANTHROPIC_API_KEY), then restart the lab.
          Microsoft Foundry: set ENERGYLAB_PROVIDER=foundry, ANTHROPIC_FOUNDRY_RESOURCE and ANTHROPIC_FOUNDRY_API_KEY (or ENERGYLAB_FOUNDRY_ENTRA=1).
          <pre className="mono" style={{ background: "var(--bg)", border: "1px solid var(--line)", padding: 10, borderRadius: 3, color: "var(--text)" }}>
{`ant auth login        # or export ANTHROPIC_API_KEY=...
energylab ui`}
          </pre>
          Default model: {model ?? "claude-opus-5-6"}. See docs/AGENTS.md.
        </div>
      </div>
    </div>
  );
}
