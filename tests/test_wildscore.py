import sys, json
sys.path.insert(0, ".")
from pipeline import wildscore as W


def test_evaluate_and_verdict():
    rows = [{"alltime": 300 - i, "score": (i * 7) % 11, "recent7": 100 - i, "lastyr": 90 - i, "truth": 95 - i} for i in range(40)]
    r = W.evaluate(rows)
    assert r["n"] == 40 and r["spearman"]["recent7"] == 1.0 and r["spearman"]["blend"] == 1.0
    assert W.verdict([r, r])[0] in ("recent7", "lastyr", "blend")
    flat = {**r, "spearman": {**r["spearman"], "score": 0.99}}
    assert W.verdict([r, flat]) == []          # must win at every anchor


def test_sample_hotspots(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "FEED", tmp_path)
    (tmp_path / "seed").mkdir()
    spots = [{"id": f"seed-e{i}", "ebird": f"L{i}", "species": 50 + i * 10, "score": 5} for i in range(10)] + [{"id": "x", "name": "no ebird"}]
    (tmp_path / "seed" / "45_-123.json").write_text(json.dumps({"spots": spots}))
    a, b = W.sample_hotspots(5), W.sample_hotspots(5)
    assert [h["loc"] for h in a] == [h["loc"] for h in b] and len(a) == 5
    assert all(h["species"] >= W.MIN_SPECIES for h in W.sample_hotspots(100))


def test_window_uses_cache():
    import datetime as dt
    cache = {"2026-12-01": ["amerob", "bkcchi"], "2026-12-02": ["amerob", "sonspa"]}
    assert W.window("L1", dt.date(2026, 12, 1), 2, "k", cache) == {"amerob", "bkcchi", "sonspa"}
