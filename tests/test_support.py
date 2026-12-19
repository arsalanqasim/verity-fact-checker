from types import SimpleNamespace

import pytest

from scripts.evaluate_support import CASES, evaluate, report
from src.pipeline.agent import _observed


def test_support_suite():
    rows = [evaluate(case) for case in CASES]
    summary = report(rows)
    assert summary["baseline_changes"] == []
    assert summary["cases"] == len({r["id"] for r in rows}) == 10
    assert summary["correct_verdicts"] == 7
    assert summary["supported_citations"] == 4
    assert summary["asserted_citations"] == 7
    assert summary["search_errors"] == 1
    by_id = {r["id"]: r for r in rows}
    assert by_id["mixed-citations"]["errors"] == ["citation"]
    assert by_id["wrong-direction"]["trace"][-1]["kept"] == 1
    assert by_id["outage"]["trace"][-1]["stage"] == "planning"
    assert "fixture.example.org" not in str([r["trace"] for r in rows])
    rows[0]["errors"] = ["citation"]
    assert report(rows)["baseline_changes"] == ["supported"]
    assert report([])["support_precision"] is None


def test_trace_tokens_and_failure_redaction():
    trace = []
    response = SimpleNamespace(usage_metadata=SimpleNamespace(total_token_count=37))
    assert _observed(trace, "planning", lambda: response) is response
    assert trace[0]["tokens"] == 37

    def fail():
        raise TimeoutError("private error")

    with pytest.raises(TimeoutError):
        _observed(trace, "search", fail)
    assert trace[-1]["status"] == "error"
    assert trace[-1]["elapsed_ms"] >= 0
    assert "private" not in str(trace)
