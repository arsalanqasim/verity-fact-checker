import json
import pytest
from scripts import benchmark_live as live
from scripts.compare_runs import compare


def test_llama_cpp(monkeypatch):
    import http.client
    class Connection:
        def __init__(self, host, port, timeout):
            assert host == "127.0.0.1" and port == 18763
        def request(self, method, path, data, headers):
            body = json.loads(data)
            assert body["response_format"]["json_schema"]["schema"] == live.SCHEMA
            assert body["messages"][0]["content"] == "abc"
        def getresponse(self):
            return self
        status = 200
        def read(self):
            return json.dumps(dict(model="local", usage=dict(prompt_tokens=3, completion_tokens=4),
                                   choices=[dict(message=dict(content="{}"))]))
        def close(self):
            pass
    monkeypatch.setattr(http.client, "HTTPConnection", Connection)
    assert live.llama_cpp("local", 100)("abc") == ("{}", 3, 4, None, "local")
    with pytest.raises(ValueError):
        live.llama_cpp("other", 100)("abc")


def test_paired():
    rows = [dict(id=str(i), label=x, prediction=x, provider="llama.cpp", model="m", status="ok",
                 data_sha256="v", supporting_ids=[], citations=[], evidence_ids=[], cost_usd=None,
                 input_tokens=1, output_tokens=1, latency_ms=1) for i, x in enumerate(live.LABELS)]
    worse = [dict(rows[0], prediction="False"), *rows[1:]]
    result = compare(worse, rows[::-1], 100)
    assert result["fixes"] == 1 and result["regressions"] == 0
    assert result["second"]["f1"] == 1
    assert result["macro_f1_change"] > 0
    with pytest.raises(ValueError):
        compare(rows, worse[:-1])
    with pytest.raises(ValueError):
        compare(rows, [dict(r, data_sha256="new") for r in rows])


def test_joint_pairing_and_pricing():
    row = dict(id="1", label="Unverifiable", prediction="Unverifiable", provider="gemini",
               model="m", status="ok", data_sha256="v", supporting_ids=[], citations=[],
               evidence_ids=["a"], cost_usd=0.1, input_tokens=1, output_tokens=1, latency_ms=1)
    wrong = dict(row, citations=["a"])
    result = compare([wrong], [row], 50)
    assert result["joint_paired_95_ci"] == [1, 1]
    assert result["joint_fixes"] == 1
    assert result["first"]["usd_per_joint"] is None
    assert result["second"]["usd_per_joint"] == 0.1
    result = compare([row, dict(wrong, id="2")], [dict(row, cost_usd=None), dict(wrong, id="2")], 50)
    assert result["first"]["usd_per_correct"] == 0.1
    assert result["first"]["usd_per_joint"] == 0.2
    assert result["second"]["usd_per_correct"] is None
    assert result["second"]["usd_per_joint"] is None
    with pytest.raises(ValueError):
        compare([row], [row], 0)
