"""Roadmap 1.5: terrain horizons for every starter spot with photo evidence (pipeline/deepnat.py, incremental), and
feed/light split into 1-degree tiles (pipeline/light.py write_tiles)."""
import json
from pipeline import deepnat, light, terrain


def _seed(feed, k, spots):
    (feed / "seed").mkdir(parents=True, exist_ok=True)
    (feed / "seed" / f"{k}.json").write_text(json.dumps({"tile": k, "spots": spots}))


def test_deepnat_adds_photographed_spots_keeps_cards(tmp_path, monkeypatch):
    feed = tmp_path / "feed"; od = feed / "deep"; od.mkdir(parents=True)
    monkeypatch.setattr(deepnat, "FEED", feed); monkeypatch.setattr(deepnat, "OD", od); monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(deepnat, "TOP_PER_TILE", 1)
    sp = [{"id": "top", "kind": "viewpoint", "lat": 45.1, "lon": -122.9, "score": 40},
          {"id": "photo", "kind": "beach", "lat": 45.3, "lon": -122.5, "score": 2},
          {"id": "nodem", "kind": "peak", "lat": 45.5, "lon": -122.3, "score": 2},
          {"id": "bird", "kind": "hotspot", "lat": 45.6, "lon": -122.2, "score": 2},
          {"id": "nobody", "kind": "lake", "lat": 45.7, "lon": -122.1, "score": 2}]
    _seed(feed, "45_-123", sp)
    (feed / "spotphotos.json").write_text(json.dumps({"spots": {"photo": [3, 50], "nodem": [2, 50], "bird": [9, 50], "nobody": [0, 0]}}))
    (od / "index.json").write_text(json.dumps(["45_-123"]))
    (od / "45_-123.json").write_text(json.dumps({"v": 1, "spots": {"top": {"light": "sunset", "hz": [1] * 360, "tip": "kept"}}}))
    asked = []
    monkeypatch.setattr(terrain, "far_for", lambda *a: None); monkeypatch.setattr(terrain, "in_far", lambda *a: False)
    monkeypatch.setattr(terrain, "spot_grids", lambda lat, lon, sid: asked.append(sid) or (None if sid == "nodem" else ("near", "mid")))
    monkeypatch.setattr(terrain, "horizon", lambda lat, lon, g, edge=True: ([0.0] * 720, None, 100.0))
    monkeypatch.setattr(terrain, "CACHE", tmp_path / "cache")
    msg = deepnat.run()
    j = json.loads((od / "45_-123.json").read_text())
    assert j["spots"]["top"]["tip"] == "kept"                       # existing card untouched, not recomputed
    assert set(j["spots"]) == {"top", "photo", "nobody"} and j["miss"] == ["nodem"], msg   # since Dec 6 view spots without photographers too
    assert sorted(asked) == ["nobody", "nodem", "photo"]           # never a hotspot
    order = [x["id"] for x in deepnat._tiles_ranked()[0][2]]
    assert order[0] == "top" and order.index("photo") < order.index("nobody") and order.index("nodem") < order.index("nobody")   # photographed first
    asked.clear(); deepnat.run()
    assert asked == []                                              # nothing left: the no-data spot isn't retried


def test_light_tiles(tmp_path, monkeypatch):
    import pipeline.common as common
    monkeypatch.setattr(common, "FEED", tmp_path); monkeypatch.setattr(common, "ROOT", tmp_path)
    (tmp_path / "light").mkdir(); (tmp_path / "light" / "1_1.json").write_text("{}")   # a tile no longer used
    out = {"gen": "g", "step": 120, "t0": 0, "days": ["2026-11-30"], "alpen": {"Hood": [[1, 2, 3, 4]]},
           "spots": {"a": [{"or": 1}], "b": [{"or": 2}], "c": [{"or": 3}]}, "elev": {"a": 10, "b": 20, "c": 30}}
    where = {"a": light.tile_of(45.58, -122.35), "b": light.tile_of(45.9, -122.01), "c": light.tile_of(38.57, -109.55)}
    assert where["a"] == "45_-123" and where["c"] == "38_-110"
    light.write_tiles(out, where)
    idx = json.loads((tmp_path / "light" / "index.json").read_text())
    assert idx == {"38_-110": 1, "45_-123": 2} and not (tmp_path / "light" / "1_1.json").exists()
    t = json.loads((tmp_path / "light" / "45_-123.json").read_text())
    assert set(t["spots"]) == {"a", "b"} and t["elev"] == {"a": 10, "b": 20} and t["alpen"] == out["alpen"] and t["days"] == out["days"]
