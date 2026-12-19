import json

import pytest

from scripts.build_dashboard import build, load_runs, summarize


def test_portable_report(tmp_path):
    path = tmp_path / "bench.jsonl"
    base = dict(model="</script><img>", provider="local", label="True", prediction="True",
                status="ok", claim="PRIVATE", latency_ms=2, citations=["1", "1"],
                supporting_ids=["1"], evidence_ids=["1"])
    rows = [dict(base, id=1, cost_usd=0.1),
            dict(base, id=2, label="False", latency_ms=8, citations=["2"]),
            dict(base, id=3, status="error", prediction=None, latency_ms=100)]
    path.write_text("\n".join(map(json.dumps, rows)))
    s = summarize(load_runs([path])[0])
    assert s["f1"] == pytest.approx(2 / 9)
    assert (s["p50"], s["p95"], s["errors"]) == (2, 8, 1)
    assert (s["hits"], s["cited"]) == (1, 2)
    assert (s["cost"], s["priced"]) == (.1, 1)
    report = tmp_path / "out.html"
    build([path, path], report)
    output = report.read_text(encoding="utf-8")
    assert output.count("</script>") == 1
    assert "PRIVATE" not in output
    assert "Unknown" in output
    assert len(load_runs([path, path])) == 2


def test_unknown_cost_and_failures(tmp_path):
    path = tmp_path / "bench.jsonl"
    line = json.dumps(dict(id="a", model="demo", label="False", status="error"))
    path.write_text(line)
    s = summarize(load_runs([path])[0])
    assert s["cost"] is s["p95"] is s["f1"] is None
    path.write_text(line + "\n" + line)
    with pytest.raises(ValueError, match="duplicate"):
        load_runs([path])


def test_prompt_variants_and_joint_scoring(tmp_path):
    path = tmp_path / "qwen-test.jsonl"
    base = dict(model="Qwen", provider="llama.cpp", label="True", prediction="True",
                status="ok", citations=["a"], supporting_ids=["a"], evidence_ids=["a"])
    rows = [dict(base, id=1), dict(base, id=2, prediction="False"),
            dict(base, id=3, label="Unverifiable", prediction="Unverifiable",
                 citations=[], supporting_ids=[]), dict(base, id=4, citations=[])]
    path.write_text("\n".join(json.dumps(dict(r, prompt_variant=variant))
                              for variant in ["rubric", "direct"] for r in rows))
    runs = load_runs([path])
    assert len(runs) == 2
    s = summarize(runs[0])
    assert s["local"] and s["joint"] == 2 and s["correct"] == 3
    assert s["rows"][0]["split"] == "test"
    assert s["rows"][0]["prompt_variant"] == "rubric"
    html = tmp_path / "out.html"
    build([path], html)
    text = html.read_text(encoding="utf-8")
    assert "No API fee" in text
    assert "What-if API pricing" in text
