"""Rebuild both summaries and offline dashboard using only redacted, frozen telemetry."""
import hashlib
import json
from pathlib import Path
from scripts.build_dashboard import build, load_runs
from scripts.compare_runs import compare

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/scifact-v1"
SPLITS = {
    "test": (100, "0910963a9dc2443d8566fc77efe0ece0046fc378009d11c83f12367e353bee2d"),
    "dev": (30, "d02ac6f5b45002ea1b5419e730f9d05e21943cdd6f3e034e38b57f82f7e161f1"),
}


def rebuild(folder=REPORT):
    files = []
    out = {}
    for split, (expected, fingerprint) in SPLITS.items():
        paths = [folder / f"{split}-{variant}.jsonl" for variant in ("direct","rubric")]
        runs = load_runs(paths)
        if len(runs) != 2:
            raise ValueError("Expected one run per file")
        for rows, variant in zip(runs, ("direct", "rubric")):
            if len(rows) != expected or any(r["data_sha256"] != fingerprint
                    or r["prompt_variant"] != variant for r in rows):
                raise ValueError("Unexpected dataset, length or prompt")
        report = compare(*runs)
        report["files"] = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        out[split] = report
        files.extend(paths)
    for split, report in out.items():
        (folder / f"{split}-summary.json").write_bytes((json.dumps(report, indent=2)+"\n").encode())
    build(files, folder / "dashboard.html")
    return out


if __name__ == "__main__":
    for split, report in rebuild().items():
        print(split, report["n"], "macro F1", report["first"]["f1"], report["second"]["f1"])
