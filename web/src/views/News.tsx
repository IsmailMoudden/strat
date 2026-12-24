import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useAsync } from "../components/hooks";

const PRESETS: [string, string][] = [
  ["All energy", "crude oil OR natural gas OR OPEC OR refinery"],
  ["Crude", "crude oil OR Brent OR WTI"],
  ["OPEC+", "OPEC"],
  ["Nat gas / LNG", "natural gas OR LNG OR Henry Hub OR TTF"],
  ["Refining", "refinery OR gasoline OR diesel OR crack spread"],
  ["Geopolitics", "Iran OR Russia sanctions OR Red Sea OR tanker"],
];

function ago(iso: string | null): string {
  if (!iso) return "";
  const m = Math.round((Date.now() - Date.parse(iso)) / 60000);
  if (m < 60) return `${Math.max(m, 0)}m`;
  if (m < 48 * 60) return `${Math.round(m / 60)}h`;
  return `${Math.round(m / 1440)}d`;
}

export function News() {
  const [q, setQ] = useState(PRESETS[0][1]);
  const [text, setText] = useState("");
  const [days, setDays] = useState(7);
  const news = useAsync(api.news);
  useEffect(() => { news.run(q, days); }, [q, days]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="view" style={{ gridTemplateRows: "minmax(0,1fr)" }}>
      <section className="panel">
        <div className="panel-h" style={{ height: 40, gap: 12 }}>
          <span className="title">News</span>
          <div className="chips">{PRESETS.map(([l, v]) => <button key={l} className={`chip ${q === v ? "on" : ""}`} onClick={() => setQ(v)}>{l}</button>)}</div>
          <span className="spacer" />
          <form onSubmit={(e) => { e.preventDefault(); if (text.trim()) setQ(text.trim()); }}>
            <input className="field" placeholder="Search, e.g. Cushing stocks" value={text} onChange={(e) => setText(e.target.value)} style={{ width: 240, textTransform: "none" }} />
          </form>
          <div className="seg">{[1, 3, 7, 14].map((d) => <button key={d} className={days === d ? "on" : ""} onClick={() => setDays(d)}>{d}d</button>)}</div>
          {news.loading && <span className="spin" />}
        </div>
        <div className="panel-b flush">
          {news.error && <div className="err">{news.error}</div>}
          {news.data?.items.map((n, i) => (
            <a key={i} href={n.url} target="_blank" rel="noreferrer" style={{ display: "grid", gridTemplateColumns: "56px 130px minmax(0,1fr)", gap: 12, padding: "9px 12px", borderBottom: "1px solid var(--line)" }}>
              <span className="mono dim" title={n.published ?? ""}>{ago(n.published)}</span>
              <span className="muted" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{n.source}</span>
              <span>
                <span style={{ color: "var(--text)", fontWeight: 500 }}>{n.title}</span>
                {n.summary && <div className="muted" style={{ fontSize: 11.5, marginTop: 3, lineHeight: 1.5, display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>{n.summary}</div>}
              </span>
            </a>
          ))}
          {news.data && !news.data.items.length && <div className="empty">No articles for this query</div>}
          {!news.data && news.loading && <div className="empty">Fetching RSS and GDELT…</div>}
        </div>
      </section>
    </div>
  );
}
