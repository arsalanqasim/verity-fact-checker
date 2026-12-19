"""Rebuild Verity's frozen, noncommercial SciFact evaluation data."""
import argparse
import hashlib
import json
import re
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / ".cache" / "scifact.tar.gz"
URL = "https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz"
SHA = "11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be"
OUT = ROOT / "data" / "eval"
LABELS = {"CONTRADICT": "False", "SUPPORT": "True", None: "Unverifiable"}
SPLITS = {"test": ("dev", (33, 34, 33)), "dev": ("train", (10, 10, 10))}
SKIP = re.compile(r"\b(?:elections?|electoral|ballots?|vot(?:ing|ers?|es?))\b", re.I)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def candidate(row, docs):
    if len(row["cited_doc_ids"]) != 1:
        return
    key = str(row["cited_doc_ids"][0])
    doc = docs[key]
    text = doc["title"].strip() + "\n" + " ".join(doc["abstract"]).strip()
    claim = row["claim"].strip()
    if len(text) > 2200 or not claim or SKIP.search(claim + " " + text):
        return
    evidence = row["evidence"]
    if evidence and set(evidence) != {key}:
        return
    labels = {r["label"] for r in evidence.get(key, [])}
    if evidence and len(labels) != 1:
        return
    label = LABELS[next(iter(labels), None)]
    return {
        "id": f"scifact-{row['id']}", "claim": claim,
        "evidence": [{"id": key, "text": text,
                      "url": f"https://www.semanticscholar.org/paper/CorpusID:{key}"}],
        "label": label, "supporting_ids": [key] if evidence else [],
    }


def choose(candidates, counts, used):
    selected = []
    pool = sorted(candidates, key=lambda r: digest(("verity-v1/" + r["id"]).encode()))
    for label, count in zip(LABELS.values(), counts):
        for r in pool:
            if r["label"] != label:
                continue
            doc = r["evidence"][0]
            keys = {"claim:" + " ".join(r["claim"].lower().split()), r["id"],
                    "doc:" + doc["id"], "text:" + digest(doc["text"].encode())}
            if used.intersection(keys):
                continue
            selected.append(r)
            used.update(keys)
            count -= 1
            if not count:
                break
        if count:
            raise ValueError(f"insufficient independent candidates for {label}")
    return sorted(selected, key=lambda r: digest(("order/" + r["id"]).encode()))


def build(path):
    if digest(path.read_bytes()) != SHA:
        raise ValueError("Unexpected SciFact archive checksum")
    with tarfile.open(path) as archive:
        def read(name):
            with archive.extractfile("data/" + name + ".jsonl") as stream:
                return [json.loads(line) for line in stream]
        docs = {str(d["doc_id"]): d for d in read("corpus")}
        used, output = set(), {}
        for name, (part, counts) in SPLITS.items():
            pool = filter(None, (candidate(r, docs) for r in read("claims_" + part)))
            rows = choose(pool, counts, used)
            output[name] = b"".join(
                (json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n").encode() for r in rows
            )
        return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, default=ARCHIVE)
    p.add_argument("--download", action="store_true", help="Fetch official SciFact archive if missing")
    args = p.parse_args()
    if args.download and not args.archive.exists():
        args.archive.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read()
        if digest(data) != SHA:
            raise ValueError("Downloaded archive checksum mismatch")
        args.archive.write_bytes(data)
    for name, content in build(args.archive).items():
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / (name + ".jsonl")).write_bytes(content)
        print(name, len(content.splitlines()), digest(content))


if __name__ == "__main__":
    main()
