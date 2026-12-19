import pytest

from scripts.audit_scifact import ROOT, audit, features, scan, verify


def test_lexical_screen():
    base = features("A small blue folder")
    assert scan([(base, features("A small BLUE folder!"))])["flagged"] == 1
    assert scan([(base, features("A small blue folder opens"))])["flagged"] == 1
    assert scan([(base, features("Winter snowfall on rooftops"))])["flagged"] == 0


def test_reject_incorrect_annotation():
    row = {"claim": "A", "id": "C", "evidence": [{"id": "1", "text": "B\nC"}],
           "label": "True", "supporting_ids": ["1"]}
    raw = {"C": {"claim": "A", "cited_doc_ids": [1], "evidence": {"1": [{"label": "CONTRADICT"}]}}}
    docs = {"1": {"title": "B", "abstract": ["C"]}}
    with pytest.raises(ValueError, match="Gold label"):
        verify(row, raw, docs)
    row["label"] = "False"
    verify(row, raw, docs)


@pytest.mark.skipif(not all((ROOT / file).exists() for file in (
    ".cache/scifact.tar.gz", "data/eval/dev.jsonl", "data/eval/test.jsonl"
)), reason="Requires locally generated SciFact data")
def test_independent_source_audit():
    result = audit()
    assert result["verified"] == 130
    assert result["cross_claim"]["pairs"] == 3000
    for section in ("cross_claim", "cross_title", "within_dev", "within_test"):
        assert result[section]["flagged"] == 0
