"""Replay recorded timings as OpenTelemetry spans and log aggregate metrics locally."""
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def eligible(report):
    """Reject any classifier with zero recall in a represented class."""
    matrix = report["matrix"]
    return len(matrix) == 3 and all(len(row) == 3 and row[i] > 0 for i, row in enumerate(matrix))


def trace_row(row):
    start = int(datetime.fromisoformat(row["timestamp"]).timestamp() * 1e9)
    end = start + int(row["latency_ms"] * 1e6)
    return start, end, {"replay": True, "variant": row["prompt_variant"],
                        "tokens.in": row["input_tokens"], "tokens.out": row["output_tokens"],
                        "correct": row["label"] == row["prediction"],
                        "exact_citations": sorted(row["citations"]) == sorted(row["supporting_ids"])}


def main(folder=ROOT / "reports/scifact-v1", cache=ROOT / ".cache"):
    import mlflow
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
    cache.mkdir(exist_ok=True)
    mlflow.set_tracking_uri("sqlite:///" + (cache / "tracking.db").resolve().as_posix())
    mlflow.set_experiment("verity-offline")
    lab = json.loads((folder / "lab.json").read_text())
    summary = json.loads((folder / "test-summary.json").read_text())
    with mlflow.start_run(run_name="scifact-replay"):
        mlflow.log_param("archive_sha256", lab["archive_sha256"])
        for key in ("head", "lora"):
            mlflow.log_metric(key + "_macro_f1", lab[key]["macro_f1"])
            mlflow.log_metric(key + "_passes_recall_gate", int(eligible(lab[key])))
        mlflow.log_metric("retrieval_dev_r5", lab["retrieval"]["dev"]["recall_at_1_5_10"][1])
        mlflow.log_metric("joint_accuracy_change", summary["joint_accuracy_change"])
        mlflow.log_metric("rubric_p95_ms", summary["second"]["p95"])
    with (cache / "spans.jsonl").open("w", encoding="utf8") as dest:
        provider = TracerProvider()
        exporter = ConsoleSpanExporter(out=dest, formatter=lambda span: span.to_json(indent=None)+"\n")
        provider.add_span_processor(SimpleSpanProcessor(exporter))
        tracer = provider.get_tracer("verity.offline")
        for variant in ("direct", "rubric"):
            for line in (folder / f"test-{variant}.jsonl").read_text().splitlines():
                start, end, attrs = trace_row(json.loads(line))
                span = tracer.start_span("verity.replay", start_time=start, attributes=attrs)
                span.end(end_time=end)
        provider.shutdown()


if __name__ == "__main__":
    main()
