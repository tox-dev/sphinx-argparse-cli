from __future__ import annotations

from argparse import ArgumentParser


def make() -> ArgumentParser:
    parser = ArgumentParser(prog="tool", add_help=False)
    parser.add_argument("target", help="target")
    sub = parser.add_subparsers()
    sub.add_parser("run", help="run %(prog)s", add_help=False)
    sub.add_parser("stop", help="stop at 50%%", add_help=False)
    sub.add_parser("show", help="show", description="%(prog)s shows", add_help=False)
    sub.add_parser("lit", help="see %%(prog)s, 100%%", add_help=False)
    return parser
