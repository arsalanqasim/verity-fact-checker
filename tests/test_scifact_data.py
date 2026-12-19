"""Unit tests run offline. Full replay is enabled by a cached archive."""
import json
from collections import Counter

import pytest

from scripts.build_scifact import ARCHIVE, build, candidate, choose, digest


def fixture(claim_id, doc_id, label=None):
    key = str(doc_id)
    row = {"id": claim_id, "claim": f"A sample claim {claim_id}",
           "cited_doc_ids": [doc_id], "evidence": {key: [{"label": label}]} if label else {}}
    return candidate(row, {key: {"title": key, "abstract": ["A sample abstract."]}})


def test_labels():
    for raw, expected in [("SUPPORT", "True"), ("CONTRADICT", "False"), (None, "Unverifiable")]:
        r = fixture(1, 5, raw)
        assert r["label"] == expected
        assert r["supporting_ids"] == (["5"] if raw else [])
        assert set(r["evidence"][0]) == {"id", "text", "url"}


def test_disjoint_selection():
    pool = [fixture(1, 21, "SUPPORT"), fixture(2, 22, "CONTRADICT"), fixture(3, 23)]
    assert choose(pool, (1, 1, 1), set()) == choose(pool[::-1], (1, 1, 1), set())
    blocked = set()
    choose(pool, (1, 1, 1), blocked)
    with pytest.raises(ValueError):
        choose([fixture(11, 21, "SUPPORT"), fixture(12, 32, "CONTRADICT"), fixture(13, 33)],
               (1, 1, 1), blocked)


def test_reject_bad_archive(tmp_path):
    file = tmp_path / "invalid"
    file.write_bytes(b"test")
    with pytest.raises(ValueError, match="checksum"):
        build(file)


@pytest.mark.skipif(not ARCHIVE.exists(), reason="Run build_scifact.py --download to populate cache")
def test_frozen_rows():
    hashes = {"test": "0910963a9dc2443d8566fc77efe0ece0046fc378009d11c83f12367e353bee2d",
              "dev": "d02ac6f5b45002ea1b5419e730f9d05e21943cdd6f3e034e38b57f82f7e161f1"}
    docs, claims = set(), set()
    for part, data in build(ARCHIVE).items():
        assert digest(data) == hashes[part]
        rows = [json.loads(line) for line in data.splitlines()]
        counts = [34, 33, 33] if part == "test" else [10, 10, 10]
        assert Counter(r["label"] for r in rows) == dict(zip(["True", "False", "Unverifiable"], counts))
        for r in rows:
            doc = r["evidence"][0]
            assert doc["id"] not in docs and r["claim"] not in claims
            docs.add(doc["id"])
            claims.add(r["claim"])
            assert 0 < len(doc["text"]) <= 2200
    assert len(docs) == len(claims) == 130
