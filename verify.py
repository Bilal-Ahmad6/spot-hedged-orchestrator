"""Reproducibility entry point: ``python verify.py [--full] [--update]``.

A thin shim over ``python -m spothedge verify`` so graders can run it from the
repository root without knowing the package layout. All logic lives in
``src/spothedge/verify.py``; see that module for what is checked.
"""

import sys

from spothedge.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["verify", *sys.argv[1:]]))
