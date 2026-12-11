"""Moments engine (pipeline/moments.py, roadmap 4.1): geometry, steady horizon crossings, aurora threshold, grading."""
import datetime as dt, json
import numpy as np
from pipeline import moments


def test_kp_need_by_latitude():
    assert 6.0 <= moments.kp_need(45.5, -122.7) <= 7.0     # Portland: aurora on camera around Kp 6-7
    assert moments.kp_need(64.8, -147.7) < 2               # Fairbanks: almost any night
    assert moments.kp_need(33.4, -112.0) > 8.5             # Phoenix: only great storms


def test_peak_on_skyline():
    card = {"el": 100, "hz": [0] * 360}
    a = moments.peak_angle(101.7, 1100, 20)                 # a 1,100 m summit 20 km away: ~2.8 deg after curvature
    assert 2.6 < a < 2.9
    card["hz"][90] = int(round(a * 10))                     # the profile's highest point due east is that summit
    peaks = [{"id": "p", "name": "Peak", "lat": 45.0, "lon": -121.7462, "ele": 1100}]
    sky = moments.skyline_peaks(card, 45.0, -122.0, peaks)
    assert sky and sky[0][0] == "Peak" and abs(sky[0][2] - 90) < 1
    card["hz"][90] = 60                                     # a nearer ridge at 6 deg hides it
    assert moments.skyline_peaks(card, 45.0, -122.0, peaks) == []


def test_crossings_need_a_steady_side():
    az = np.full(200, 120.0); hz = [20] * 360               # horizon 2 deg everywhere
    alt = np.linspace(0, 4, 200)                            # rising steadily through 2 deg
    c = moments.crossings(alt, az, hz)
    assert len(c) == 1 and c[0][1] == "rise"
    graze = np.full(200, 1.9); graze[100:105] = 2.1        # pokes above for 5 minutes
    assert moments.crossings(graze, az, hz) == []


def test_grade(monkeypatch):
    now = moments.utcnow(); t = (now - dt.timedelta(days=3)).replace(hour=14, minute=40, second=0, microsecond=0)
    day = (t - dt.timedelta(hours=8)).strftime("%Y-%m-%d")
    recs = [{"tile": "38_-110", "kind": "align", "t": t.isoformat(), "spot": "a", "title": "Sun rises behind Mount Waas", "ev": "r",
             "lat": 38.70, "lon": -109.57, "chance": 78, "rv": moments.RULES_V, "made": (t - dt.timedelta(days=2)).isoformat()},
            {"tile": "38_-110", "kind": "align", "t": t.isoformat(), "spot": "a", "title": "Sun rises behind Mount Waas", "ev": "r",
             "lat": 38.70, "lon": -109.57, "chance": 80, "rv": moments.RULES_V, "made": (t - dt.timedelta(days=1)).isoformat()},   # same moment, later prediction
            {"tile": "38_-110", "kind": "aurora", "t": (t + dt.timedelta(hours=12)).isoformat(), "spot": None, "title": "Aurora possible (Kp 8 forecast)",
             "ev": "s", "need": 7.5, "chance": 70, "rv": moments.RULES_V, "made": t.isoformat()}]
    skill = [{"date": day, "sid": "CNY", "lat": "38.76", "lon": "-109.75", "kind": "sunrise", "model": "best_match", "o_low": "0"},
             {"date": day, "sid": "CNY", "lat": "38.76", "lon": "-109.75", "kind": "sunset", "model": "best_match", "o_low": "100"}]
    monkeypatch.setattr(moments.archive, "read_jsonl", lambda kind, since="": recs)
    monkeypatch.setattr(moments.archive, "read", lambda kind, since="": skill)
    m0 = int((t + dt.timedelta(hours=12)).timestamp() // 60)
    monkeypatch.setattr(moments, "read_json", lambda p, d=None: {str(m0): 8.3} if "kp" in str(p) else d)
    out = {}
    monkeypatch.setattr(moments, "write_json", lambda name, obj, **k: out.update({name: obj}))
    monkeypatch.setattr(moments, "night_obs", lambda: {})
    msg = moments.grade()
    g = out["moments/grades.json"]["kinds"]
    assert {k: g["align"][k] for k in ("predicted", "graded", "hit_pct", "mean_chance")} == {"predicted": 1, "graded": 1, "hit_pct": 100, "mean_chance": 80}, msg   # clear sunrise
    assert g["align"]["show"] is False                                                           # 1 graded: not enough to show
    assert g["aurora"]["graded"] == 1 and g["aurora"]["hit_pct"] == 0                           # Kp came, but the evening was overcast
    assert g["aurora"]["why"] == {"miss: cloud": 1}
    # a report at the night moment's own hour wins over the evening/morning proxy: clear then -> seen
    h = str(int((t + dt.timedelta(hours=12)).timestamp() // 3600))
    monkeypatch.setattr(moments, "night_obs", lambda: {"CNY": [38.76, -109.75, {h: 0}]})
    moments.grade(); assert out["moments/grades.json"]["kinds"]["aurora"]["hit_pct"] == 100


def test_show_rule(monkeypatch):
    now = moments.utcnow(); recs, skill = [], []
    for i in range(20):   # 20 past sunrise alignments, 12 clear: 60% -> shown
        t = (now - dt.timedelta(days=i + 2)).replace(hour=14, minute=40, second=0, microsecond=0)
        recs.append({"tile": "38_-110", "kind": "align", "t": t.isoformat(), "spot": f"s{i}", "title": "Sun rises behind X", "ev": "r", "lat": 38.7, "lon": -109.6, "chance": 60, "rv": moments.RULES_V, "made": t.isoformat()})
        local = t + dt.timedelta(hours=-109.6 / 15)
        skill.append({"date": local.strftime("%Y-%m-%d"), "lat": "38.76", "lon": "-109.75", "kind": "sunrise", "model": "best_match", "o_low": "0" if i < 12 else "100"})
    monkeypatch.setattr(moments.archive, "read_jsonl", lambda kind, since="": recs)
    monkeypatch.setattr(moments.archive, "read", lambda kind, since="": skill)
    monkeypatch.setattr(moments, "read_json", lambda p, d=None: d)
    monkeypatch.setattr(moments, "night_obs", lambda: {})
    out = {}; monkeypatch.setattr(moments, "write_json", lambda name, obj, **k: out.update({name: obj}))
    moments.grade(); g = out["moments/grades.json"]["kinds"]["align"]
    assert g["graded"] == 20 and g["hit_pct"] == 60 and g["show"] is True
    for r in recs: r["rv"] = moments.RULES_V - 1   # made under older rules: reported apart, never shown on them
    moments.grade(); G = out["moments/grades.json"]
    assert "align" not in G["kinds"] and G["older_rules"][f"v{moments.RULES_V - 1}"]["align"] == {"graded": 20, "hit_pct": 60}


def test_cloud_check_drops_cloudy_aurora(monkeypatch):
    tiles = {"64_-148": [{"kind": "aurora", "t": "2026-12-04T08:00:00+00:00", "lat": 64.8, "lon": -147.7, "detail": "d", "_cc": True},
                         {"kind": "aurora", "t": "2026-12-05T08:00:00+00:00", "lat": 64.8, "lon": -147.7, "detail": "d", "_cc": True},
                         {"kind": "align", "t": "2026-12-04T18:00:00+00:00", "detail": "a"}]}
    class R:
        def raise_for_status(self): pass
        def json(self): return [{"hourly": {"time": ["2026-12-04T08:00"], "cloud_cover": [20]}}, {"hourly": {"time": ["2026-12-05T08:00"], "cloud_cover": [95]}}]
    import requests, time
    monkeypatch.setattr(requests, "get", lambda *a, **k: R()); monkeypatch.setattr(time, "sleep", lambda s: None)
    moments.cloud_check(tiles)
    kept = tiles["64_-148"]
    assert [m["kind"] for m in kept] == ["aurora", "align"] and kept[0]["cloud"] == 20 and "_cc" not in kept[0]


def test_cloud_check_keeps_moments_past_the_forecast(monkeypatch):
    tiles = {"38_-110": [{"kind": "meteors", "t": "2026-12-14T09:00:00+00:00", "lat": 38.5, "lon": -109.5, "detail": "d", "_cc": True},
                         {"kind": "align", "t": "2026-12-08T14:00:00+00:00", "lat": 38.5, "lon": -109.5, "detail": "d", "_cc": True}]}
    class R:
        def raise_for_status(self): pass
        def json(self): return [{"hourly": {"time": ["2026-12-13T23:00"], "cloud_cover": [10]}}, {"hourly": {"time": ["2026-12-08T13:00", "2026-12-08T15:00"], "cloud_cover": [10, 10]}}]
    import requests, time
    monkeypatch.setattr(requests, "get", lambda *a, **k: R()); monkeypatch.setattr(time, "sleep", lambda s: None)
    moments.cloud_check(tiles)
    kept = tiles["38_-110"]   # the meteor peak is past the forecast's last hour: kept, unchecked; the alignment's hour is missing inside it: dropped
    assert [m["kind"] for m in kept] == ["meteors"] and "past the cloud forecast" in kept[0]["detail"] and "cloud" not in kept[0]
