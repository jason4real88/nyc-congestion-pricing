"""Command line: nyccp zones | income | aggregate | db | analyze | ask | evaluate-ask"""
from __future__ import annotations

import argparse


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="nyccp")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("zones", help="classify taxi zones as CBD / boundary / outside")
    sub.add_parser("income", help="ACS income and car ownership per taxi zone")
    a = sub.add_parser("aggregate", help="download and aggregate TLC trips month by month")
    a.add_argument("--services", nargs="+", default=None)
    a.add_argument("--first", default=None)
    a.add_argument("--last", default=None)
    sub.add_parser("db", help="build the DuckDB file with views over the aggregates")
    an = sub.add_parser("analyze", help="run every analysis and write results/")
    an.add_argument("--income-only", action="store_true",
                    help="re-run only the parts that use neighbourhood income (after `nyccp income`)")
    q = sub.add_parser("ask", help="ask a question about the data in plain English")
    q.add_argument("question")
    ev = sub.add_parser("evaluate-ask", help="score the question-answering assistant on the gold set")
    ev.add_argument("--model", default=None, help="Claude model id (default: NYCCP_MODEL or claude-opus-5-5)")
    ev.add_argument("--effort", default="medium", choices=["low", "medium", "high", "max"])
    ev.add_argument("--rescore", action="store_true", help="re-grade the saved run; no API calls")
    args = ap.parse_args(argv)

    if args.cmd == "zones":
        from .zones import build
        build()
    elif args.cmd == "income":
        from .acs import build
        build()
    elif args.cmd == "aggregate":
        from . import aggregate, config, tlc
        months = tlc.months(args.first or config.FIRST_MONTH, args.last or config.LAST_MONTH)
        aggregate.run(services=args.services or config.SERVICES, months=months)
    elif args.cmd == "db":
        from .db import build
        build()
    elif args.cmd == "analyze":
        from .analysis import run_all, run_income_only
        run_income_only() if args.income_only else run_all()
    elif args.cmd == "ask":
        from .ask import answer
        r = answer(args.question)
        print(r["sql"], "\n", r["result"], sep="")
    elif args.cmd == "evaluate-ask":
        from .ask import DEFAULT_MODEL
        from .ask_eval import rescore, run
        model = args.model or DEFAULT_MODEL
        rescore(model) if args.rescore else run(model=model, effort=args.effort)


if __name__ == "__main__":
    main()
