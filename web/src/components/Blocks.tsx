// Rich blocks produced by the agents and the chat tools: payoff, equity curve, table, price series.
import DOMPurify from "dompurify";
import { marked } from "marked";
import type { Block } from "../lib/api";
import { compact, fixed, pct, px } from "../lib/format";
import { TimeChart } from "./TimeChart";
import { XYChart } from "./XYChart";

export function Markdown({ text, className = "md" }: { text: string; className?: string }) {
  const html = DOMPurify.sanitize(marked.parse(text, { async: false }) as string);
  return <div className={className} dangerouslySetInnerHTML={{ __html: html }} />;
}

export function BlockView({ block, height = 260 }: { block: Block; height?: number }) {
  return (
    <figure className="block">
      <figcaption><span className="block-kind">{LABEL[block.kind] ?? block.kind}</span>{block.title}</figcaption>
      {block.kind === "payoff" && <PayoffBlock d={block.data} height={height} />}
      {block.kind === "equity" && <EquityBlock d={block.data} height={height} />}
      {block.kind === "timeseries" && <SeriesBlock d={block.data} height={height} />}
      {block.kind === "table" && <TableBlock d={block.data} />}
    </figure>
  );
}

const LABEL: Record<string, string> = { payoff: "Payoff", equity: "Backtest", timeseries: "Chart", table: "Table" };

function PayoffBlock({ d, height }: { d: any; height: number }) {
  const p = d.payoff, s = d.summary ?? {}, c = p.underlying as string;
  const be: number[] = (s.breakevens ?? []).filter((b: number) => b >= p.x[0] && b <= p.x[p.x.length - 1]);
  const g = s.greeks ?? {};
  return (
    <>
      <div style={{ height }}>
        <XYChart
          x={p.x}
          series={[
            { name: "Expiry", y: p.expiry, color: "var(--expiry)", width: 2, shadeZero: true },
            ...(p.mid ? [{ name: `T+${p.mid_days}d`, y: p.mid, color: "var(--series-2)", width: 1.5 }] : []),
            { name: "Today", y: p.today, color: "var(--series-1)", width: 2 },
          ]}
          xFormat={(v) => px(v, c)}
          yFormat={(v) => compact(v, true)}
          tipX={(v, i) => `${c} ${px(v, c)} (${pct(p.shift[i], 1, true)})`}
          vlines={[{ x: p.forward, label: `F ${px(p.forward, c)}`, color: "var(--accent)", dash: true }, ...p.strikes.map((k: number) => ({ x: k, color: "var(--line-2)" }))]}
          points={be.map((b) => ({ x: b, y: 0, label: px(b, c), color: "var(--text)" }))}
        />
      </div>
      <div className="block-kpis">
        <Kpi k="Premium" v={compact(s.net_premium, true)} />
        <Kpi k="Max gain" v={s.unbounded_upside ? "unlimited" : compact(s.max_profit, true)} />
        <Kpi k="Max loss" v={s.unbounded_downside ? "unlimited" : compact(s.max_loss, true)} />
        <Kpi k="Breakeven" v={(s.breakevens ?? []).map((b: number) => px(b, c)).join(" / ") || "—"} />
        <Kpi k="P(profit)" v={pct(s.probability_of_profit, 0)} />
        <Kpi k="Δ lots" v={fixed(g.delta_lots, 2, true)} />
        <Kpi k="Vega $/pt" v={compact(g.vega, true)} />
        <Kpi k="Theta $/d" v={compact(g.theta, true)} />
      </div>
    </>
  );
}

function EquityBlock({ d, height }: { d: any; height: number }) {
  const e = d.equity, s = d.stats ?? {};
  const data = e.dates.map((t: string, i: number) => [t, e.values[i]] as [string, number]);
  const cls = d.verdict === "survives" ? "up" : d.verdict === "weak" ? "warn" : "down";
  return (
    <>
      <div style={{ height }}>
        <TimeChart digits={3} panes={[{ series: [{ type: "area", data, color: "#338ced", title: "net P&L", negative: true }], hlines: [{ value: 0 }] }]} />
      </div>
      <div className="block-kpis">
        <Kpi k="Verdict" v={d.verdict} cls={cls} />
        <Kpi k="Sharpe net" v={fixed(s.sharpe_net, 2, true)} />
        <Kpi k="gross" v={fixed(s.sharpe_gross, 2, true)} />
        <Kpi k="halves" v={`${fixed(s.sharpe_first_half, 2, true)} / ${fixed(s.sharpe_second_half, 2, true)}`} />
        <Kpi k="last 3y" v={fixed(s.sharpe_last_3y, 2, true)} />
        <Kpi k="p Holm" v={fixed(d.p_holm, 3)} />
        <Kpi k="trades" v={String(s.trades ?? "—")} />
        <Kpi k="years" v={String(s.years ?? "—")} />
      </div>
    </>
  );
}

function SeriesBlock({ d, height }: { d: any; height: number }) {
  const colors = ["#338ced", "#e76624", "#00a888"];
  return (
    <div style={{ height }}>
      <TimeChart panes={[{ series: d.series.map((s: any, i: number) => ({ type: "line", data: s.t.map((t: string, j: number) => [t, s.v[j]]), color: colors[i % 3], title: s.name, width: 2 })) }]} />
    </div>
  );
}

function TableBlock({ d }: { d: any }) {
  return (
    <div className="block-table">
      <table>
        <thead><tr>{d.columns.map((c: string, i: number) => <th key={i}>{c}</th>)}</tr></thead>
        <tbody>
          {d.rows.map((r: any[], i: number) => (
            <tr key={i}>{r.map((v, j) => <td key={j} className={typeof v === "number" ? "num" : ""}>{typeof v === "number" ? fmtNum(v) : String(v ?? "")}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const fmtNum = (v: number) => (Math.abs(v) >= 1000 ? compact(v) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(Math.abs(v) < 1 ? 3 : 2));

function Kpi({ k, v, cls }: { k: string; v: string; cls?: string }) {
  return <div className="bk"><span>{k}</span><b className={cls}>{v}</b></div>;
}
