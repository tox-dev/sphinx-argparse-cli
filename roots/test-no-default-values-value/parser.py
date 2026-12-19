from __future__ import annotations

from argparse import ArgumentParser


def make() -> ArgumentParser:
    parser = ArgumentParser(prog="foo")
    parser.add_argument("--x", default=1, help="x arg")
    return parser
