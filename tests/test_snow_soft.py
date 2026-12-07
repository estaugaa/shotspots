import sys, json
sys.path.insert(0, ".")
from pipeline import snow, common


def test_snotel_outage_keeps_last_depths(tmp_path, monkeypatch):
    # Dec 7: the SNOTEL server answered 504 and the whole daily job failed
    monkeypatch.setattr(snow, "FEED", tmp_path)
    monkeypatch.setattr(common, "FEED", tmp_path)
    (tmp_path / "snow.json").write_text(json.dumps({"spots": {"a": {"in": 12, "date": "2026-12-06"}}}))
    monkeypatch.setattr(snow, "write_json", lambda name, obj: (tmp_path / name).write_text(json.dumps(obj)))
    monkeypatch.setattr(snow, "spots", lambda: [])
    def boom(*a, **k):
        raise RuntimeError("HTTPError: HTTP 504")
    monkeypatch.setattr(snow, "http", boom)
    monkeypatch.setattr("time.sleep", lambda s: None)
    common.SOFT.clear()
    out = snow.run()
    assert "kept 1" in out
    assert json.loads((tmp_path / "snow.json").read_text())["spots"]["a"]["in"] == 12
    assert any("snow" in k for k in common.SOFT)
