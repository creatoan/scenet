"""Refuse to test with a Python other than the one the CI job promises."""

import argparse
import platform
from pathlib import Path


def main() -> None:
    """Compare the active interpreter with the job's expected version."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", nargs="?", help="expected version (default: .python-version)")
    args = parser.parse_args()
    expected = args.version or Path(".python-version").read_text(encoding="utf-8").strip()
    running = platform.python_version_tuple()
    if ".".join(running[: len(expected.split("."))]) != expected:
        raise SystemExit(f"Expected Python {expected}, running Python {'.'.join(running)}")
    print(f"Running Python {'.'.join(running)} (expected {expected})")


if __name__ == "__main__":
    main()
