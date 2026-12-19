from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path


def make() -> ArgumentParser:
    parser = ArgumentParser(prog="foo")
    parser.add_argument("--inside", default=f"{Path.cwd()}/file", help="inside path")
    parser.add_argument("--sibling", default=f"{Path.cwd()}2/file", help="sibling path")
    return parser
