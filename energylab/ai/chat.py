"""Desk chat: a conversational analyst with the platform tools, the web, and rich answers (payoffs, equity curves,
tables, price charts) streamed to the UI.

Each conversation keeps two parallel records, saved under ``$ENERGYLAB_HOME/chat/<id>.json``:

* ``messages``: the exact API history (assistant content blocks, tool results), append-only, replayed unchanged
  on the next turn so thinking blocks and tool calls stay valid;
* ``display``: what the UI shows: user text, and assistant turns as an ordered list of parts (text, tool step,
  display block).

The SDK tool runner streams each model turn (``stream=True``); text deltas, tool starts and display blocks go to
the caller's ``emit(kind, data)`` as they happen.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import uuid
from collections.abc import Callable
from pathlib import Path

from energylab.agents.runtime import make_tools
from energylab.agents.tools import DeskContext
from energylab.ai import llm
from energylab.data.store import home

log = logging.getLogger(__name__)
_locks: dict[str, threading.Lock] = {}

SYSTEM = """You are the desk analyst in an oil trading lab used by traders of WTI, Brent, refined products and
their options. Today is {today}. Answer like a sharp colleague on the desk: direct, numbers first, short.

You have the platform's tools (market overview, curves, spread monitor, vol watch with the validated debiased OVX
forecast, the Edge signal board, product models, COT, news, the latest desk briefs from the analyst agents, the
lab's research results), a structure pricer that shows payoff charts, a guardrailed backtester for systematic
rules (roll-clean data, costs, Holm correction; its verdict is final), chart and table display tools, and web
search/fetch for anything current.

- Use tools whenever the answer depends on data; do not guess numbers. Quote units.
- When a strategy comes up, price it with price_structure so the trader sees the payoff, or test the rule with
  test_signal. Use show_history / show_table when a chart or table says it faster than prose. The user sees the
  charts inline where you call them; refer to them, do not repeat every number.
- Be honest about limits: free delayed data, option vols are proxies, not exchange quotes; a backtest is not an
  edge unless the tester says it survives. Cite web sources with their URL.
- Format: markdown, short paragraphs or bullets, tables only for comparisons. Reply in the user's language.
This is research for a paper-trading desk, not investment advice."""

TOOL_LABELS = {
    "market_overview": "market overview", "forward_curve": "forward curve", "spread_monitor": "spread monitor",
    "vol_watch": "vol watch", "edge_board": "edge board", "product_models": "product models",
    "cot_positioning": "COT positioning", "news_headlines": "news", "lab_research": "lab research",
    "price_structure": "pricing structure", "test_signal": "backtesting", "show_history": "chart",
    "show_table": "table", "latest_briefs": "desk briefs", "web_search": "web search", "web_fetch": "reading page",
}


def _dir() -> Path:
    path = home() / "chat"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _path(conv_id: str) -> Path:
    if not conv_id.replace("-", "").isalnum():
        raise ValueError("bad conversation id")
    return _dir() / f"{conv_id}.json"


def new_conversation() -> dict:
    conv = {"id": uuid.uuid4().hex[:12], "title": "New chat", "created": dt.datetime.now().isoformat(timespec="seconds"),
            "updated": None, "messages": [], "display": []}
    _save(conv)
    return conv


def load(conv_id: str) -> dict:
    path = _path(conv_id)
    if not path.exists():
        raise KeyError(conv_id)
    return json.loads(path.read_text())


def _save(conv: dict) -> None:
    conv["updated"] = dt.datetime.now().isoformat(timespec="seconds")
    path = _path(conv["id"])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(conv, default=str))
    tmp.replace(path)


def list_conversations(limit: int = 50) -> list[dict]:
    out = []
    for f in sorted(_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        try:
            c = json.loads(f.read_text())
        except json.JSONDecodeError:
            continue
        out.append({"id": c["id"], "title": c.get("title"), "updated": c.get("updated")})
    return out


def delete(conv_id: str) -> None:
    _path(conv_id).unlink(missing_ok=True)


def _dump_content(content) -> list[dict]:
    """Assistant content blocks as plain dicts, unchanged, for replay."""
    out = []
    for b in content:
        out.append(b.model_dump(exclude_none=True) if hasattr(b, "model_dump") else b)
    return out


def _dump_param(msg) -> dict:
    content = msg.get("content")
    if isinstance(content, list):
        content = [c.model_dump(exclude_none=True) if hasattr(c, "model_dump") else c for c in content]
    return {"role": msg["role"], "content": content}


def chat_turn(conv_id: str, user_text: str, emit: Callable[[str, dict], None], client=None,
              max_iterations: int = 16) -> dict:
    """Run one user turn: stream the answer through ``emit`` and save the conversation."""
    lock = _locks.setdefault(conv_id, threading.Lock())
    if not lock.acquire(blocking=False):
        raise RuntimeError("this conversation is already answering")
    try:
        return _turn(conv_id, user_text, emit, client, max_iterations)
    finally:
        lock.release()


def _turn(conv_id: str, user_text: str, emit, client, max_iterations: int) -> dict:
    conv = load(conv_id)
    client = client or llm.get_client()
    p = llm.profile()
    parts: list[dict] = []

    def add_text(delta: str) -> None:
        if parts and parts[-1]["type"] == "text":
            parts[-1]["text"] += delta
        else:
            parts.append({"type": "text", "text": delta})
        emit("text", {"delta": delta})

    def on_block(block: dict) -> None:
        parts.append({"type": "block", "block": block})
        emit("block", block)

    ctx = DeskContext(run_id=f"chat-{conv_id}", agent="chat", on_block=on_block)
    tools = make_tools(ctx, eager=True) + llm.web_tools(max_searches=5, max_fetches=5)
    history = list(conv["messages"])
    user_msg = {"role": "user", "content": user_text}
    history.append(user_msg)
    conv["display"].append({"role": "user", "text": user_text, "t": dt.datetime.now().isoformat(timespec="seconds")})
    if conv["title"] == "New chat":
        conv["title"] = user_text.strip().split("\n")[0][:60]

    runner = client.beta.messages.tool_runner(
        model=p.model, max_tokens=32000, system=SYSTEM.format(today=dt.date.today().isoformat()),
        tools=tools, messages=list(history), output_config={"effort": "medium"},
        max_iterations=max_iterations, stream=True, **llm.runner_options(),
    )
    new_msgs: list[dict] = [user_msg]
    stop_reason = None
    usage = {"input_tokens": 0, "output_tokens": 0}
    try:
        for stream in runner:
            for event in stream:
                et = getattr(event, "type", None)
                if et == "content_block_start":
                    cb = event.content_block
                    if getattr(cb, "type", None) in ("tool_use", "server_tool_use"):
                        step = {"type": "tool", "name": cb.name, "label": TOOL_LABELS.get(cb.name, cb.name)}
                        parts.append(step)
                        emit("tool", step)
                elif et == "content_block_delta" and getattr(event.delta, "type", None) == "text_delta":
                    add_text(event.delta.text)
            message = stream.get_final_message()
            new_msgs.append({"role": "assistant", "content": _dump_content(message.content)})
            stop_reason = message.stop_reason
            u = getattr(message, "usage", None)
            if u is not None:
                usage["input_tokens"] += getattr(u, "input_tokens", 0) or 0
                usage["output_tokens"] += getattr(u, "output_tokens", 0) or 0
            if stop_reason not in ("tool_use", "pause_turn"):
                break
            reply = runner.generate_tool_call_response()
            if reply is not None:
                new_msgs.append(_dump_param(reply))
    except Exception as e:  # noqa: BLE001 - keep what was produced, report the error
        log.exception("chat turn failed")
        emit("error", {"message": f"{type(e).__name__}: {e}"})
        stop_reason = "error"
    if stop_reason == "refusal":
        add_text("\n\n_The model declined this request._")
    # keep the API history consistent: only whole assistant turns that ended the turn or were answered
    if new_msgs[-1]["role"] == "assistant" and stop_reason in ("tool_use", "pause_turn", "error"):
        new_msgs = new_msgs[:-1]
    if len(new_msgs) > 1:
        conv["messages"].extend(new_msgs)
    conv["display"].append({"role": "assistant", "parts": parts, "stop_reason": stop_reason, "usage": usage,
                            "model": p.model, "t": dt.datetime.now().isoformat(timespec="seconds")})
    _save(conv)
    emit("done", {"stop_reason": stop_reason, "usage": usage, "model": p.model, "title": conv["title"]})
    return conv
