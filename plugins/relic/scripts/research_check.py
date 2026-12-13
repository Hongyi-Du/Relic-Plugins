"""One verification run in the background (started by research op=verify through research_verify.start_next): check
a result's files with a trusted verifier and record the verdict (relic_core/research_verify.py run)."""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from relic_core import research_verify  # noqa: E402
from relic_core.store import Store  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--org", required=True)
    parser.add_argument("--check", required=True)
    a = parser.parse_args()
    if os.environ.get("RELIC_TEST"):  # started by a test run: only ever on a data root of its own
        home = os.environ.get("RELIC_HOME")
        if not home or Path(home).resolve() == (Path.home() / ".relic").resolve():
            return 2
    result = research_verify.run(Store(), a.org, a.check)
    print({k: result[k] for k in ("check", "verdict", "level")}, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
