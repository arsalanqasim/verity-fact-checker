"""Run python scripts/evaluate_citations.py from the repository root.

This offline check measures URL filtering and abstention, not verdict accuracy.
The Gemini responses and search results are synthetic. The agent's search
formatting, tool loop, citation checks and abstention logic run unmodified.
"""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from google.genai import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.pipeline import agent


def scenarios():
    for index in range(10):
        report = f"https://data.example.org/report/{index}"
        facts = f"https://docs.example.org/facts?id={index}"
        batches = [[report], [facts]] if index % 2 else [[report, facts]]
        candidates = [
            report + "-extra",
            report,
            facts + "&ref=other",
            facts,
            f"https://invented.example.org/{index}",
        ]
        yield f"retrieval-{index}", batches, candidates

    for case in ("empty", "error", "no_tool"):
        urls = [f"https://invented.example.org/{case}/{i}" for i in range(3)]
        yield case, [] if case == "no_tool" else [[]], urls


def search_response(urls, failed):
    return {
        "success": not failed,
        "error": "simulated failure" if failed else None,
        "evidence": [
            {
                "source_url": url,
                "title": "Example",
                "snippet": "Fixture",
                "authority_score": 0.9,
                "authority_tier": 1,
            }
            for url in urls
        ],
    }


def replay(batches, candidates, *, claim, verdict_label, snippets, failed=False, trace=None):
    turns = []
    for index in range(len(batches)):
        call = types.FunctionCall(name="search_web_evidence", args={"query": f"sample {index}"})
        content = types.Content(role="model", parts=[types.Part(function_call=call)])
        turns.append(SimpleNamespace(candidates=[types.Candidate(content=content)], function_calls=[call]))

    stop = types.Content(role="model", parts=[types.Part.from_text(text="done")])
    turns.append(SimpleNamespace(candidates=[types.Candidate(content=stop)], function_calls=[]))
    # Deliberately offer invented citations even when no search returned evidence.
    # The agent should skip synthesis entirely in those cases.
    verdict = {
        "verdict": verdict_label,
        "confidence": 0.9,
        "summary": "Fixture",
        "sources": [{"title": "Candidate", "url": url, "tier": 1} for url in candidates],
    }
    turns.append(SimpleNamespace(text=json.dumps(verdict)))
    searches = [search_response(batch, failed) for batch in batches]
    for response in searches:
        for item in response["evidence"]:
            item["snippet"] = snippets.get(item["source_url"], "Fixture")
    with (
        patch.dict(os.environ, GEMINI_API_KEY="offline"),
        patch("google.genai.Client") as client,
        patch.object(agent, "verify_claim", side_effect=searches) as search,
    ):
        client.return_value.models.generate_content.side_effect = turns
        result = agent.run_agent(claim, trace=trace)
    if not result["success"] or search.call_count != len(batches):
        raise RuntimeError("Agent or retrieval failed unexpectedly")
    return result


def evaluate(case, batches, candidates):
    result = replay(batches, candidates, claim="Offline citation filtering fixture",
                    verdict_label="True", snippets={}, failed=case == "error")

    expected = [url for batch in batches for url in batch]
    if result["search_succeeded"] != bool(expected):
        raise AssertionError(f"{case}: incorrect search status")
    actual = [source["url"] for source in result["sources"]]
    if actual != expected:
        raise AssertionError(f"{case}: expected {expected}, received {actual}")
    if not expected and result["verdict"] != "Unverifiable":
        raise AssertionError(f"{case}: missing abstention")
    return len(actual), len(candidates) - len(actual)


def main():
    kept = blocked = abstentions = 0
    for case, batches, candidates in scenarios():
        retained, excluded = evaluate(case, batches, candidates)
        kept += retained
        if retained:
            blocked += excluded
        else:
            abstentions += 1
        print(f"{case}: passed")
    print(f"With evidence: retained {kept} retrieved URLs and blocked {blocked} invented URLs.")
    print(f"No evidence: abstained in {abstentions} scenarios before synthesis.")


if __name__ == "__main__":
    main()
