"""Compare one D1 ledger read with migrations in a publisher-verified commit."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def manifest(repo, commit, binding):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("expected a verified full commit")
    spec = json.loads(subprocess.check_output([
        "git", "--no-replace-objects", "-C", repo, "cat-file", "blob",
        commit + ":management/integration/deployment-spec.json",
    ], stderr=subprocess.DEVNULL))
    if spec["schema"] != 1 or {"kind": "d1", "binding": binding} not in spec["resources"]:
        raise ValueError("unrecognized D1 declaration")
    carried = {}
    for entry in spec["migrations"]:
        if entry["binding"] != binding:
            continue
        name = entry["name"]
        digest = hashlib.sha256(entry["sql"].encode("utf-8")).hexdigest()
        if not name or name in carried or digest != entry["sha256"]:
            raise ValueError("invalid migration declaration")
        carried[name] = digest
    if not carried:
        raise ValueError("empty migration declaration")
    return carried


def compare(args):
    target = manifest(args.repo, args.target, args.binding)
    [query] = json.loads(args.ledger.read_bytes())
    rows = query["results"]
    if query["success"] is not True or not isinstance(rows, list) or not rows:
        raise ValueError("missing ledger")
    applied = {}
    original = None
    for row in rows:
        name = row["name"]
        if (not isinstance(name, str) or not name or name in applied
                or type(row["ledger_total"]) is not int or row["ledger_total"] != len(rows)):
            raise ValueError("incomplete or ambiguous ledger")
        if "sha256" not in row and "state" not in row and {"id", "applied_at"} <= row.keys():
            if original is None:
                original = manifest(args.repo, args.untracked_source, args.binding)
            digest = original[name]
        else:
            digest = row["sha256"]
            if row["state"] != "applied" or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("uncertain migration")
        applied[name] = digest
    missing = sorted(applied.keys() - target.keys())
    pending = sorted(target.keys() - applied.keys())
    changed = sorted(k for k in applied.keys() & target.keys() if applied[k] != target[k])
    return dict(coverage="different" if missing or pending or changed else "equal",
                applied=len(applied), carried=len(target), absent_from_target=missing,
                unapplied=pending, changed=changed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo")
    parser.add_argument("target", help="verified signed target commit")
    parser.add_argument("binding")
    parser.add_argument("ledger", type=Path, help="Wrangler JSON for the complete ledger query")
    parser.add_argument("--untracked-source", help="verified commit establishing applied bytes for Wrangler rows")
    args = parser.parse_args()
    try:
        result = compare(args)
    except (ValueError, TypeError, AttributeError, KeyError, OSError, subprocess.CalledProcessError):
        result = dict(coverage="unknown")
    print(json.dumps(dict(target=args.target, binding=args.binding, **result)))
    return 0 if result["coverage"] == "equal" else 1


if __name__ == "__main__":
    sys.exit(main())
