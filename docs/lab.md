## Retrieval and adaptation lab

[Recorded metrics and confusion matrices](../reports/scifact-v1/lab.json) · [Training script](../scripts/scifact_lab.py)

**Retrieval.** TF-IDF indexed titles and abstracts of 5,183 SciFact documents. Mean recall of cited documents at ranks 1, 5 and 10 was 46.1%, 72.8% and 77.4% on the 300 public dev claims. An additional 809 train queries are reported separately. Each query contributes its fraction of cited documents recovered. Claims without a cited document are excluded. A cited abstract can be insufficient evidence. This benchmark measures retrieval, separately from verdict and citation accuracy.

**Classification.** Keep eligible single-document examples under the v1 text constraints. Exclude train rows sharing a cited document or case-folded claim with dev. Train on 383 pairs, evaluate on 221 public dev pairs. Each model sees the supplied abstract. These examples overlap the v1 study and have a different class distribution. Do not compare them directly with the balanced 100-case prompt experiment.

| Model | Trainable parameters | Macro F1 | Contradictions detected |
|---|---:|---:|---:|
| Frozen DistilBERT + classification head | 592,899 | 0.269 | 0/42 |
| DistilBERT + LoRA + classification head | 740,355 | 0.315 | 0/42 |

**Decision.** Neither classifier passed the minimum requirement of nonzero recall for every class. Neither is enabled in the Slack app. This single-seed run tests an encoder classifier. It does not fine-tune the Qwen generator or demonstrate a reliable improvement.

**Reproduction.** Use a separate environment with CUDA. The reference run used Python 3.13, PyTorch 2.6.0+cu124, Transformers 5.5.4, PEFT 0.19.1, Accelerate 1.13.0, NumPy 2.4.3 and scikit-learn 1.8.0. Cache the public distilbert-base-uncased checkpoint and tokenizer before running. The script checks the archive digest and uses local weights only. Results may vary with checkpoint and hardware. Both arms use three epochs, batch size 16, 256 tokens, seed 42 and AdamW at 0.0003. LoRA uses rank 8 and alpha 16 on query and value projections.

~~~sh
python -m scripts.build_scifact --download
python -m scripts.scifact_lab --archive .cache/scifact.tar.gz --output .cache/reproduction.json
~~~

**Offline observability.** Run the following from the repository root with MLflow 3.13.0 and opentelemetry-sdk 1.42.1. The script records seven aggregate metrics in a local SQLite tracking store and emits 200 replay spans with variant, correctness, timing and token counts. These reconstruct the saved evaluation, with no network exporter or live Slack traffic. The span timestamps are approximate. Cost per correct verdict and per jointly correct answer are available in the v1 summaries when all rows are priced.

~~~sh
python -m scripts.lab_tracking
mlflow ui --backend-store-uri sqlite:///.cache/tracking.db --host 127.0.0.1
~~~

Keep the archive, checkpoints, traces and tracking database private. The [dataset terms](../data/eval/README.md) apply to the research benchmark.


**Prompt promotion check.** Run `python -m scripts.candidate_gate reports/scifact-v1/test-summary.json`. Exit status 1 is expected for the rubric. The policy requires at least 100 paired claims, positive lower confidence bound on joint accuracy change, nonnegative lower bound on macro F1 change, and positive recall for every label. These thresholds are a retrospective screening rule. Validate changes on fresh data before deployment.

### Vector retrieval and model size

[Dense retrieval metrics](../reports/scifact-v1/dense.json) · [Model comparison](../reports/scifact-v1/size-comparison.json)

On the same 300 SciFact development claims and 5,183 title/abstract records, multilingual MiniLM with exact cosine search in PostgreSQL 16 and pgvector reached 53.0% cited-document Recall@5 and 0.484 nDCG@10. TF-IDF reached 72.8% Recall@5. Keep TF-IDF as the baseline. The dense encoder used the first 128 tokens and masked mean pooling, so this comparison does not isolate the effect of the database or generalize to longer encoders.

To repeat the optional dense experiment use the CUDA lab environment, Docker with the pgvector/pgvector:pg16 image, ir_measures 0.4.3, the cached sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 weights and the checked SciFact archive. Run `python -m scripts.dense_eval` from the repository root. The ephemeral database has no published ports and no external network.

With the same rubric and supplied abstract, Qwen2.5 0.5B Q4_K_M returned 35 correct verdicts and 31 correct verdict/citation pairs per 100 attempts. The 1.5B model returned 49 and 37. One invalid 0.5B response counts as a failure. An earlier aborted startup attempt is excluded. Runs occurred separately so throughput is not directly comparable. Both models ran locally without a provider price. The smaller GGUF SHA-256 is `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`.

Run `python -m scripts.size_comparison` to recompute these counts from the redacted traces. The two-size evaluation is separate from the dashboard’s original two-prompt comparison.
