"""Re-record the compute_selection golden snapshots (only for an intentional behavior change).

Usage:  python -m tests.golden.record
"""

from __future__ import annotations

import json

from aqcore.selection import compute_selection
from tests.golden.cases import CASES, golden_path, serialize
from tests.synthetic import build_synthetic_pipeline_data


def main() -> None:
    data = build_synthetic_pipeline_data()
    for case, params in CASES.items():
        path = golden_path(case)
        path.write_text(json.dumps(serialize(compute_selection(data, params)), indent=1, sort_keys=True) + "\n")
        print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
