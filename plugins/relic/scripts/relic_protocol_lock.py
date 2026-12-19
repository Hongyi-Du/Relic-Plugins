"""Lock or unlock an organization's protocols, as the person, from a terminal.

  python -X utf8 relic_protocol_lock.py status                       # every organization: locked or not, and by whom
  python -X utf8 relic_protocol_lock.py status --org <id or name>
  python -X utf8 relic_protocol_lock.py lock --org <id or name> [--inherit] [--reason "why"]
  python -X utf8 relic_protocol_lock.py unlock --org <id or name>

While an organization's protocols are locked, its members neither propose (new protocols, revisions, retirements) nor
vote, and no organization above issues protocols into it. The protocols in effect keep binding and members still
record their use. --inherit also locks every organization below. The person can still retire and issue protocols
there (the Relic App). Run it in your own terminal: it acts as you, the person; a member's tools cannot unlock.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from relic_core.store import OrgError, Store  # noqa: E402


def describe(store, org):
    lock = store.protocol_lock(org)
    if not lock:
        return {"org": org["id"], "name": org["name"], "locked": False}
    return {"org": org["id"], "name": org["name"], "locked": True, "locked_at": lock.get("org"),
            "locked_at_name": lock.get("org_name"), "since": lock.get("at"), "inherit": bool(lock.get("inherit")),
            "reason": lock.get("reason") or ""}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("status", help="which organizations have their protocols locked")
    p.add_argument("--org", help="one organization, by id or exact name (default: every active one)")
    p = sub.add_parser("lock", help="lock an organization's protocols")
    p.add_argument("--org", required=True)
    p.add_argument("--inherit", action="store_true", help="also every organization below it")
    p.add_argument("--reason", default="", help="shown to the members with the lock")
    p = sub.add_parser("unlock", help="unlock an organization's protocols")
    p.add_argument("--org", required=True)
    parser.add_argument("--db", help=argparse.SUPPRESS)  # tests: a store of their own
    a = parser.parse_args(argv)
    store = Store(Path(a.db)) if a.db else Store()
    try:
        if a.command == "status":
            orgs = [store.find_org(a.org)] if a.org else [o for o in store.list_orgs() if o.get("status") == "active"]
            out = [describe(store, o) for o in orgs]
        else:
            org = store.find_org(a.org)
            store.lock_protocols_by_person(org["id"], a.command == "lock", getattr(a, "reason", ""),
                                           getattr(a, "inherit", False))
            out = [describe(store, store.get(org["id"]))]
            if a.command == "unlock" and out[0]["locked"]:
                out[0]["note"] = ("still locked by %s above it (set with --inherit); unlock that one"
                                  % out[0]["locked_at_name"])
    except OrgError as error:
        print("Relic: %s" % error, file=sys.stderr)
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
