import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.pipeline import agent, usage_monitor as usage


def test_off_without_log(monkeypatch):
    monkeypatch.delenv("VERITY_USAGE_LOG", raising=False)
    writer = Mock()
    monkeypatch.setattr(usage, "write_run", writer)
    assert not agent.run_agent("")["success"]
    writer.assert_not_called()


@pytest.mark.parametrize("with_trace", [True, False])
def test_usage_and_redaction(tmp_path, monkeypatch, with_trace, capsys):
    log = tmp_path / "usage.jsonl"
    monkeypatch.setenv("VERITY_USAGE_LOG", str(log))
    trace = [{"claim": "secret"}] if with_trace else None

    def simulate(claim, strict, *, trace):
        use = SimpleNamespace(prompt_token_count=100, candidates_token_count=10,
                              thoughts_token_count=5, total_token_count=120)
        agent._observed(trace, "planning", lambda: SimpleNamespace(usage_metadata=use))
        agent._observed(trace, "search", lambda: "Search error: secret")
        trace.append({"stage": "synthesis", "status": "ok", "input_tokens": 100,
                      "output_tokens": 10, "prompt": "secret"})
        return {"success": True, "summary": "secret"}

    monkeypatch.setattr(agent, "_run_agent", simulate)
    assert agent.run_agent("secret", trace=trace)["success"]
    assert "secret" not in log.read_text()
    record = json.loads(log.read_text())
    assert record["cost_usd"] == pytest.approx((200*.25 + 30*1.50)/1e6)
    assert record["latency_ms"] >= 0
    if with_trace:
        assert trace[1]["tokens"] == 120 and len(trace) == 4
    assert usage.main([str(log), "--alert-usd", "0.000095"]) == 3
    assert json.loads(capsys.readouterr().out)["stages"]["search"]["errors"] == 1


def test_rolling_unpriced_failure(tmp_path, monkeypatch):
    path = tmp_path / "usage.jsonl"
    monkeypatch.setenv("VERITY_USAGE_LOG", str(path))

    def simulate(*args, trace):
        def fail():
            raise TimeoutError("sensitive detail")
        agent._observed(trace, "planning", fail)

    monkeypatch.setattr(agent, "_run_agent", simulate)
    with pytest.raises(TimeoutError):
        agent.run_agent("secret")
    assert "sensitive" not in path.read_text()
    summary = usage.summarize(path, 24)
    assert summary["unpriced_calls"] == summary["runs"] == summary["errors"] == 1
    assert summary["cost_usd"] is None
    assert usage.main([str(path)]) == 4
    later = datetime.now(timezone.utc) + timedelta(hours=25)
    assert usage.summarize(path, 24, now=later)["runs"] == 0


def test_bad_path_nonfatal(monkeypatch, tmp_path):
    monkeypatch.setenv("VERITY_USAGE_LOG", str(tmp_path))
    assert agent.run_agent("")["error"] == "Claim string was empty."


def test_no_double_count_or_guessed_rates():
    fields = usage.usage_fields(SimpleNamespace(prompt_token_count=30, candidates_token_count=12,
                                                thoughts_token_count=7, total_token_count=49))
    assert fields["output_tokens"] == 19
    assert usage.stage_event(dict(fields, stage="synthesis"), "another")["cost_usd"] is None
    assert usage.usage_fields(SimpleNamespace(total_token_count=19))["output_tokens"] is None
    assert usage.usage_fields(SimpleNamespace(candidates_token_count=12,
                                             thoughts_token_count=7))["output_tokens"] == 19
