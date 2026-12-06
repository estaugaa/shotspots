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
             "lat": 38.70, "lon": -109.57, "chance": 78, "made": (t - dt.timedelta(days=2)).isoformat()},
            {"tile": "38_-110", "kind": "align", "t": t.isoformat(), "spot": "a", "title": "Sun rises behind Mount Waas", "ev": "r",
             "lat": 38.70, "lon": -109.57, "chance": 80, "made": (t - dt.timedelta(days=1)).isoformat()},   # same moment, later prediction
            {"tile": "38_-110", "kind": "aurora", "t": (t + dt.timedelta(hours=12)).isoformat(), "spot": None, "title": "Aurora possible (Kp 8 forecast)",
             "ev": "s", "need": 7.5, "chance": 70, "made": t.isoformat()}]
    skill = [{"date": day, "sid": "CNY", "lat": "38.76", "lon": "-109.75", "kind": "sunrise", "model": "best_match", "o_low": "0"},
             {"date": day, "sid": "CNY", "lat": "38.76", "lon": "-109.75", "kind": "sunset", "model": "best_match", "o_low": "100"}]
    monkeypatch.setattr(moments.archive, "read_jsonl", lambda kind, since="": recs)
    monkeypatch.setattr(moments.archive, "read", lambda kind, since="": skill)
    m0 = int((t + dt.timedelta(hours=12)).timestamp() // 60)
    monkeypatch.setattr(moments, "read_json", lambda p, d=None: {str(m0): 8.3} if "kp" in str(p) else d)
    out = {}
    monkeypatch.setattr(moments, "write_json", lambda name, obj, **k: out.update({name: obj}))
    msg = moments.grade()
    g = out["moments/grades.json"]["kinds"]
    assert g["align"] == {"predicted": 1, "graded": 1, "hit_pct": 100, "mean_chance": 80}, msg   # clear sunrise: seen
    assert g["aurora"]["graded"] == 1 and g["aurora"]["hit_pct"] == 0                           # Kp came, but overcast evening
