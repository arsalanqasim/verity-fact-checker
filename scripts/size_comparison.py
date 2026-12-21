"""Rebuild a failure-inclusive comparison on the original rubric holdout."""
import json
from pathlib import Path

from scripts.build_dashboard import load_runs, summarize
from scripts.rebuild_report import REPORT, SPLITS


def compare_sizes(folder=REPORT):
    runs = load_runs([folder / "test-small.jsonl", folder / "test-rubric.jsonl"])
    if len(runs) != 2:
        raise ValueError("Expected one run per model")
    expected, fingerprint = SPLITS["test"]
    first = {r["id"]: r for r in runs[0]}
    results = {}
    for rows in runs:
        model = rows[0]["model"]
        if model in results or len(rows) != expected or {r["id"] for r in rows} != set(first):
            raise ValueError("Expected distinct models on identical cases")
        for row in rows:
            other = first[row["id"]]
            if (row["data_sha256"] != fingerprint or row["prompt_variant"] != "rubric"
                    or not row["prompt_sha256"] or any(row[k] != other[k] for k in
                       ("prompt_sha256", "label", "supporting_ids", "evidence_ids"))):
                raise ValueError("Unmatched rubric inputs")
        stats = summarize(rows)
        results[model] = {k: stats[k] for k in ("correct", "joint", "errors")}
        results[model]["attempts"] = len(rows)
    return results


if __name__ == "__main__":
    print(json.dumps(compare_sizes(), indent=2))
    (REPORT / "size-comparison.json").write_text(
        json.dumps(compare_sizes(), indent=2) + "\n", encoding="utf8")
