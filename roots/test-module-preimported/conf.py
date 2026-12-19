from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).parent))
extensions: Final[list[str]] = ["sphinx_argparse_cli"]
nitpicky: Final[bool] = True

# conf.py importing the parser module first is the case under test; drop any copy an earlier
# test left behind so the execution count starts from this import
sys.modules.pop("parser", None)
sys.modules.pop("counter", None)
importlib.import_module("parser")
