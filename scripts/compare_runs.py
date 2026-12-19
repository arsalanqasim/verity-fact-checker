"""Compare two complete runs on identical claims with a paired bootstrap."""
import argparse
import json
import math
import random
from pathlib import Path
from scripts.build_dashboard import LABELS, load_runs, summarize


def macro(matrix):
    scores = []
    for i in range(3):
        denom = sum(matrix[i]) + sum(row[i] for row in matrix)
        scores.append(2 * matrix[i][i] / denom if denom else 0)
    return sum(scores) / 3


def compare(left, right, n=5000):
    def index(rows):
        out = {row["id"]: row for row in rows}
        if not out or len(out) != len(rows) or any(row["status"] != "ok" for row in rows):
            raise ValueError("Require successful unique rows")
        return out
    a, b = index(left), index(right)
    if set(a) != set(b):
        raise ValueError("Unpaired cases")
    tuples = []
    for key in sorted(a):
        x, y = a[key], b[key]
        if not x["data_sha256"] or any(x[k] != y[k] for k in
                ("data_sha256", "label", "supporting_ids", "evidence_ids")):
            raise ValueError("Data or label mismatch")
        tuples.append(tuple(LABELS.index(v) for v in (x["label"], x["prediction"], y["prediction"])))
    win = sum(y == b and y != a for y, a, b in tuples)
    loss = sum(y == a and y != b for y, a, b in tuples)
    rng = random.Random(42)
    deltas = []
    for _ in range(n):
        m1 = [[0]*3 for _ in range(3)]
        m2 = [[0]*3 for _ in range(3)]
        for y, p, q in rng.choices(tuples, k=len(tuples)):
            m1[y][p] += 1
            m2[y][q] += 1
        deltas.append(macro(m2) - macro(m1))
    deltas.sort()
    def one(rows):
        report = summarize(rows)
        del report["rows"]
        for field in ("input_tokens", "output_tokens"):
            report[field] = None if any(r[field] is None for r in rows) else sum(r[field] for r in rows)
        for field in ("model", "prompt_sha256", "prompt_variant", "provider"):
            report[field] = rows[0].get(field)
        return report
    a, b = one(left), one(right)
    return dict(n=len(tuples), labels=LABELS, data_sha256=left[0]["data_sha256"], first=a, second=b,
                fixes=win, regressions=loss, macro_f1_change=b["f1"]-a["f1"],
                paired_95_ci=[deltas[math.floor(.025*n)], deltas[math.ceil(.975*n)-1]],
                bootstrap_samples=n, seed=42)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs=2, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    left, right = load_runs(args.inputs)
    args.output.write_text(json.dumps(compare(left, right), indent=2)+"\n", encoding="utf-8")
