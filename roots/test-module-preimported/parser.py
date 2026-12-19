from __future__ import annotations

from argparse import ArgumentParser

import counter

counter.count += 1


def make() -> ArgumentParser:
    return ArgumentParser(prog=f"foo{counter.count}")
