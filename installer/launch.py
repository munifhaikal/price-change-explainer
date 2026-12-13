"""Entry point for the packaged program (PyInstaller needs a plain script, not a package module)."""
import sys

from src.app import main

if __name__ == "__main__":
    sys.exit(main())
