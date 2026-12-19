import json
from unittest.mock import Mock
from types import SimpleNamespace

import pytest
from scripts import benchmark_live as live


@pytest.fixture
def cases(tmp_path):
    data = tmp_path / "in.jsonl"
    rows = [dict(id=str(i), claim="Claim", evidence=[{"id": "e", "text": "Text"}],
                 label="False", supporting_ids=["e"]) for i in range(3)]
    data.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return live.parser().parse_args(["--model", "unit", "--provider", "gemini", "--data",
        str(data), "--output", str(tmp_path / "out.jsonl"),
        "--input-rate", "1", "--output-rate", "2", "--budget", "0.1"])


def fake(text):
    assert "supporting_ids" not in text and '"label"' not in text
    return '{"verdict":"False","citations":["e"]}', 100, 40, 10, "v1"


def test_resume(cases, monkeypatch):
    monkeypatch.setattr(live, "gemini", lambda *_: fake)
    cases.limit = 1
    assert live.run(cases) == 0
    with pytest.raises(ValueError, match="exists"):
        live.run(cases)
    cases.resume = True
    cases.limit = None
    assert live.run(cases) == 0
    assert live.run(cases) == 0
    records = [json.loads(line) for line in cases.output.read_text().splitlines()]
    assert [r["id"] for r in records] == ["0", "1", "2"]
    assert all(r["cost_usd"] == pytest.approx(.00018) and r["thinking_tokens"] == 10 for r in records)
    cases.data.write_text(cases.data.read_text() + "\n")
    with pytest.raises(ValueError, match="mismatch"):
        live.run(cases)


def test_budget(cases, monkeypatch):
    client = Mock()
    monkeypatch.setattr(live, "gemini", client)
    cases.budget = .00001
    assert live.run(cases) == 2
    client.assert_not_called()
    cases.budget = float("nan")
    with pytest.raises(ValueError):
        live.run(cases)


def test_redacted_failure(cases, monkeypatch):
    error = TimeoutError("PRIVATE DATA")
    error.code = 429
    call = Mock(side_effect=error)
    monkeypatch.setattr(live, "gemini", lambda *_: call)
    assert live.run(cases) == 1
    assert call.call_count == 1
    text = cases.output.read_text()
    assert "PRIVATE" not in text and json.loads(text)["error"] == "http_429"
    cases.resume = True
    with pytest.raises(ValueError, match="Unknown previous cost"):
        live.run(cases)


def test_invalid_answer_billed(cases, monkeypatch):
    monkeypatch.setattr(live, "gemini", lambda *_: lambda _: ("bad", 50, 100, 41, None))
    assert live.run(cases) == 1
    row = json.loads(cases.output.read_text())
    assert row["cost_usd"] == pytest.approx(.00025) and row["error"] == "invalid_output"


def test_ollama_local(cases, monkeypatch):
    cases.provider = "ollama"
    cases.input_rate = cases.output_rate = cases.budget = None
    cases.limit = 1
    conn = Mock()
    response = conn.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = json.dumps({"message": {"content":
        '{"verdict":"True","citations":["secret"]}'}, "eval_count": 20, "prompt_eval_count": 100})
    monkeypatch.setattr("http.client.HTTPConnection", conn)
    assert live.run(cases) == 0
    conn.assert_called_once_with("127.0.0.1", 11434, timeout=180)
    row = json.loads(cases.output.read_text())
    assert row["cost_usd"] is None and row["citations"] == ["__invalid__"]


def test_gemini_accounting(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    client = Mock()
    monkeypatch.setattr("google.genai.Client", client)
    client.return_value.models.generate_content.return_value = SimpleNamespace(
        text="{}", usage_metadata=SimpleNamespace(prompt_token_count=50, candidates_token_count=6,
                                                 thoughts_token_count=20, total_token_count=76))
    assert live.gemini("unit", 128)("test") == ("{}", 50, 26, 20, None)
