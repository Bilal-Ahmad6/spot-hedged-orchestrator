"""Report entry point: ``python report.py [--runs DIR] [--out DIR]``.

Thin shim over ``python -m spothedge report build``. It reads the matrix results
(``experiments/runs/m5/results.jsonl``) and writes ``report/summary.md``,
``report/summary.json`` and ``report/figures/``. Logic: ``src/spothedge/report.py``.
"""

import sys

from spothedge.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["report", "build", *sys.argv[1:]]))
