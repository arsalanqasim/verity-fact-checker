# Verity evaluation | SciFact v1

**A better verdict score left citation accuracy unchanged.** With one supplied abstract per claim, the rubric prompt improved verdict macro F1 by 0.221 (paired 95% bootstrap interval +0.118 to +0.317). Both prompts produced exactly 37 correct verdict-and-citation pairs out of 100.

The rubric fixed seven joint answers and broke seven others. Across 5,000 paired bootstrap resamples, the 95% interval for the joint accuracy change was −7 to +7 percentage points. Equal observed scores leave room for a difference in either direction.

The comparison reports also divide total estimated spend by correct verdicts (`usd_per_correct`) and fully correct verdict-and-citation answers (`usd_per_joint`). Both metrics include spend on incorrect predictions. Missing prices or a zero denominator yield null. The local runs have no recorded dollar costs.

Open [dashboard.html](../reports/scifact-v1/dashboard.html) locally. Select a test run, select a cell in the verdict matrix, then expand a case. Use the calculator to explore pricing. No account, network connection or API key is required for the saved report.

| Held-out measure | Direct | Rubric |
|---|---:|---:|
| Correct verdicts | 37/100 | 49/100 |
| Three-class macro F1 | 0.257 | 0.478 |
| Correct verdict and exact citation set | 37/100 | 37/100 |
| Correctly abstained on insufficient evidence | 0/33 | 12/33 |
| Input tokens | 45,889 | 50,689 |
| Output tokens | 2,962 | 2,740 |
| Median request time | 412 ms | 377 ms |
| p95 request time | 508 ms | 444 ms |
| Request failures | 0 | 0 |

## What failed

The rubric fixed 19 verdicts and broke 7. It caught 12 insufficient-evidence cases the direct prompt missed. It still cited a document on each of those 12 abstentions, so none passed the joint check. This exposes a specific contract failure that verdict accuracy conceals. A follow-up should enforce the empty citation rule for abstentions and test on fresh labels after changing the system. The recorded benchmark preserves the original model outputs.

The rubric also misclassified 20 of 33 contradicted claims as supported. This small model should not be trusted for unsupervised fact checking. A valid source ID cannot establish semantic agreement.

## Scope and provenance

- One [Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) model, Q4_K_M, two fixed prompts, temperature 0, seed 42, structured JSON, maximum 96 output tokens. Model file SHA-256 6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e.
- Windows, RTX 4060 Laptop GPU, llama.cpp b13525 Vulkan, one local slot. Runs were sequential in development/direct, development/rubric, test/direct, test/rubric order. Caching, compilation and machine load affect timings. The initial development request took about 30 seconds. Test latency is warm and cannot establish a causal speed improvement.
- The [dataset card](../data/eval/README.md) describes the upstream Wadden et al. SciFact labels, licenses, sampling and fingerprints. The local 100-case holdout comes from public SciFact dev, distinct from the 30 development cases. Neither prompt saw reference labels. Public training contamination is possible. This is a three-class single-abstract diagnostic, separate from live web retrieval, the four-label Slack agent and its simulated citation tests.
- Paired bootstrap over 100 claims, 5,000 resamples, seed 42. The interval is conditional on these runs and does not measure model randomness. Per-case JSONL omits claim and abstract text. The saved dashboard contains only the redacted benchmark records.
- Local inference incurred no external API fee. Power and hardware are excluded. The calculator applies hypothetical rates to local token counts. Different providers tokenize differently. For deployed Gemini accounting see [agent monitoring](usage-monitor.md).

## Replay the evidence

From the repository root use Python 3.11+. The first command uses only the saved telemetry. The dataset builder downloads the upstream archive only if missing.

~~~sh
python -m scripts.rebuild_report
python scripts/build_scifact.py --download
python -m scripts.audit_scifact
python -m pytest -m "not slow" -q
~~~

For fresh local inference, start a trusted [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13525) build with the verified weights. Keep the endpoint bound to loopback and stop it after evaluation.

~~~sh
llama-server -m qwen2.5-1.5b-instruct-q4_k_m.gguf -a Qwen2.5-1.5B-Instruct-Q4_K_M --host 127.0.0.1 --port 18763 -c 4096 -np 1 -ngl 99 --no-webui
~~~

In another PowerShell window run the following. Use fresh paths for each experiment. The runner stops on an error and preserves partial output. Use --resume only to continue an unchanged prefix. Record failures in the denominator.

~~~powershell
foreach ($split in 'dev','test') {
    foreach ($variant in 'direct','rubric') {
        python scripts/benchmark_live.py --provider llama.cpp --model Qwen2.5-1.5B-Instruct-Q4_K_M --variant $variant --data "data/eval/$split.jsonl" --output ".cache/$split-$variant.jsonl" --max-output 96
        if ($LASTEXITCODE) { throw "Benchmark stopped" }
    }
}
python -m scripts.compare_runs .cache/test-direct.jsonl .cache/test-rubric.jsonl --output .cache/comparison.json
python scripts/build_dashboard.py --input .cache/test-direct.jsonl .cache/test-rubric.jsonl --output .cache/dashboard.html
~~~

The optional Gemini runner requires an authorized key, both per-million rates and a positive USD budget. Check current billing and data permissions before enabling it. No cloud result is included here. The local budget guard estimates request costs and cannot control an external invoice.
