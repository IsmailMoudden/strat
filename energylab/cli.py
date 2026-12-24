"""Command line: energylab refresh | snapshot | monitor | analyze | mcp."""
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
    sub.add_parser("mcp", help="run the MCP server on stdio").set_defaults(fn=_mcp)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)
    args.fn(args)


if __name__ == "__main__":
    main()
