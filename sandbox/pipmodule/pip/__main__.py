"""``python -m pip`` inside the sandbox: route to the shim (never the real pip)."""

import sys

from slopbench.interfaces.shim import main

sys.exit(main(["pip", *sys.argv[1:]]))
