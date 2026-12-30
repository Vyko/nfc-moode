#!/usr/bin/env python3
"""Fake soloist executable. The daemon state lives in <data dir>/model.json."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from soloist_model import SoloistModel


def main() -> int:
    if sys.argv[1:3] != ["ctl", "-D"]:
        return 1
    state = Path(sys.argv[3]) / "model.json"
    if not state.exists():
        print("connection failed", file=sys.stderr)
        return 2
    model = SoloistModel.from_json(state.read_text())
    code, out, err = model.ctl(time.time(), *sys.argv[4:])
    state.write_text(model.to_json())
    print(out)
    print(err, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
