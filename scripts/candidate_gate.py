"""Conservative offline candidate gate. Never changes a deployment."""
import argparse
import json
from pathlib import Path


def blockers(summary):
    reasons = []
    if summary["n"] < 100:
        reasons.append("fewer than 100 paired claims")
    if summary["joint_paired_95_ci"][0] <= 0:
        reasons.append("no clear improvement in joint accuracy")
    if summary["paired_95_ci"][0] < 0:
        reasons.append("possible macro F1 regression")
    if any(row[i] == 0 for i, row in enumerate(summary["second"]["matrix"])):
        reasons.append("zero recall for at least one verdict")
    return reasons


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    result = blockers(json.loads(parser.parse_args().summary.read_text(encoding="utf8")))
    print(json.dumps({"eligible": not result, "blockers": result}))
    raise SystemExit(int(bool(result)))
