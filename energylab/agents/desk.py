"""The analyst desk: several Claude agents, each covering one part of the oil complex, read the platform and the
web, test their ideas with the lab's guardrailed tools and file a short brief; a head-of-desk pass merges them.

Runs are stateless functions of the configuration (provider, model, data), so the same code runs from the UI,
the CLI (`energylab desk run`, cron) or an Azure Container Apps job / Functions timer. Each run is written to
``$ENERGYLAB_HOME/agents/runs/<run_id>.json`` while it progresses.

Two modes:
* ``flash``: one fast agent, platform data only (no web), a few bullets and signals in about a minute.
* ``full``: the four analysts in parallel with web access, then the desk summary.

Agents run on the Messages API with the SDK tool runner: Claude Managed Agents is not offered on Microsoft
Foundry, and keeping the loop here keeps the two providers on one code path.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from energylab.agents.runtime import make_tools
from energylab.agents.tools import DeskContext
from energylab.ai import llm
from energylab.data.store import home

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- brief schema


class Signal(BaseModel):
    market: str = Field(description="Instrument or spread, e.g. 'CL front', 'Brent-WTI', 'HO crack', 'CL vol'")
    direction: str = Field(description="long / short / neutral / buy vol / sell vol / steepener / flattener ...")
    horizon: str = Field(description="e.g. 'days', '1-4 weeks', '1-3 months'")
    conviction: int = Field(ge=1, le=5)
    why: str = Field(description="One or two sentences with the numbers behind it")
    evidence: list[str] = Field(default_factory=list, description="Platform readings or source URLs")
    invalidation: str = Field(description="What would prove this wrong")


class Strategy(BaseModel):
    name: str
    kind: Literal["option_structure", "systematic_rule", "discretionary"]
    rationale: str
    structure_json: str | None = Field(None, description="For option_structure: the JSON passed to price_structure")
    signal_spec_json: str | None = Field(None, description="For systematic_rule: the JSON passed to test_signal")
    test_result: str = Field(description="What the lab tools showed: premium/max loss/breakevens, or the "
                                         "backtest verdict with Sharpe and Holm p; 'not tested' otherwise")
    chart_ids: list[str] = Field(default_factory=list, description="chart_id values returned by the tools")


class Brief(BaseModel):
    headline: str = Field(description="One line a trader reads in three seconds")
    stance: str = Field(description="Overall read in a few words, e.g. 'bearish flat price, long vol'")
    signals: list[Signal] = Field(default_factory=list, max_length=6)
    strategies: list[Strategy] = Field(default_factory=list, max_length=3)
    debrief: str = Field(description="Markdown, at most about 200 words")
    sources: list[str] = Field(default_factory=list, description="URLs used")


class DeskSummary(BaseModel):
    headline: str
    takeaways: list[str] = Field(description="Three to six bullet points for the morning meeting")
    disagreements: list[str] = Field(description="Where the analysts disagree or the evidence conflicts")
    top_ideas: list[str] = Field(description="At most three ideas worth a trader's time, with the analyst who "
                                             "proposed each and whether the lab tested it")
    risks_today: list[str] = Field(description="Scheduled events and risks (EIA, OPEC+, data, expiries)")


# ---------------------------------------------------------------- analysts


@dataclass(frozen=True)
class Analyst:
    key: str
    title: str
    focus: str
    web: bool = True


ANALYSTS: dict[str, Analyst] = {a.key: a for a in (
    Analyst("vol", "Options & volatility strategist",
            "WTI and Brent implied vs realized vol, the variance premium (OVX vs the debiased forecast), term "
            "structure and smile of vol, event vol (EIA Wednesdays, OPEC+ meetings, expiries). Propose option "
            "structures that express a vol view with defined risk and show their payoffs."),
    Analyst("curve", "Crude curve & spreads analyst",
            "WTI and Brent flat price, curve shape (backwardation/contango, m1-m2, m1-m12), Brent-WTI, carry and "
            "roll yield, CFTC positioning, Cushing and US crude inventories, export arbitrage."),
    Analyst("products", "Refined products & cracks analyst",
            "3-2-1 and single cracks, diesel vs gasoline (HO-RB), ULSD and RBOB against Brent, seasonality, "
            "refinery runs and outages, distillate and gasoline stocks, NYH-ARA arbitrage."),
    Analyst("macro", "Geopolitics, news & sentiment analyst",
            "What moved or may move oil today: OPEC+ policy and compliance, sanctions and supply disruptions "
            "(Russia, Iran, Venezuela, Libya, Red Sea), macro and demand data, positioning and sentiment in the news "
            "flow. Separate noise from news that changes balances; say what is priced in."),
)}

FLASH = Analyst("flash", "Desk flash", "A fast read of the whole oil complex from the platform alone: biggest "
                "moves, stretched spreads, vol vs forecast, curve shape, positioning, and what to watch today.",
                web=False)

SYSTEM = """You are the {title} on an oil trading desk (physical and paper: WTI, Brent, products, options).
Today is {today}. Your coverage: {focus}

Your job is a fast, honest read for traders, and trade ideas only where the evidence supports them.

How to work:
- Start from the platform: call the tools that matter for your coverage (market_overview, forward_curve,
  spread_monitor, vol_watch, edge_board, product_models, cot_positioning, news_headlines). Read lab_research once:
  it lists what the lab validated out of sample (debiased OVX forecast of realized vol) and what it rejected
  (OU mean reversion of spreads, geopolitical-risk spikes as a price signal, the gasoline-to-diesel seasonal
  rotation, which the curve already prices). Do not re-propose a rejected idea unless you have a new angle.
{web_rule}
- Signals: say what the numbers show now, quote the number and its unit, give a conviction from 1 to 5 and what
  would invalidate it. Fewer, sharper signals beat a long list.
- Strategies (at most 3): an option structure goes through price_structure (it prices it and shows the payoff);
  a systematic rule goes through test_signal (fixed menu, roll-clean data, costs; every test in this desk run is
  Holm-corrected together, so test only rules you believe in, at most four tests). The verdict it returns is
  final: never present a "reject" or "weak" rule as an edge. A discretionary idea is fine if you label it so.
- Data limits to keep in mind: free, delayed prices; option vols are proxies (realized-vol or ETF based, not
  exchange quotes); OVX is computed from USO options. Say so when a conclusion depends on it.

Finish by calling submit_brief exactly once, with JSON matching this schema:
{schema}
Write every text field in {language}, in a trader's voice: short, specific, numbers first, no padding. The
debrief is at most about 200 words of markdown. This is research for a paper-trading desk, not investment advice."""

WEB_RULE = ("- Use web_search and web_fetch for what the platform cannot know: today's news, OPEC+ statements, the "
            "EIA weekly report, outages, flows, credible analyst commentary. Prefer primary sources (EIA, OPEC, "
            "exchanges, Reuters, Argus, Platts, company releases) and put every URL you rely on in sources.")
NO_WEB_RULE = "- You have no web access in this mode: work from the platform tools only and be quick (a few calls)."


def runs_dir() -> Path:
    path = home() / "agents" / "runs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def latest_run() -> dict | None:
    files = sorted(runs_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for f in files:
        try:
            run = json.loads(f.read_text())
        except json.JSONDecodeError:
            continue
        if run.get("status") == "done":
            return run
    return None


def list_runs(limit: int = 20) -> list[dict]:
    out = []
    for f in sorted(runs_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        try:
            r = json.loads(f.read_text())
        except json.JSONDecodeError:
            continue
        out.append({k: r.get(k) for k in ("run_id", "mode", "status", "started", "finished", "agents")}
                   | {"headline": (r.get("summary") or {}).get("headline")})
    return out


def load_run(run_id: str) -> dict | None:
    path = runs_dir() / f"{run_id}.json"
    return json.loads(path.read_text()) if path.exists() else None


class _Run:
    """Run state, saved to disk after every change so the UI (or another process) can follow it."""

    def __init__(self, mode: str, agents: list[str], language: str):
        self.lock = threading.Lock()
        self.data = {"run_id": dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4], "mode": mode,
                     "status": "running", "started": dt.datetime.now().isoformat(timespec="seconds"),
                     "finished": None, "agents": agents, "language": language, "provider": llm.profile().provider,
                     "model": llm.profile().model, "progress": [], "briefs": [], "summary": None, "errors": []}
        self.save()

    @property
    def run_id(self) -> str:
        return self.data["run_id"]

    def save(self) -> None:
        path = runs_dir() / f"{self.run_id}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, default=str))
        tmp.replace(path)

    def event(self, agent: str, text: str) -> None:
        with self.lock:
            self.data["progress"].append({"t": dt.datetime.now().isoformat(timespec="seconds"), "agent": agent,
                                          "text": text})
            self.save()

    def add_brief(self, brief: dict) -> None:
        with self.lock:
            self.data["briefs"].append(brief)
            self.save()

    def error(self, agent: str, msg: str) -> None:
        with self.lock:
            self.data["errors"].append({"agent": agent, "message": msg})
            self.save()


def _tool_label(block) -> str:
    name = getattr(block, "name", "?")
    inp = getattr(block, "input", {}) or {}
    if name == "web_search":
        return f"web search: {inp.get('query', '')}"
    if name == "web_fetch":
        return f"reading {inp.get('url', '')}"
    if name in ("forward_curve", "product_models", "cot_positioning"):
        return f"{name} {inp.get('symbol', '')}"
    if name == "test_signal":
        try:
            spec = json.loads(inp.get("spec_json", "{}"))
            return f"backtest {spec.get('series')} {spec.get('rule')}"
        except (json.JSONDecodeError, AttributeError):
            return "backtest"
    return name


def run_analyst(analyst: Analyst, run: _Run, language: str, client=None,
                on_event: Callable[[str, str], None] | None = None) -> dict:
    """Run one analyst agent to completion and return its brief (with the display blocks it produced)."""
    from anthropic import beta_tool

    client = client or llm.get_client()
    p = llm.profile()
    ctx = DeskContext(run_id=run.run_id, agent=analyst.key)
    submitted: dict = {}

    @beta_tool(eager_input_streaming=True)
    def submit_brief(brief_json: str) -> str:
        """File your brief. Call exactly once, at the end.

        Args:
            brief_json: JSON object matching the Brief schema given in the instructions.
        """
        try:
            brief = Brief.model_validate_json(brief_json)
        except ValidationError as e:
            return f"Invalid brief, fix and resubmit: {e.errors()[:5]}"
        submitted["brief"] = brief
        return "Brief filed. Stop here."

    tools = make_tools(ctx, eager=True, include_briefs=False, extra=[submit_brief])
    if analyst.web:
        tools += llm.web_tools()
    system = SYSTEM.format(title=analyst.title, today=dt.date.today().isoformat(), focus=analyst.focus,
                           web_rule=WEB_RULE if analyst.web else NO_WEB_RULE, language=language,
                           schema=json.dumps(Brief.model_json_schema(), separators=(",", ":")))
    effort = "low" if analyst.key == "flash" else _desk_effort(p)
    runner = client.beta.messages.tool_runner(
        model=p.model, max_tokens=32000, system=system, tools=tools,
        messages=[{"role": "user", "content": f"Produce today's brief for your coverage. Language: {language}."}],
        output_config={"effort": effort}, max_iterations=10 if analyst.key == "flash" else 24, stream=True,
        **llm.runner_options(),
    )
    usage = {"input_tokens": 0, "output_tokens": 0}
    last = None
    for stream in runner:
        message = stream.get_final_message()
        last = message
        u = getattr(message, "usage", None)
        if u is not None:
            usage["input_tokens"] += getattr(u, "input_tokens", 0) or 0
            usage["output_tokens"] += getattr(u, "output_tokens", 0) or 0
        for block in message.content:
            if getattr(block, "type", None) in ("tool_use", "server_tool_use") and block.name != "submit_brief":
                run.event(analyst.key, _tool_label(block))
                if on_event:
                    on_event(analyst.key, _tool_label(block))
        if "brief" in submitted:
            break
    runner_close = getattr(runner, "close", None)
    if callable(runner_close):
        runner_close()
    brief = submitted.get("brief")
    if brief is None:
        text = "\n".join(b.text for b in (last.content if last else []) if getattr(b, "type", None) == "text")
        reason = getattr(last, "stop_reason", None)
        raise RuntimeError(f"{analyst.key}: no brief filed (stop_reason={reason}). {text[:300]}")
    out = brief.model_dump()
    out |= {"agent": analyst.key, "title": analyst.title, "blocks": ctx.blocks, "usage": usage,
            "finished": dt.datetime.now().isoformat(timespec="seconds")}
    return out


def _desk_effort(p: llm.Profile) -> str:
    import os

    return os.environ.get("ENERGYLAB_DESK_EFFORT", "medium")


SUMMARY_SYSTEM = """You are the head of an oil trading desk. Merge your analysts' briefs into the morning note.
Be short and concrete, keep their numbers, flag disagreements honestly, and rank ideas by evidence: an idea the
lab tested and that survived ranks above an untested one; a rejected backtest is not an idea. Write in {language}.
This is research for a paper-trading desk, not investment advice."""


def summarize(briefs: list[dict], language: str, client=None) -> dict:
    client = client or llm.get_client()
    p = llm.profile()
    slim = [{k: b.get(k) for k in ("agent", "title", "headline", "stance", "signals", "strategies", "debrief")}
            for b in briefs]
    resp = client.beta.messages.parse(
        model=p.model, max_tokens=8000, system=SUMMARY_SYSTEM.format(language=language),
        messages=[{"role": "user", "content": "Briefs:\n" + json.dumps(slim, default=str)}],
        output_format=DeskSummary, output_config={"effort": "low"}, **llm.request_options(),
    )
    if resp.parsed_output is None:
        raise RuntimeError(f"desk summary failed (stop_reason={resp.stop_reason})")
    return resp.parsed_output.model_dump()


def run_desk(mode: Literal["flash", "full"] = "flash", agents: list[str] | None = None,
             language: str = "Français", on_start: Callable[[str], None] | None = None) -> dict:
    """Run the desk and return the saved run (also written to disk as it progresses)."""
    roster = [FLASH] if mode == "flash" else [ANALYSTS[k] for k in (agents or list(ANALYSTS)) if k in ANALYSTS]
    run = _Run(mode, [a.key for a in roster], language)
    if on_start:
        on_start(run.run_id)
    client = llm.get_client()

    def one(a: Analyst) -> None:
        run.event(a.key, "started")
        try:
            run.add_brief(run_analyst(a, run, language, client))
            run.event(a.key, "brief filed")
        except Exception as e:  # noqa: BLE001 - one analyst failing must not sink the desk
            log.exception("analyst %s failed", a.key)
            run.error(a.key, f"{type(e).__name__}: {e}")

    with ThreadPoolExecutor(max_workers=len(roster)) as pool:
        list(pool.map(one, roster))
    if mode == "full" and run.data["briefs"]:
        try:
            run.event("desk", "writing the desk summary")
            run.data["summary"] = summarize(run.data["briefs"], language, client)
        except Exception as e:  # noqa: BLE001
            run.error("desk", f"{type(e).__name__}: {e}")
    elif run.data["briefs"]:
        b = run.data["briefs"][0]
        run.data["summary"] = {"headline": b["headline"], "takeaways": [], "disagreements": [], "top_ideas": [],
                               "risks_today": []}
    run.data["status"] = "done" if run.data["briefs"] else "failed"
    run.data["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    run.save()
    return run.data


def start_desk(mode: Literal["flash", "full"], agents: list[str] | None, language: str) -> str:
    """Start a desk run in a background thread and return its run_id as soon as it exists."""
    ready = threading.Event()
    box: dict = {}

    def started(run_id: str) -> None:
        box["id"] = run_id
        ready.set()

    def target() -> None:
        try:
            run_desk(mode, agents, language, on_start=started)
        except Exception as e:  # noqa: BLE001
            box["error"] = f"{type(e).__name__}: {e}"
            ready.set()

    threading.Thread(target=target, daemon=True).start()
    ready.wait(30)
    if "id" not in box:
        raise RuntimeError(box.get("error", "desk did not start"))
    return box["id"]
