import json
import hashlib
from scripts.build_dashboard import load_runs, summarize
from scripts.rebuild_report import REPORT, SPLITS


def test_published_snapshot():
    used = set()
    for split, (count, fingerprint) in SPLITS.items():
        summary = json.loads((REPORT / f"{split}-summary.json").read_text())
        assert summary["n"] == count
        ids = None
        for key, variant in [("first", "direct"), ("second", "rubric")]:
            path = REPORT / f"{split}-{variant}.jsonl"
            assert summary["files"][path.name] == hashlib.sha256(path.read_bytes()).hexdigest()
            for line in path.read_text().splitlines():
                assert set(json.loads(line)).isdisjoint({"claim", "evidence", "text", "api_key", "prompt"})
            rows, = load_runs([path])
            assert len(rows) == count
            assert all(r["data_sha256"] == fingerprint and r["status"] == "ok" for r in rows)
            if ids is None:
                ids = {r["id"] for r in rows}
            assert ids == {r["id"] for r in rows}
            result = summarize(rows)
            for field in ("f1", "correct", "matrix", "p95", "joint", "errors"):
                assert result[field] == summary[key][field]
        assert not used.intersection(ids)
        used.update(ids)
