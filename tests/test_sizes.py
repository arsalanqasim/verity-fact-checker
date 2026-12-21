import json
from scripts.size_comparison import compare_sizes, REPORT


def test_size_comparison_includes_invalid_answer():
    scores = compare_sizes()
    assert scores == json.loads((REPORT / "size-comparison.json").read_text())
    small, large = scores.values()
    assert small == dict(correct=35, joint=31, errors=1, attempts=100)
    assert large == dict(correct=49, joint=37, errors=0, attempts=100)


def test_dense_evidence():
    results = json.loads((REPORT / "dense.json").read_text())
    assert results["documents"] == 5183 and results["queries"] == 300
    scores = results["scores"]
    assert 0 <= scores["R@1"] <= scores["R@5"] <= scores["R@10"] <= 1
    assert 0 <= scores["nDCG@10"] <= 1
