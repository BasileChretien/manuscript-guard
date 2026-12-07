"""`python -m manuscript_guard`: the command, where its script is not on PATH.

A virtual environment that is not activated, or an interpreter named by its path, has the
package and not `manuscript-guard` on PATH. The guard that holds a submission knows this
name as it knows the others (`_TOOL` in hooks.py).
"""

import sys

from manuscript_guard.cli import main

if __name__ == "__main__":
    sys.exit(main())
