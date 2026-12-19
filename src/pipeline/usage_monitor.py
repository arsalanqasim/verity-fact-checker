"""Opt-in agent cost telemetry. Never pass this writer application payloads."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import threading

_LOCK = threading.Lock()
MODEL = "gemini-3.1-flash-lite"
STAGES = ("planning", "search", "synthesis", "provenance")
PRICES = (0.25, 1.50)  # USD per million uncached text input / generated tokens


def usage_fields(usage):
    def count(field):
        n = getattr(usage, field, None)
        return n if type(n) is int and n >= 0 else None

    inp = count("prompt_token_count")
    total = count("total_token_count")
    thoughts = count("thoughts_token_count")
    visible = count("candidates_token_count")
    out = None if visible is None else visible + (thoughts or 0)
    if total is not None and inp is not None and total >= inp:
        out = max(total - inp, out or 0)
    return {"input_tokens": inp, "output_tokens": out, "thinking_tokens": thoughts, "tokens": total}


def stage_event(event, model):
    stage = event["stage"]
    if stage not in STAGES:
        raise ValueError("Unknown stage")
    status = event.get("status", "ok")
    row = {"stage": stage, "status": status if status in ("ok", "empty") else "error"}
    for key in ("elapsed_ms", "input_tokens", "output_tokens", "thinking_tokens", "tokens", "kept", "removed"):
        value = event.get(key)
        if type(value) in (float, int) and math.isfinite(value) and value >= 0:
            row[key] = value
    if stage in ("planning", "synthesis"):
        row["cost_usd"] = None
        if model == MODEL and "input_tokens" in row and "output_tokens" in row:
            row["cost_usd"] = (row["input_tokens"] * PRICES[0] + row["output_tokens"] * PRICES[1]) / 1e6
    return row


def write_run(path, model, elapsed_ms, success, events):
    stages = [stage_event(event, model) for event in events]
    costs = [e["cost_usd"] for e in stages if "cost_usd" in e]
    known = round(sum(c for c in costs if c is not None), 10)
    record = {
        "schema": "verity-agent-usage-v1", "timestamp": datetime.now(timezone.utc).isoformat(),
        "model": model if model == MODEL else "other", "status": "ok" if success else "error",
        "latency_ms": round(elapsed_ms, 3), "stages": stages,
        "known_cost_usd": known, "unpriced_calls": costs.count(None),
        "cost_usd": None if None in costs else known, "search_fees_included": False,
    }
    line = json.dumps(record, allow_nan=False) + "\n"
    with _LOCK, Path(path).open("a", encoding="utf-8") as handle:
        handle.write(line)


def summarize(path, hours, threshold=None, *, now=None):
    if not math.isfinite(hours) or not 0 < hours <= 24 * 3650:
        raise ValueError("Window must be positive and no longer than 10 years")
    if threshold is not None and (not math.isfinite(threshold) or threshold <= 0):
        raise ValueError("Alert amount must be positive")
    end = now or datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)
    runs = errors = unpriced = 0
    stages = {}
    latencies = []
    with Path(path).open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            if row["schema"] != "verity-agent-usage-v1":
                raise ValueError("Unexpected log format")
            if not start <= datetime.fromisoformat(row["timestamp"]) <= end:
                continue
            runs += 1
            errors += int(row["status"] == "error")
            latencies.append(row["latency_ms"])
            for event in row["stages"]:
                name = event["stage"]
                if name not in STAGES:
                    raise ValueError("Unknown stage")
                bucket = stages.setdefault(name, {"calls": 0, "errors": 0, "known_cost_usd": 0.0,
                                    "known_input_tokens": 0, "known_output_tokens": 0})
                bucket["calls"] += 1
                bucket["errors"] += int(event["status"] == "error")
                if name in ("planning", "synthesis"):
                    cost = event["cost_usd"]
                    unpriced += int(cost is None)
                    bucket["known_cost_usd"] = round(bucket["known_cost_usd"] + (cost or 0), 10)
                    bucket["known_input_tokens"] += event.get("input_tokens", 0)
                    bucket["known_output_tokens"] += event.get("output_tokens", 0)
    known = round(sum(x["known_cost_usd"] for x in stages.values()), 10)
    return {"hours": hours, "runs": runs, "errors": errors, "stages": stages,
            "p95_latency_ms": sorted(latencies)[math.ceil(.95*runs)-1] if runs else None,
            "known_cost_usd": known, "unpriced_calls": unpriced,
            "cost_usd": None if unpriced else known, "search_fees_included": False,
            "alert_usd": threshold, "alert": threshold is not None and known >= threshold}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--hours", type=float, default=24)
    parser.add_argument("--alert-usd", type=float)
    args = parser.parse_args(argv)
    try:
        summary = summarize(args.log, args.hours, args.alert_usd)
    except (OSError, TypeError, KeyError, ValueError):
        parser.error("Invalid usage log, window or alert amount")
    print(json.dumps(summary, indent=2))
    if summary["alert"]:
        return 3
    return 4 if summary["unpriced_calls"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
