"""PyInstaller entry point (absolute imports, since a frozen script has no parent package)."""

import sys

from arknights_recruit.cli import main

if __name__ == "__main__":
    sys.exit(main())
