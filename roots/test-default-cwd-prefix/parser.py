from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path


def make() -> ArgumentParser:
    parser = ArgumentParser(prog="foo")
    cwd = Path.cwd()
    parser.add_argument("--cwd", default=cwd, help="working directory")
    parser.add_argument("--native", default=cwd / "path", help="native path")
    parser.add_argument("--embedded", default=f"prefix{cwd}/file", help="embedded path")
    parser.add_argument("--inside", default=f"{cwd}/file", help="inside path")
    parser.add_argument("--sibling", default=f"{cwd}2/file", help="sibling path")
    return parser
