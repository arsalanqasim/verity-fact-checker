# Agent usage monitoring

Verity can write one JSONL record per completed run_agent invocation, even if the caller does not request a trace. Monitoring is off by default. The log covers the application agent. The frozen-evidence benchmark has its own results and pricing arguments.

## Local operation

Set VERITY_USAGE_LOG to an operator-controlled file before starting the app. The parent directory must exist. Use a private directory with restricted access and a separate file per process. In PowerShell, for a session running from the project root:

    New-Item -ItemType Directory -Force .cache | Out-Null
    $env:VERITY_USAGE_LOG = (Join-Path $PWD '.cache/usage.jsonl')

Run the app as usual. In the same environment after traffic has arrived:

    python -m src.pipeline.usage_monitor .cache/usage.jsonl --hours 24 --alert-usd 1

The CLI reads the log once and checks the rolling window ending at the current UTC time. It reports runs, error counts, nearest-rank p95 latency, per-stage usage and known spend. Schedule the command separately for periodic checks. Exit 3 means known spend reached the alert threshold. Exit 4 means at least one call has unknown pricing or usage and known spend has not triggered the threshold. Invalid inputs return 2. Otherwise the command returns 0. This check does not stop requests.

Unset VERITY_USAGE_LOG and restart the app to disable collection. Keep it unset during tests and simulated replays so synthetic records stay separate. The file is append-only with a thread lock inside one process. Rotate and retain logs according to local policy. Write failures warn without stopping the app, so check file freshness separately.

## Scope and accounting

Each record contains a UTC completion time, model, run status, elapsed milliseconds and an ordered list of stages. Search and model calls include elapsed milliseconds. Provenance records citation counts. An abstention may be a successful run even when a search stage failed. The telemetry writer excludes claims, prompts, user identifiers, response bodies, URLs, tool arguments and exception text. Existing application and provider logs are separate and may contain sensitive information.

Gemini 3.1 Flash-Lite estimates use [standard Gemini API text rates](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite), 0.25 USD per million input tokens and 1.50 USD per million generated tokens including thinking. The output count uses the larger of reported candidates plus thoughts and the provider total minus input when both are available. Thinking tokens are a subset of output tokens. Missing usage or an unsupported model leaves the affected model-call cost and total cost null. Known spend remains visible. Runs ending before any model call have zero recorded model spend.

Estimates exclude search fees, claim extraction outside the agent, infrastructure, taxes, discounts, caching adjustments and free allowances. Actual invoices can differ. Recheck rates before relying on spend alerts.

## Live view

After setting VERITY_USAGE_LOG as above, run this from the repo root in a terminal with the same log path configured.

    python -m scripts.monitor_agent .cache/usage.jsonl --hours 24 --alert-usd 1

Open http://127.0.0.1:8765/ locally. The monitor refreshes every ten seconds. It shows real run counts, p95 latency, errors, incomplete usage and threshold status by stage. No sample records are injected. An empty log waits for actual traffic. Keep this local and stop with Ctrl+C.
