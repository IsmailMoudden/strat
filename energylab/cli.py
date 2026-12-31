"""Command line: energylab refresh | snapshot | monitor | analyze | mcp | ui."""
from __future__ import annotations

import argparse
import json
import logging
import sys


def _snapshot(args) -> None:
    from energylab.data.snapshot import market_snapshot

    snap = market_snapshot([s.upper() for s in args.symbols])
    print(json.dumps(snap.model_dump(mode="json"), indent=2))


def _refresh(args) -> None:
    from energylab.data.refresh import refresh_all

    print(json.dumps(refresh_all(), indent=2, default=str))


def _monitor(args) -> None:
    from energylab.lab import spread_frame
    from energylab.monitor import scan

    sp = spread_frame()
    print(sp.tail(3).round(3).to_string())
    for f in scan(sp):
        print(f"[{f.severity.upper():5}] {f.message}")


def _analyze(args) -> None:
    from energylab.ai.analyst import analyze, parse_trade
    from energylab.ai.tools import LabSession
    from energylab.data.snapshot import market_snapshot
    from energylab.lab import DEFAULT_SYMBOLS

    snap = market_snapshot(list(DEFAULT_SYMBOLS))
    trade, parsed = parse_trade(args.trade, snap)
    print(f"Parsed: {trade.describe()}")
    for a in parsed.assumptions:
        print(f"  assumption: {a}")
    res = analyze(LabSession.build(trade, snap), args.question, language=args.language,
                  on_message=lambda m: print(".", end="", flush=True, file=sys.stderr))
    print("\n" + res.report)


def _mcp(args) -> None:
    from energylab.mcp_server import main

    main()


def _desk(args) -> None:
    from energylab.agents.desk import run_desk

    run = run_desk(args.mode, args.agents or None, args.language)
    s = run.get("summary") or {}
    print(f"run {run['run_id']} ({run['status']}): {s.get('headline', '')}")
    for b in run["briefs"]:
        print(f"\n[{b['agent']}] {b['headline']}  ({b['stance']})")
        for sig in b["signals"]:
            print(f"  {sig['conviction']}/5 {sig['market']}: {sig['direction']} ({sig['horizon']}) - {sig['why']}")
    for e in run["errors"]:
        print(f"\n[{e['agent']}] failed: {e['message']}", file=sys.stderr)
    if run["status"] != "done":
        sys.exit(1)


def _ui(args) -> None:
    import threading
    import webbrowser

    import uvicorn

    from energylab.api.server import WEB_DIST

    if not WEB_DIST.exists():
        print("web/dist not found: build the front end first (cd web && npm ci && npm run build)", file=sys.stderr)
    url = f"http://{args.host}:{args.port}"
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"energylab ui on {url}")
    uvicorn.run("energylab.api.server:app", host=args.host, port=args.port, log_level="warning")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="energylab", description=__doc__)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("refresh", help="warm the data cache").set_defaults(fn=_refresh)
    s = sub.add_parser("snapshot", help="forward curves and proxy ATM vols")
    s.add_argument("symbols", nargs="*", default=["CL", "BZ", "HO", "RB", "NG"])
    s.set_defaults(fn=_snapshot)
    sub.add_parser("monitor", help="spreads and statistical flags").set_defaults(fn=_monitor)
    a = sub.add_parser("analyze", help="AI analysis of a free-text trade idea")
    a.add_argument("trade", help='e.g. "buy CL Mar 80/85 call spread, sell the 70 put"')
    a.add_argument("-q", "--question", default=None)
    a.add_argument("-l", "--language", default="English")
    a.set_defaults(fn=_analyze)
    d = sub.add_parser("desk", help="run the analyst agents and save their briefs (cron / Azure job friendly)")
    d.add_argument("--mode", choices=["flash", "full"], default="full")
    d.add_argument("--agents", nargs="*", help="subset for the full desk: vol curve products macro")
    d.add_argument("-l", "--language", default="Français")
    d.set_defaults(fn=_desk)
    sub.add_parser("mcp", help="run the MCP server on stdio").set_defaults(fn=_mcp)
    u = sub.add_parser("ui", help="trading UI: API + web front end")
    u.add_argument("--host", default="127.0.0.1", help="bind address (default: this machine only)")
    u.add_argument("--port", type=int, default=8600)
    u.add_argument("--no-browser", action="store_true")
    u.set_defaults(fn=_ui)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)
    args.fn(args)


if __name__ == "__main__":
    main()
