import json
from pathlib import Path

from scripts.lab_tracking import eligible, trace_row
from scripts.scifact_lab import split


def test_split_excludes_held_out_documents_and_claims():
    docs = {str(i): dict(title="title", abstract=["body"]) for i in range(4)}
    rows = [dict(id=i, claim=str(i), cited_doc_ids=[i], evidence={}) for i in range(4)]
    rows[0]["claim"] = "3"
    rows[1]["cited_doc_ids"] = [3]
    train, test = split(docs, [rows[:3], rows[3:]])
    assert [r["claim"] for r in train] == ["2"]
    assert len(test) == 1


def test_gates_and_counts():
    lab = json.loads(Path("reports/scifact-v1/lab.json").read_text())
    for key in ("head", "lora"):
        assert sum(map(sum, lab[key]["matrix"])) == lab["dev"]
        assert not eligible(lab[key])
    assert eligible(dict(matrix=[[1,0,0],[0,1,0],[0,0,1]]))


def test_telemetry_has_no_raw_content():
    row = json.loads(Path("reports/scifact-v1/test-direct.jsonl").read_text().splitlines()[0])
    start, end, attrs = trace_row(row)
    assert abs((end - start) / 1e6 - row["latency_ms"]) < .001
    assert set(attrs) == {"replay", "variant", "tokens.in", "tokens.out", "correct", "exact_citations"}


def test_gate_rejects_flat_joint_accuracy():
    from scripts.candidate_gate import blockers
    report = json.loads(Path("reports/scifact-v1/test-summary.json").read_text())
    assert "no clear improvement in joint accuracy" in blockers(report)
    report["joint_paired_95_ci"] = [.01, .03]
    assert blockers(report) == []
    report["second"]["matrix"][0][0] = 0
    assert blockers(report)
