"""Satellite truth for moments (pipeline/momsat.py) and its use in moments.grade: airport first, satellite only where
none is near and only while the two agree where both exist, by day and night apart."""
import datetime as dt
from pipeline import moments, momsat


def test_sun_alt():
    noon = dt.datetime(2026, 6, 21, 20, 10, tzinfo=dt.timezone.utc)          # ~solar noon at 122.5 W
    assert 66 < momsat.sun_alt(45.5, -122.5, noon) < 69
    assert momsat.sun_alt(45.5, -122.5, noon + dt.timedelta(hours=12)) < -18


def test_nearest_scan():
    keys = ["ABI-L2-ACHAC/2026/340/14/OR_ABI-L2-ACHAC-M6_G18_s20263401401171_e1_c1.nc", "ABI-L2-ACHAC/2026/340/14/OR_ABI-L2-ACHAC-M6_G18_s20263401451171_e1_c1.nc"]
    memo = {("b", dt.datetime(2026, 12, 6, h, tzinfo=dt.timezone.utc)): (keys if h == 14 else []) for h in (13, 14, 15, 16)}
    off, key = momsat.nearest_scan("b", dt.datetime(2026, 12, 6, 14, 40, tzinfo=dt.timezone.utc), memo)
    assert key == keys[1] and 11 < off < 12
    assert momsat.nearest_scan("b", dt.datetime(2026, 12, 6, 15, 40, tzinfo=dt.timezone.utc), memo) is None   # 49 min off: too far


def test_agreement_gate():
    good = [(True, True, True)] * 60 + [(False, False, False)] * 50 + [(True, False, True)] * 10
    a = moments._agreement(good)
    assert a["pairs"] == 120 and a["agree_pct"] == 92 and a["kappa"] > 0.8 and a["on"]
    assert not moments._agreement(good[:90])["on"]                                    # too few pairs
    always_clear = [(True, True, True)] * 100 + [(False, True, True)] * 20         # 83% agree, but only because both say clear
    assert moments._agreement(always_clear)["kappa"] == 0 and not moments._agreement(always_clear)["on"]


def _rec(i, t, lat, lon):
    return {"tile": f"{int(lat // 1)}_{int(lon // 1)}", "kind": "align", "t": t.isoformat(), "spot": f"s{i}", "title": f"Sun rises behind X{i}", "ev": "r",
            "lat": lat, "lon": lon, "chance": 60, "rv": moments.RULES_V, "made": t.isoformat()}


def _setup(monkeypatch, recs, skill, sat):
    monkeypatch.setattr(moments.archive, "read_jsonl", lambda kind, since="": recs)
    monkeypatch.setattr(moments.archive, "read", lambda kind, since="": skill)
    monkeypatch.setattr(moments, "read_json", lambda p, d=None: d)
    monkeypatch.setattr(moments, "night_obs", lambda: {})
    monkeypatch.setattr(momsat, "load", lambda: sat)
    out = {}; monkeypatch.setattr(moments, "write_json", lambda name, obj, **k: out.update({name: obj}))
    return out


def test_satellite_grades_only_where_no_airport_and_only_when_it_agrees(monkeypatch):
    now = moments.utcnow(); recs, skill, sat = [], [], {}
    for i in range(130):   # 120 near an airport (satellite agrees on all but 10), 10 remote (satellite only)
        t = (now - dt.timedelta(days=2 + i % 20)).replace(hour=14, minute=40, second=0, microsecond=0)
        remote = i >= 120
        r = _rec(i, t, 38.7 + (3 if remote else 0), -109.6); recs.append(r)
        clear = i % 2 == 0
        if not remote:
            local = t + dt.timedelta(hours=-109.6 / 15)
            skill.append({"date": local.strftime("%Y-%m-%d"), "lat": "38.76", "lon": "-109.75", "kind": "sunrise", "model": "best_match", "o_low": "0" if clear else "100"})
        sclear = clear if i % 12 else not clear
        sat[momsat.mkey(r)] = {"cloud": 0, "low2": 0 if sclear else 90, "low4": 0 if sclear else 90, "high": 0, "sun": 2.0, "off": 3}
    out = _setup(monkeypatch, recs, skill, sat)
    moments.grade(); G = out["moments/grades.json"]; a = G["kinds"]["align"]
    assert G["sat_agreement"]["day"]["pairs"] == 120 and G["sat_agreement"]["day"]["on"]
    assert a["graded"] == 130 and a["by_source"]["airport"]["graded"] == 120 and a["by_source"]["satellite"]["graded"] == 10
    for r in recs[:120]: sat[momsat.mkey(r)]["low4"] = 0          # satellite says clear everywhere: no skill -> not used
    moments.grade(); G = out["moments/grades.json"]; a = G["kinds"]["align"]
    assert not G["sat_agreement"]["day"]["on"] and a["graded"] == 120 and a["why"]["no airport near; satellite not used at day"] == 10
    assert a["by_source"]["satellite at day, not counted"]["graded"] == 10 and "satellite" not in a["by_source"]   # published apart
