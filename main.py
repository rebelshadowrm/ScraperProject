import os
from pathlib import Path


if __name__ == "__main__":
    # Anchor relative configuration and state before importing the CLI, whose
    # driver defaults also depend on the working directory.
    os.chdir(Path(__file__).resolve().parent)
    from ui.cli import run_cli
    raise SystemExit(run_cli())
