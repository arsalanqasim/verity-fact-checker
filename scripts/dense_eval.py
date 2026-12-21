"""Exact cosine search in an ephemeral PostgreSQL instance with no network."""
import json
import subprocess
import time
from pathlib import Path

from scripts.scifact_lab import load, ARCHIVE


def encode(texts):
    import torch
    from transformers import AutoModel, AutoTokenizer
    model_id = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    tok = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
    model = AutoModel.from_pretrained(model_id, local_files_only=True).cuda().eval()
    vectors = []
    with torch.no_grad():
        for i in range(0, len(texts), 64):
            inputs = tok(texts[i:i+64], padding=True, truncation=True,
                         max_length=128, return_tensors="pt").to("cuda")
            mask = inputs.attention_mask.unsqueeze(-1)
            out = model(**inputs).last_hidden_state
            vectors.extend(((out * mask).sum(1) / mask.sum(1)).cpu().tolist())
    return vectors


def search(vectors, num_docs):
    cid = subprocess.check_output([
        "docker", "run", "--rm", "-d", "--network", "none",
        "--tmpfs", "/var/lib/postgresql/data", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
        "pgvector/pgvector:pg16"], text=True).strip()
    try:
        for _ in range(90):
            if not subprocess.run(["docker", "exec", cid, "pg_isready", "-h", "localhost",
                                   "-U", "postgres"], capture_output=True).returncode:
                break
            time.sleep(1)
        sql = """CREATE EXTENSION vector;
CREATE TEMP TABLE items (id integer PRIMARY KEY, vec vector(384));
COPY items FROM STDIN;
"""
        sql += "".join(f"{i}\t{json.dumps(v)}\n" for i, v in enumerate(vectors))
        sql += f"""\\.
SELECT q.id, d.id FROM items q CROSS JOIN LATERAL
(SELECT id, vec <=> q.vec AS distance FROM items WHERE id < {num_docs}
ORDER BY distance, id LIMIT 10) d
WHERE q.id >= {num_docs} ORDER BY q.id, d.distance, d.id;
"""
        result = subprocess.run(["docker", "exec", "-i", cid, "psql", "-XqAt",
                                 "-v", "ON_ERROR_STOP=1", "-U", "postgres"],
                                input=sql.encode(), stdout=subprocess.PIPE, check=True)
        return [tuple(map(int, row.split("|"))) for row in result.stdout.decode().splitlines()]
    finally:
        subprocess.run(["docker", "stop", "-t", "5", cid], check=True)


def evaluate(docs, queries, pairs):
    from ir_measures import calc_aggregate, Recall, nDCG
    gold = {str(i): {str(k): 1 for k in row["cited_doc_ids"]}
            for i, row in enumerate(queries)}
    ranking = {key: {} for key in gold}
    for q, d in pairs:
        scores = ranking[str(q-len(docs))]
        scores[docs[d]] = 10 - len(scores)
    if not all(len(x) == 10 for x in ranking.values()):
        raise ValueError("Incomplete ranking")
    metrics = calc_aggregate([Recall@1, Recall@5, Recall@10, nDCG@10], gold, ranking)
    return {str(k): v for k, v in metrics.items()}


if __name__ == "__main__":
    docs, (_, queries) = load(ARCHIVE)
    vectors = encode([x["title"] + " " + " ".join(x["abstract"]) for x in docs.values()]
                     + [x["claim"] for x in queries])
    scores = evaluate(list(docs), queries, search(vectors, len(docs)))
    result = dict(documents=len(docs), queries=len(queries), scores=scores)
    Path(".cache/dense.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf8")
    print(result)
