"""A research seat's runner in the background (started by research op=run): call after call for one member of one
project, from the project's memory, guarded by the budget and the pauses, until the work needs a person, the budget
ends, it is stopped or it made max_calls calls (relic_core/research_calls.py run)."""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from relic_core import research_calls  # noqa: E402
from relic_core.store import Store  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--org", required=True)
    parser.add_argument("--project", default="main")
    parser.add_argument("--member", required=True)
    parser.add_argument("--mode", choices=("continuous", "once"), default="continuous")
    parser.add_argument("--max-calls", type=int, default=0)
    parser.add_argument("--claim", default=None)  # the slot op=run reserved for this runner
    a = parser.parse_args()
    if os.environ.get("RELIC_TEST"):  # started by a test run: only ever on a data root of its own
        home = os.environ.get("RELIC_HOME")
        if not home or Path(home).resolve() == (Path.home() / ".relic").resolve():
            return 2
    result = research_calls.run(Store(), a.org, a.project, a.member, a.mode, a.max_calls or None, claim=a.claim)
    print(result, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
