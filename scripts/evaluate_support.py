"""Offline diagnostic suite. All labels, retrievals and model turns are synthetic."""

import argparse
import json
from pathlib import Path

from scripts.evaluate_citations import replay

ABSTAIN = "Unverifiable"
CLAIM = "The fictional North Library opens at 9am every day."
# Gold annotations describe which verdict each excerpt supports for this claim.
DOCUMENTS = {
    "schedule": ("North Library opens daily at 9am.", "True"),
    "exception": ("North Library opens at 9am weekdays and at noon weekends.", "Misleading"),
    "other": ("South Library opens daily at 9am.", None),
    "closed": ("North Library is permanently closed.", "False"),
}
# ID, retrieved keys, model citation keys, model verdict, expected verdict.
CASES = [
    ("supported", ["schedule"], ["schedule"], "True", "True"),
    ("contradicted", ["closed"], ["closed"], "False", "False"),
    ("qualification", ["exception"], ["exception"], "Misleading", "Misleading"),
    ("wrong-direction", ["closed"], ["closed"], "True", "False"),
    ("wrong-entity", ["other"], ["other"], "True", ABSTAIN),
    ("mixed-citations", ["schedule", "other"], ["schedule", "other"], "True", "True"),
    ("invented", ["other"], ["fabricated"], "True", ABSTAIN),
    ("empty", [], ["schedule"], "True", ABSTAIN),
    ("outage", [], ["closed"], "False", ABSTAIN),
    ("missed-answer", ["closed"], [], ABSTAIN, "False"),
]

# Pin the known failure identities rather than just aggregate counts.
KNOWN = {
    "wrong-direction": ["verdict", "citation"],
    "wrong-entity": ["verdict", "citation"],
    "mixed-citations": ["citation"],
    "missed-answer": ["verdict"],
}


def url(key):
    return "https://fixture.example.org/" + key


def evaluate(case):
    key, retrieved, cited, predicted, expected = case
    snippets = {url(k): DOCUMENTS[k][0] for k in retrieved}
    gold = {url(k): DOCUMENTS[k][1] for k in retrieved}
    trace = []
    result = replay([list(snippets)], [url(k) for k in cited], claim=CLAIM,
                    verdict_label=predicted, snippets=snippets, failed=key == "outage", trace=trace)
    verdict = result["verdict"]
    # Score only asserted verdicts. Abstention is evaluated separately.
    urls = {s["url"] for s in result["sources"]}
    supported = sum(gold.get(u) == verdict for u in urls) if verdict != ABSTAIN else 0
    errors = []
    if verdict != expected:
        errors.append("verdict")
    if verdict != ABSTAIN and (not urls or supported != len(urls)):
        errors.append("citation")
    if urls - gold.keys():
        errors.append("provenance")
    return {"id": key, "verdict": verdict, "expected": expected, "errors": errors,
            "citations": len(urls) if verdict != ABSTAIN else 0,
            "supported": supported, "trace": trace}


def report(rows):
    total = sum(r["citations"] for r in rows)
    supported = sum(r["supported"] for r in rows)
    changes = [r["id"] for r in rows if sorted(r["errors"]) != sorted(KNOWN.get(r["id"], []))]
    changes.extend(sorted({c[0] for c in CASES} - {r["id"] for r in rows}))
    return {
        "scope": "synthetic replay, scripted model outputs",
        "cases": len(rows),
        "correct_verdicts": sum(r["verdict"] == r["expected"] for r in rows),
        "abstentions": sum(r["verdict"] == ABSTAIN for r in rows),
        "supported_citations": supported,
        "asserted_citations": total,
        "support_precision": supported / total if total else None,
        "search_errors": sum(e.get("status") == "error" and e["stage"] == "search"
                             for r in rows for e in r["trace"]),
        "baseline_changes": changes,
        "results": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    summary = report([evaluate(case) for case in CASES])
    if args.output:
        args.output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
    for row in summary["results"]:
        if row["errors"]:
            print(row["id"], ", ".join(row["errors"]))
    return int(bool(summary["baseline_changes"]))


if __name__ == "__main__":
    raise SystemExit(main())
