"""Команды: serve, analyze, demo."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from voxa.pipeline import analyze_file, analyze_samples
from voxa.server import serve
from voxa.synth import scenario_phrase
from voxa.util import SR


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="voxa", description="Интеллектуальный анализатор вокала")
    sub = parser.add_subparsers(dest="command", required=True)

    server = sub.add_parser("serve", help="локальный экран разбора")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=8765)

    analyze = sub.add_parser("analyze", help="разобрать файл и записать JSON")
    analyze.add_argument("path")
    analyze.add_argument("--profile", default="pop")
    analyze.add_argument("--tonic", default="")
    analyze.add_argument("--mode", default="", choices=["", "major", "minor"])
    analyze.add_argument("--separation", default="auto", choices=["auto", "on", "off"])
    analyze.add_argument("--out", default="")

    sub.add_parser("demo", help="разобрать синтетическую фразу из спецификации")

    args = parser.parse_args(argv)
    if args.command == "serve":
        serve(args.host, args.port)
        return
    if args.command == "demo":
        doc = analyze_samples(scenario_phrase(), SR, name="scenario.wav", profile="pop", separation="off")
    else:
        user_key = {"tonic": args.tonic, "mode": args.mode} if args.tonic and args.mode else None
        doc = analyze_file(args.path, profile=args.profile, user_key=user_key, separation=args.separation)
    doc.pop("_vocal", None)
    text = json.dumps(doc, ensure_ascii=False, indent=2)
    if args.command == "analyze" and args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(args.out)
    else:
        print(text)


if __name__ == "__main__":
    main()
