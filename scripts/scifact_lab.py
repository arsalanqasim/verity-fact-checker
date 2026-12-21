"""Offline SciFact retrieval and evidence classification benchmark."""
import argparse
import json
import tarfile
from pathlib import Path
from scripts.build_scifact import ARCHIVE, SHA, digest, candidate


def load(path):
    if digest(path.read_bytes()) != SHA:
        raise ValueError("Unexpected SciFact checksum")
    with tarfile.open(path) as archive:
        def read(name):
            with archive.extractfile("data/" + name + ".jsonl") as stream:
                return [json.loads(line) for line in stream]
        docs = {str(x["doc_id"]): x for x in read("corpus")}
        splits = [read("claims_" + part) for part in ("train", "dev")]
    return docs, splits


def split(docs, splits):
    train, test = [[r for x in part if (r := candidate(x, docs))] for part in splits]
    held = {r["evidence"][0]["id"] for r in test}
    claims = {r["claim"].casefold() for r in test}
    return [r for r in train if r["evidence"][0]["id"] not in held
            and r["claim"].casefold() not in claims], test


def retrieval(docs, splits):
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    ids = list(docs)
    vec = TfidfVectorizer(stop_words="english", sublinear_tf=True)
    index = vec.fit_transform([x["title"] + " " + " ".join(x["abstract"]) for x in docs.values()])
    result = {}
    for name, part in zip(("train", "dev"), splits):
        hits = []
        for row in part:
            gold = set(map(str, row["cited_doc_ids"]))
            if not gold:
                continue
            scores = (vec.transform([row["claim"]]) @ index.T).toarray()[0]
            ranked = np.argsort(-scores, kind="stable")[:10]
            hits.append([len(gold.intersection(ids[i] for i in ranked[:k] if scores[i] > 0))
                         / len(gold) for k in (1, 5, 10)])
        result[name] = dict(n=len(hits), recall_at_1_5_10=np.mean(hits, axis=0).tolist())
    return result


def fit(train, test, adapt):
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, set_seed
    from sklearn.metrics import f1_score, confusion_matrix
    set_seed(42)
    model_id = "distilbert-base-uncased"
    tok = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_id, local_files_only=True, num_labels=3)
    if adapt:
        model = get_peft_model(model, LoraConfig(
            r=8, lora_alpha=16, target_modules=["q_lin", "v_lin"],
            modules_to_save=["pre_classifier", "classifier"], lora_dropout=.05))
    else:
        model.distilbert.requires_grad_(False)
    model.cuda()
    optim = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=3e-4)
    labels = ["False", "True", "Unverifiable"]
    def batches(rows, order):
        for start in range(0, len(order), 16):
            batch = [rows[i] for i in order[start:start+16]]
            enc = tok([r["claim"] for r in batch], [r["evidence"][0]["text"] for r in batch],
                      padding=True, truncation=True, max_length=256, return_tensors="pt")
            enc["labels"] = torch.tensor([labels.index(r["label"]) for r in batch])
            yield enc.to("cuda")
    rng = torch.Generator().manual_seed(42)
    for epoch in range(3):
        model.train()
        for batch in batches(train, torch.randperm(len(train), generator=rng).tolist()):
            optim.zero_grad()
            with torch.autocast("cuda", dtype=torch.bfloat16):
                loss = model(**batch).loss
            loss.backward()
            optim.step()
        print(adapt, epoch, loss.item(), flush=True)
    model.eval()
    gold, pred = [], []
    with torch.no_grad():
        for batch in batches(test, range(len(test))):
            pred.extend(model(**batch).logits.argmax(1).tolist())
            gold.extend(batch["labels"].tolist())
    return dict(trainable=sum(p.numel() for p in model.parameters() if p.requires_grad),
                labels=labels, matrix=confusion_matrix(gold, pred).tolist(),
                macro_f1=float(f1_score(gold, pred, average="macro")))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--archive", type=Path, default=ARCHIVE)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    docs, parts = load(args.archive)
    train, test = split(docs, parts)
    report = dict(archive_sha256=SHA, documents=len(docs), train=len(train), dev=len(test),
                  retrieval=retrieval(docs, parts))
    print(report, flush=True)
    for adapt in (False, True):
        report["lora" if adapt else "head"] = fit(train, test, adapt)
    args.output.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
