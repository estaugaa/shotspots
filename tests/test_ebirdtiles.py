"""eBird notables feed (roadmap 6.4): rows, dedup, tiles, and the no-secret switch-off."""
import json
from pipeline import ebirdtiles as eb


def _o(code, loc, lat, lng, sub="S1", rev=True):
    return {"speciesCode": code, "comName": code.title(), "locId": loc, "locName": "Place " + loc, "lat": lat, "lng": lng,
            "obsDt": "2026-12-05 08:00", "howMany": 2, "subId": sub, "obsReviewed": rev, "obsValid": True}


def test_rows_dedup_per_species_and_place():
    rows = eb.rows_from([_o("snogoo", "L1", 45.6, -122.3), _o("snogoo", "L1", 45.6, -122.3, "S2"), _o("snogoo", "L2", 45.7, -122.4),
                         {"speciesCode": "x", "locId": "L3", "lat": None, "lng": -1}])
    assert len(rows) == 2 and rows[0]["n"] == "Snogoo" and rows[0]["ok"] is True


def test_tiles_use_floor_for_negative_longitudes():
    t = eb.tiles(eb.rows_from([_o("a", "L1", 45.6, -122.3), _o("b", "L2", 45.1, -122.9), _o("c", "L3", 46.0, -121.5)]))
    assert sorted(t) == ["45_-123", "46_-122"] and len(t["45_-123"]) == 2


def test_no_secret_writes_off_index(tmp_path, monkeypatch):
    monkeypatch.delenv("EBIRD_KEY", raising=False)
    monkeypatch.setattr("pipeline.common.ROOT", tmp_path)
    monkeypatch.setattr("pipeline.common.FEED", tmp_path / "feed")
    msg = eb.run()
    assert msg.startswith("skipped")
    idx = json.loads((tmp_path / "feed" / "ebird" / "index.json").read_text())
    assert idx["on"] is False and idx["tiles"] == []
