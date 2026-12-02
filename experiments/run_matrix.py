"""Run the M5 matrix: ``python experiments/run_matrix.py [--workers N] [--slices a,b]``.

Shim over ``python -m spothedge sim matrix``; the runner itself is
``src/spothedge/simulate/matrix.py`` and the matrix is
``experiments/configs/primary.yaml``. Re-running resumes where it stopped.
"""

import sys

from spothedge.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["sim", "matrix", *sys.argv[1:]]))
