"""Offline audit of the generated SciFact split. Prints counts and scores only."""
import hashlib
import itertools
import json
import re
import tarfile
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN = "11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be"


def normalize(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def features(text):
    clean = normalize(text)
    return set(clean.split()), {clean[i:i + 3] for i in range(len(clean) - 2)}


def scan(pairs):
    """Heuristic lexical screen, not a semantic equivalence test."""
    n = flags = 0
    max_word = max_char = 0.0
    for (a, c), (b, d) in pairs:
        n += 1
        word = len(a & b) / max(1, len(a | b))
        char = 2 * len(c & d) / max(1, len(c) + len(d))
        max_word = max(max_word, word)
        max_char = max(max_char, char)
        flags += int(word >= 0.60 or char >= 0.75)
    return dict(pairs=n, flagged=flags, max_word_jaccard=round(max_word, 4),
                max_char_trigram_dice=round(max_char, 4))


def verify(row, gold, docs):
    raw = gold[row["id"]]
    if row["claim"] != raw["claim"].strip() or len(raw["cited_doc_ids"]) != 1:
        raise ValueError("Original claim mismatch")
    source = str(raw["cited_doc_ids"][0])
    doc = docs[source]
    text = doc["title"].strip() + "\n" + " ".join(doc["abstract"]).strip()
    item, = row["evidence"]
    if item["id"] != source or item["text"] != text:
        raise ValueError("Source mismatch")
    labels = {x["label"] for x in raw["evidence"].get(source, [])}
    expected = "Unverifiable"
    if raw["evidence"]:
        if set(raw["evidence"]) != {source} or len(labels) != 1:
            raise ValueError("Ambiguous labels")
        expected = {"SUPPORT": "True", "CONTRADICT": "False"}[labels.pop()]
    if row["label"] != expected or row["supporting_ids"] != ([source] if raw["evidence"] else []):
        raise ValueError("Gold label or supporting IDs mismatch")


def audit(folder=ROOT / "data/eval", archive=ROOT / ".cache/scifact.tar.gz"):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != PIN:
        raise ValueError("Wrong source archive")
    seen, claims, titles = set(), {}, {}
    with tarfile.open(archive) as src:
        docs = {str(d["doc_id"]): d for d in map(json.loads, src.extractfile("data/corpus.jsonl"))}
        for part, original, size in [("dev", "train", 30), ("test", "dev", 100)]:
            raw = src.extractfile("data/claims_" + original + ".jsonl")
            gold = {"scifact-" + str(r["id"]): r for r in map(json.loads, raw)}
            claims[part], titles[part] = [], []
            for line in (folder / (part + ".jsonl")).read_bytes().splitlines():
                row = json.loads(line)
                verify(row, gold, docs)
                doc = row["evidence"][0]
                keys = {("id", row["id"]), ("doc", doc["id"]),
                        ("text", normalize(doc["text"])), ("claim", normalize(row["claim"]))}
                if seen & keys:
                    raise ValueError("Duplicate ID, claim, or abstract")
                seen.update(keys)
                claims[part].append(features(row["claim"]))
                titles[part].append(features(docs[doc["id"]]["title"]))
            if len(claims[part]) != size:
                raise ValueError("Unexpected split size")
    return {"verified": sum(map(len, claims.values())),
            "cross_claim": scan(itertools.product(*claims.values())),
            "cross_title": scan(itertools.product(*titles.values())),
            "within_test": scan(itertools.combinations(claims["test"], 2)),
            "within_dev": scan(itertools.combinations(claims["dev"], 2))}


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
