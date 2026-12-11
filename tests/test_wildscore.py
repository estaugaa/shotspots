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


def test_run_resumes_with_fixed_anchors(tmp_path, monkeypatch):
    import datetime as dt
    monkeypatch.setattr(W, "DATA", tmp_path); monkeypatch.setattr(W, "DAYS", tmp_path / "wild" / "days")
    monkeypatch.setattr(W, "STATE", tmp_path / "wild" / "state.json")
    monkeypatch.setattr(W, "secret", lambda k: "key")
    monkeypatch.setattr(W, "write_json", lambda n, o: (tmp_path / n).write_text(json.dumps(o)))
    hs = [{"loc": f"L{i}", "id": f"s{i}", "species": 100 + i, "score": i, "state": "OR"} for i in range(30)]
    monkeypatch.setattr(W, "sample_hotspots", lambda n=W.N_HOTSPOTS: hs)
    calls = []
    def fake_species(loc, d, key, cache):
        calls.append(loc); return {f"sp{j}" for j in range(int(loc[1:]) % 7 + (d.day % 3))}
    monkeypatch.setattr(W, "species_on", fake_species)
    monkeypatch.chdir(tmp_path)
    t = [0.0]
    monkeypatch.setattr(W.time, "time", lambda: t[0])
    def tick(loc, d, key, cache):          # a run "lasts" 12 hotspots
        t[0] += 240 * 60 / (12 * 36) + 1e-6; return fake_species(loc, d, key, cache)
    monkeypatch.setattr(W, "species_on", tick)
    W.run(budget_min=240)
    st = json.loads((tmp_path / "wild" / "state.json").read_text())
    a1, n1 = st["anchors"], len(st["rows"])
    assert 0 < n1 < 30 and (tmp_path / ".more").exists()
    (tmp_path / ".more").unlink(); t[0] = 0.0
    W.run(budget_min=240)
    st = json.loads((tmp_path / "wild" / "state.json").read_text())
    assert st["anchors"] == a1 and len(st["rows"]) > n1               # same test, more hotspots
